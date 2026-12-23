"""Exercise public commands in independent projects, with no real publication."""
import json
from pathlib import Path
import subprocess
import time
import zipfile

import pytest
from PIL import Image

CLI=Path(__file__).resolve().parents[2]/'bin/creator.mjs'


def run(cwd,*args,fail=False):
    p=subprocess.run(['node',CLI,*args],cwd=cwd,encoding='utf8',capture_output=True,timeout=90)
    assert (p.returncode!=0)==fail,(p.stdout,p.stderr)
    return json.loads(p.stderr if fail else p.stdout)


def test_asset_import_page_dependencies_and_export(tmp_path):
    a,b,c=[tmp_path/name for name in ('中文 空格','B','C')]
    folder=Path(run(tmp_path,'init',a)['modulePath'])
    run(tmp_path,'init',b,'--blank')
    file=tmp_path/'image.png'
    Image.new('RGBA',(20,20),(200,22,22,50)).save(file)
    assert run(a,'assets','add',file)['path']=='image.webp'
    assert run(a,'assets','add',file)['reused']
    f=folder/'pages/CoverPage/CoverPage.tsx'
    f.write_text(f.read_text(encoding='utf8')+"\nimport {moduleAssetUrl} from '@shuku/course-runtime/react/assets';\nexport const photo=moduleAssetUrl('image.webp');\n",encoding='utf8')
    assert run(a,'assets','usage','image.webp')['usage']['image.webp']
    source=run(a,'inspect','1')
    imported=run(b,'page','import','--from',a,'--page',source['id'])
    assert imported['assets'] and imported['page']['id']!=source['id']
    assert run(b,'page','export','1','--to',c)['assets']
    assert not run(c,'diagnose')['issues']
    assert run(c,'inspect','1')['snippet']==source['snippet']
    assert run(b,'page','copy','1','--to',a)['assets']
    assert run(a,'assets','duplicate')['duplicates']
    assert not run(a,'assets','unused')['candidates']
    Image.new('RGB',(20,20),'white').save(file)
    assert run(a,'assets','replace','image.webp',file)['path']=='image.webp'
    assert run(a,'assets','list')['assets']
    assert run(a,'undo')['undone']=='copy'


def test_editing_locks_feedback_and_wiki(tmp_path):
    project=tmp_path/'demo'
    info=run(tmp_path,'init',project)
    page=run(project,'inspect','2')
    uid=page['id']
    assert run(project,'timing','--target','1m')['overBySeconds']<0
    run(project,'lock','acquire',uid,'--owner','a')
    run(project,'lock','acquire',uid,'--owner','b',fail=True)
    assert run(project,'lock','list')[0]['owner']=='a'
    run(project,'lock','release',uid,'--owner','a')
    run(project,'page','rename',uid,'新版','--snippet','甲乙丙丁')
    assert run(project,'inspect',uid)['title']=='新版'
    run(project,'page','split',uid,'--at','2')
    assert run(project,'inspect','3')['snippet']=='丙丁'
    run(project,'page','merge','2','3')
    assert run(project,'inspect',uid)['snippet']=='甲乙\n丙丁'
    assert run(project,'undo')['undone']=='merge'
    doc=tmp_path/'example.md'
    doc.write_text('# 引力实验\n星云与星团',encoding='utf8')
    run(project,'wiki','add','physics','--from',doc)
    assert run(project,'wiki','search','星云与星团')['articles'][0]['id']=='physics'
    folder=project/'.creator/feedback'/info['module']/'1'
    folder.mkdir(parents=True)
    (folder/'note.json').write_text(json.dumps(dict(course=info['module'],page=uid,id=1,status='resolved')))
    (folder/'after.png').write_bytes(b'example')
    assert run(project,'feedback','reopen','1')['status']=='open'
    out=tmp_path/'notes'
    run(project,'feedback','export',out)
    assert next((out/'1').glob('after-*.png')).read_bytes()==b'example'


