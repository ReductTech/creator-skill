"""Local project and asset operations. Never execute imported sources."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import sys
import tempfile
import uuid
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from common.image_policy import IMAGE_SUFFIXES, inspect_image
from common.skzip import safe_name, MAX_FILES, MAX_BYTES, MAX_FILE_BYTES
from common.submission_policy import blocked_reason
from module.source_inputs import linked
from module.source_media import prepare_media

ROOT = Path(__file__).resolve().parents[1]
CODE = {'.tsx','.jsx','.ts','.js','.css','.json','.md','.mjs'}
SKIP = {'node_modules','.git','dist','.creator','_scratchpad','__pycache__'}


def require(value, message):
    if not value:
        raise ValueError(message)


def walk(root):
    if not root.exists():
        return
    require(not linked(root), f'不支持链接目录 {root}')
    for p in root.iterdir():
        if p.name in SKIP or p.name.startswith('.'):
            continue
        require(not linked(p), f'不支持链接 {p}')
        if p.is_dir():
            yield from walk(p)
        elif p.is_file():
            yield p


def digest(p):
    h = hashlib.sha256()
    with p.open('rb') as f:
        for chunk in iter(lambda:f.read(262144), b''):
            h.update(chunk)
    return h.hexdigest()


def asset_path(root, name):
    name = safe_name(name.replace('\\','/'))
    p = root
    for part in name.split('/'):
        require(not part.startswith('.') and part.rstrip(' .') == part,'素材路径无效')
        p = p / part
        require(not p.is_symlink() and (not p.exists() or not linked(p)), '素材路径不能包含链接')
    return p


def assets(folder, args):
    root = folder / 'assets'
    require(not root.is_symlink() and (not root.exists() or not linked(root)), '素材目录不能是链接')
    action, *items = args
    if action in ('add','replace'):
        replacing = action == 'replace'
        require(len(items)==(2 if replacing else 1), 'assets add 文件 或 assets replace 已有相对路径 新文件')
        source = Path(items[-1]).resolve(strict=True)
        require(source.is_file() and source.stat().st_size <= MAX_FILE_BYTES,'素材过大或不是普通文件')
        suffix = source.suffix.lower()
        require(suffix in IMAGE_SUFFIXES | {'.mp3','.wav','.m4a','.mp4','.mov','.webm','.ogg','.glb','.gltf','.csv','.woff2','.mpg','.flac','.aac','.json'}, '暂不支持此素材格式')
        name = source.stem + suffix
        with tempfile.TemporaryDirectory() as tmp:
            data = source
            if suffix in {'.svg','.webp'}:
                inspect_image(name,source.read_bytes())
            elif suffix in IMAGE_SUFFIXES:
                key = 'modules/'+folder.name+'/assets/'+name
                result, report, _ = prepare_media({key:source},Path(tmp))
                require(report['status']=='passed',str(report['issues']))
                name = source.stem+'.webp'
                data = result['modules/'+folder.name+'/assets/'+name]
            require(not blocked_reason('modules/'+folder.name+'/assets/'+name,data.read_bytes()[:512]),'禁止的素材内容')
            dest = asset_path(root,items[0] if replacing else name)
            same = False
            if replacing:
                require(dest.is_file() and dest.suffix.lower()==data.suffix.lower(), '替换需保持目标格式与引用路径')
            else:
                h = digest(data)
                for item in walk(root):
                    if item.suffix.lower()==data.suffix.lower() and item.stat().st_size==data.stat().st_size and digest(item)==h:
                        dest,same = item,True
                        break
                if not same and dest.exists():
                    dest = dest.with_name(dest.stem+'-'+h[:12]+dest.suffix)
            if not same:
                dest.parent.mkdir(parents=True,exist_ok=True)
                with tempfile.NamedTemporaryFile(dir=dest.parent,delete=False) as f:
                    temp = Path(f.name)
                try:
                    shutil.copyfile(data,temp)
                    if replacing:
                        os.replace(temp,dest)
                    else:
                        os.link(temp,dest)
                finally:
                    temp.unlink(missing_ok=True)
            rel = dest.relative_to(root).as_posix()
            return dict(path=rel,bytes=dest.stat().st_size,reused=same,reference='moduleAssetUrl('+json.dumps(rel,ensure_ascii=False)+')')
    paths = {p.relative_to(root).as_posix():p for p in walk(root)}
    if action in ('usage','preview'):
        require(len(items)==1 and items[0] in paths,'请指定已有的素材相对路径')
        paths = {items[0]:paths[items[0]]}
    else:
        require(not items,'参数过多')
    if action=='duplicate':
        groups={}
        for k,p in paths.items():
            groups.setdefault(digest(p),[]).append(k)
        return dict(duplicates=[v for v in groups.values() if len(v)>1])
    refs = {k:[] for k in paths}
    if action in ('usage','unused'):
        for f in walk(folder):
            if root in f.parents or f.suffix not in CODE:
                continue
            for i,line in enumerate(f.read_text(encoding='utf-8-sig').splitlines(),1):
                for name in refs:
                    if name in line:
                        refs[name].append(f.relative_to(folder).as_posix()+':'+str(i))
        if action=='usage':
            return dict(usage=refs)
        return dict(candidates=[k for k,v in refs.items() if not v],warning='按文本引用筛选，动态路径需人工核对，未删除文件。')
    if action=='preview':
        import webbrowser
        f=paths[items[0]]
        require(f.suffix.lower() in IMAGE_SUFFIXES | {'.mp4','.webm','.wav','.mp3','.m4a'},'只预览图片、音视频')
        if f.suffix.lower() in IMAGE_SUFFIXES:
            if f.suffix.lower() in ('.svg','.webp'):
                inspect_image(f.name,f.read_bytes())
        return dict(path=str(f),opened=webbrowser.open(f.as_uri()))
    return dict(assets=[dict(path=k,bytes=p.stat().st_size) for k,p in paths.items()])


def valid_id(value):
    try:
        return str(uuid.UUID(str(value)))==value
    except ValueError:
        return False


def modules(source, selector=None):
    folder = source / 'modules' if (source/'modules').is_dir() else source
    candidates = [folder] if (folder/'outlines.json').is_file() else [p for p in folder.iterdir() if (p/'outlines.json').is_file() and p.name!='shared']
    for p in candidates:
        require(not linked(p) and not linked(p/'outlines.json'),'不支持链接课程')
        d = json.loads((p/'outlines.json').read_text(encoding='utf-8-sig'))
        if not selector or selector in [p.name,d.get('id'),d.get('alias'),(d.get('moduleIdentity') or {}).get('alias')]:
            yield p,d


def extract(archive, dest):
    with zipfile.ZipFile(archive) as z:
        rows=z.infolist()
        require(0<len(rows)<=MAX_FILES and sum(row.file_size for row in rows)<=MAX_BYTES,'ZIP 超出限制')
        seen=set()
        for row in rows:
            n=safe_name(row.filename)
            require(n.casefold() not in seen and row.file_size<=MAX_FILE_BYTES and not row.is_dir() and not row.flag_bits&1,'ZIP 文件重复、过大或加密')
            seen.add(n.casefold())
            parts=n.split('/')
            require(all(not x.startswith('.') and x==x.rstrip(' .') and x not in SKIP for x in parts),'ZIP 包含非课程文件')
            require(n=='course-styles.json' or (len(parts)>=3 and parts[0]=='modules' and valid_id(parts[1])),'需要 Creator 源码 ZIP')
            data=z.read(row)
            require(not blocked_reason(n,data[:512]),'非课程源码 '+n)
            p=dest/n
            p.parent.mkdir(parents=True,exist_ok=True)
            with p.open('xb') as f:
                f.write(data)


def transfer(cmd, source, dest, selector):
    require(not dest.exists() and not dest.is_symlink() and source not in dest.parents,'目标必须是源目录外的新目录')
    dest.parent.mkdir(parents=True,exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dest.parent) as temp:
        tmp=Path(temp)
        if cmd=='import':
            extract(source,tmp/'incoming')
            source=tmp/'incoming'
        found=list(modules(source,selector))
        require(found and (not selector or len(found)==1),'未找到课程或课程选择不唯一')
        project=tmp/'project'
        root=project/'modules'
        changes=[]
        for p,d in found:
            old=d.get('id') or p.name
            new=str(uuid.uuid4()) if cmd=='clone' or not valid_id(old) else old
            if cmd=='import':
                require(old==p.name and (d.get('moduleIdentity') or {}).get('id')==old,'课程身份不一致')
            mapping={}
            if old!=new and valid_id(old):
                mapping[old]=new
            seen=set()
            for page in d['pages']:
                pid=page.get('id')
                require(not pid or pid not in seen,'重复的页面标识')
                seen.add(pid)
                if cmd=='import':
                    require(valid_id(pid),'非法页面 UUID')
                if cmd=='clone' or not valid_id(pid):
                    page['id']=str(uuid.uuid4())
                    if valid_id(pid):
                        mapping[pid]=page['id']
                page.setdefault('snippet','')
            d.update(id=new,path='/modules/'+new,moduleIdentity={**(d.get('moduleIdentity') or {}),'version':1,'id':new})
            if cmd=='clone':
                d.pop('alias',None)
                d['moduleIdentity'].pop('alias',None)
            target=root/new
            target.mkdir(parents=True)
            for f in walk(p):
                rel=f.relative_to(p).as_posix()
                for a,b in mapping.items():
                    rel=rel.replace(a,b)
                dst=target/rel
                dst.parent.mkdir(parents=True,exist_ok=True)
                if rel=='outlines.json':
                    continue
                if mapping and f.suffix.lower() in CODE:
                    s=f.read_text(encoding='utf-8-sig')
                    for a,b in mapping.items():
                        s=s.replace(a,b)
                    dst.write_text(s,encoding='utf8')
                else:
                    shutil.copyfile(f,dst)
            text=json.dumps(d,ensure_ascii=False,indent=2)
            for a,b in mapping.items():
                text=text.replace(a,b)
            (target/'outlines.json').write_text(text+'\n',encoding='utf8')
            changes.append(dict(module=new,pages=len(d['pages']),ids=mapping))
        if (source/'course-styles.json').is_file():
            shutil.copyfile(source/'course-styles.json',project/'course-styles.json')
        shared=found[0][0].parent/'shared'
        if cmd=='import' or not (shared/'style.json').is_file():
            shared=ROOT/'shared'
        for f in walk(shared):
            dst=root/'shared'/f.relative_to(shared)
            dst.parent.mkdir(parents=True,exist_ok=True)
            shutil.copyfile(f,dst)
        project.rename(dest)
    return dict(project=str(dest),courses=changes)


def diagnose(source, selector, apply):
    issues=[]
    changes=[]
    for p,d in modules(source,selector):
        name=p.name
        if not valid_id(name):
            issues.append(dict(module=name,error='目录需要 UUID，请运行 migrate'))
            continue
        update={}
        if d.get('id')!=name or (d.get('moduleIdentity') or {}).get('id')!=name:
            issues.append(dict(module=name,error='课程身份冲突，需要核对来源，未自动更改'))
        if d.get('path')!='/modules/'+name:
            update['path']='/modules/'+name
        if not d.get('ppt') and (p/'Presentation.tsx').is_file() and not d.get('entry'):
            update['ppt']={'entry':'Presentation.tsx'}
        entry=(d.get('ppt') or update.get('ppt') or {}).get('entry') or d.get('entry')
        if not entry or not asset_path(p,entry).is_file():
            issues.append(dict(module=name,error='找不到入口',entry=entry))
        else:
            code=(p/entry).read_text(encoding='utf-8-sig')
            for i,page in enumerate(d.get('pages',[]),1):
                if not valid_id(page.get('id')) or page['id'] not in code and not re.search(r'\.pages\[\s*'+str(i-1)+r'\s*\]',code):
                    issues.append(dict(page=i,module=name,error='静态注册未确认，请核对动态入口或缺失页面'))
        for file in walk(p):
            if file.suffix in ('.tsx','.ts','.jsx','.js'):
                code=file.read_text(encoding='utf-8-sig')
                for x in re.findall(r"""moduleAssetUrl\(\s*['"]([^'"]+)['"]""",code):
                    if not asset_path(p/'assets',x).is_file():
                        issues.append(dict(file=str(file),missingAsset=x))
                for x in re.findall(r"""(?:from\s*|import\s*)['"](\.[^'"]+)['"]""",code):
                    base=(file.parent/x).resolve()
                    if not base.is_relative_to(p.resolve()) or not any(Path(str(base)+s).is_file() for s in ('','.tsx','.ts','.js','.jsx','/index.ts','/index.tsx')):
                        issues.append(dict(file=str(file),missingImport=x))
        changes.append(dict(module=name,changes=update))
        if apply and update:
            f=p/'outlines.json'
            require(json.loads(f.read_text(encoding='utf-8-sig'))==d,'大纲发生变化')
            d.update(update)
            with tempfile.NamedTemporaryFile('w',encoding='utf8',dir=p,delete=False) as out:
                json.dump(d,out,ensure_ascii=False,indent=2)
            os.replace(out.name,f)
    require(changes or issues,'未找到课程')
    return dict(issues=issues,plan=changes,applied=apply)


def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('command')
    parser.add_argument('items',nargs='*')
    parser.add_argument('--project',type=Path)
    parser.add_argument('--module')
    parser.add_argument('--to',type=Path)
    flags=parser.add_mutually_exclusive_group()
    flags.add_argument('--apply',action='store_true')
    flags.add_argument('--dry-run',action='store_true')
    a=parser.parse_intermixed_args()
    if a.command=='assets':
        require(a.items and not a.apply and not a.dry_run and not a.to, '素材命令不支持这些参数')
        candidates=list(modules((a.project or Path.cwd()).resolve(),a.module))
        require(len(candidates)==1,'请指定唯一课程 --module UUID')
        return assets(candidates[0][0],a.items)
    require(not (a.command!='repair' and (a.apply or a.dry_run)), '仅 repair 支持 --apply 和 --dry-run')
    source=(a.project or (Path(a.items.pop(0)) if a.items else Path.cwd())).resolve(strict=True)
    if a.command in ('clone','migrate','import'):
        dest=a.to or (Path(a.items.pop(0)) if a.items else None)
        require(dest and not a.items,'请指定新目录 --to')
        require(not dest.is_symlink(),'目标不能为链接')
        return transfer(a.command,source,dest.resolve(),a.module)
    require(not a.items and (not a.apply or a.command=='repair'),'请确认参数，仅 repair 支持 --apply')
    return diagnose(source,a.module,a.apply)


if __name__=='__main__':
    try:
        print(json.dumps(main(),ensure_ascii=False))
    except (ValueError,KeyError,TypeError,OSError,zipfile.BadZipFile) as exc:
        print(json.dumps(dict(error=str(exc)),ensure_ascii=False),file=sys.stderr)
        sys.exit(1)