def test_copy_pack_and_migrate(tmp_path):
    p=tmp_path/'lesson'
    meta=run(tmp_path,'init',p)
    folder=Path(meta['modulePath'])
    img=folder/'assets'/'x.png'
    img.parent.mkdir(exist_ok=True)
    Image.new('RGB',(24,24),'yellow').save(img)
    f=folder/'pages/CoverPage/CoverPage.tsx'
    f.write_text(f.read_text(encoding='utf8')+"\nimport {moduleAssetUrl} from '@shuku/course-runtime/react/assets';\nexport const image=moduleAssetUrl('x.png');\n",encoding='utf8')
    before=f.read_bytes()
    run(tmp_path,'pack',p,'--copy','--in-place','--checks','basic',fail=True)
    report=run(tmp_path,'pack',p,'--checks','basic')
    assert img.exists() and f.read_bytes()==before
    with zipfile.ZipFile(report['output']) as z:
        assert any(n.endswith('x.webp') for n in z.namelist())
        assert b'x.webp' in z.read(next(n for n in z.namelist() if n.endswith('CoverPage.tsx')))
    new=tmp_path/'loaded'
    run(tmp_path,'import',report['output'],'--to',new)
    assert run(new,'inspect')['id']==meta['module']
    clone=tmp_path/'new'
    run(tmp_path,'clone',new,'--to',clone)
    assert run(clone,'inspect')['id']!=meta['module']
    run(tmp_path,'migrate',new,'--to',tmp_path/'m')
    with zipfile.ZipFile(tmp_path/'bad.zip','w') as z:
        z.writestr('../invalid','x')
    run(tmp_path,'import','bad.zip','--to','invalid-project',fail=True)
    assert not (tmp_path/'invalid-project').exists()
    outline=folder/'outlines.json'
    d=json.loads(outline.read_text(encoding='utf8'))
    d.pop('path')
    outline.write_text(json.dumps(d))
    run(p,'repair','--dry-run')
    assert 'path' not in json.loads(outline.read_text())
    run(p,'repair','--apply')
    assert json.loads(outline.read_text())['path'].endswith(meta['module'])


def test_verification_detects_external_edit(tmp_path):
    p=tmp_path/'draft'
    run(tmp_path,'init',p,'--mode','draft')
    run(p,'create','1','--record','checked')
    assert run(p,'status')['verification'][0]['result']=='current'
    f=next(p.glob('modules/*/pages/CoverPage/CoverPage.tsx'))
    with f.open('a') as fp:
        fp.write('\n// changed\n')
    assert run(p,'check','freshness')['verification'][0]['result']=='stale'


def test_preview_reuse(tmp_path):
    p=tmp_path/'lesson'
    run(tmp_path,'init',p)
    proc=subprocess.Popen(['node',CLI,'preview',p,'--no-open'],stdout=subprocess.PIPE,stderr=subprocess.PIPE)
    try:
        for _ in range(50):
            info=run(p,'preview','status')
            if info['running']:
                break
            time.sleep(.1)
        assert info['running']
        raw=subprocess.check_output(['node',CLI,'preview',p,'--no-open','--page','1'],timeout=12)
        assert info['url'].encode() in raw
        assert not run(p,'preview','stop')['running']
        assert proc.wait(timeout=8)==0
    finally:
        if proc.poll() is None:
            run(p,'preview','stop')
            proc.terminate()



def test_background_per_course(tmp_path):
    from concurrent.futures import ThreadPoolExecutor
    from shutil import copytree
    project=tmp_path/'two lessons'
    a=Path(run(tmp_path,'init',project)['modulePath'])
    b=Path(run(tmp_path,'init',tmp_path/'other')['modulePath'])
    b=copytree(b,a.parent/b.name)

    def start(module):
        return subprocess.check_output(['node',CLI,'preview',project,'--background','--no-open',
                                        '--module',module.name],encoding='utf8',timeout=25).strip()
    try:
        with ThreadPoolExecutor(3) as pool:
            first,second,again=pool.map(start,[a,b,a])
        assert first==again and first!=second
        one=run(a,'preview','status')
        two=run(project,'preview','status','--module',b.name)
        assert one['port']!=two['port'] and one['pid']!=two['pid']
        assert first==one['url']+'?course='+a.name
        assert second==two['url']+'?course='+b.name
        assert not run(a,'preview','stop')['running']
        assert run(b,'preview','status')['pid']==two['pid']
    finally:
        for folder in (a,b):
            run(folder,'preview','stop')
