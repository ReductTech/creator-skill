import importlib.util
import os
import json
from pathlib import Path
import subprocess
import sys
import threading
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer

import pytest

from tools import catalog,main as tools_main
from module.init_module import initialize
from checks.course_consistency import compare_course
from media import capture_slides
from checks.inspect_assets import inspect_assets

ROOT=Path(__file__).resolve().parents[2]
SKILL=Path(__file__).resolve().parents[2]
OUTLINE={"title":"Example","pages":[{"id":"f2ac1473-665f-46f8-bcb1-53c9438f6482","title":"First","snippet":"Notes"}]}


def test_catalog_entries_exist_and_ids_are_unique():
    tools=catalog()
    assert len({tool['id'] for tool in tools})==len(tools)
    assert {'module.identity','capture.slides','check.module','assets.upload'} <= {tool['id'] for tool in tools}
    assert not any(tool['category']=='specialized' for tool in tools)


def test_unknown_tool_fails_without_launching(monkeypatch):
    monkeypatch.setattr(subprocess,'run',lambda *a,**kw:pytest.fail('must not launch'))
    assert tools_main(['missing-tool'])==2


def test_every_tool_help_is_safe_and_available():
    for tool in catalog():
        result=subprocess.run([sys.executable,str(SKILL/'scripts/tools.py'),tool['id'],'--help'],capture_output=True,text=True,timeout=15)
        assert result.returncode==0,(tool['id'],result.stderr)
        assert result.stdout.strip(),tool['id']


def test_initializer_dry_run_writes_nothing_and_actual_run_never_overwrites(tmp_path):
    result=initialize(tmp_path,'2e5c4732-a40a-4d20-b954-a61507aabc75',OUTLINE,True)
    assert result['dry_run'] and list(tmp_path.iterdir())==[]
    result=initialize(tmp_path,'2e5c4732-a40a-4d20-b954-a61507aabc75',OUTLINE)
    directory=tmp_path/'modules/2e5c4732-a40a-4d20-b954-a61507aabc75'
    assert (directory/'GuidePage.tsx').is_file()
    assert (tmp_path/'modules/2e5c4732-a40a-4d20-b954-a61507aabc75/assets').is_dir()
    before={p.name:p.read_bytes() for p in directory.iterdir() if p.is_file()}
    with pytest.raises(ValueError,match='already exists'):initialize(tmp_path,'2e5c4732-a40a-4d20-b954-a61507aabc75',OUTLINE)
    assert before=={p.name:p.read_bytes() for p in directory.iterdir() if p.is_file()}
    # Reuse the actual module validator rather than duplicating expected file rules.
    from checks.validate_module import validate_modules
    assert validate_modules(tmp_path)==[]


def test_initializer_rejects_duplicate_pages_and_copied_identity(tmp_path):
    with pytest.raises(ValueError,match='Duplicate page'):initialize(tmp_path,'2e5c4732-a40a-4d20-b954-a61507aabc75',{**OUTLINE,'pages':OUTLINE['pages']*2})
    with pytest.raises(ValueError,match='copied moduleIdentity'):initialize(tmp_path,'2e5c4732-a40a-4d20-b954-a61507aabc75',{**OUTLINE,'moduleIdentity':{'id':'copied'}})
    assert list(tmp_path.iterdir())==[]


def test_consistency_detects_ppt_guide_and_notes_drift():
    valid={'scenes':[{'id':'f2ac1473-665f-46f8-bcb1-53c9438f6482','title':'First','notesText':'Notes'}],'guideIds':['f2ac1473-665f-46f8-bcb1-53c9438f6482']}
    assert compare_course(OUTLINE,valid)=={'errors':[],'warnings':[]}
    drift={'scenes':[{'id':'different','title':'First'}],'guideIds':['other']}
    assert len(compare_course(OUTLINE,drift)['errors'])==2
    notes={'scenes':[{'id':'f2ac1473-665f-46f8-bcb1-53c9438f6482','title':'Changed','notesText':'Different notes'}],'guideIds':['f2ac1473-665f-46f8-bcb1-53c9438f6482']}
    assert len(compare_course(OUTLINE,notes)['warnings'])==2


def test_consistency_marks_unreadable_guide_as_unverified():
    snapshot={'scenes':[{'id':OUTLINE['pages'][0]['id'],'title':'First','notesText':'Notes'}], 'guideIds':None}
    report=compare_course(OUTLINE,snapshot)
    assert report['errors']==[] and report['unverified']
    assert compare_course(OUTLINE,{**snapshot,'guideApplicable':False})=={'errors':[],'warnings':[]}


def test_asset_duplicates_are_reported_without_deleting(tmp_path):
    result=initialize(tmp_path,'2e5c4732-a40a-4d20-b954-a61507aabc75',OUTLINE)
    folder=tmp_path/'modules/2e5c4732-a40a-4d20-b954-a61507aabc75/assets'
    (folder/'a.png').write_bytes(b'same')
    (folder/'b.png').write_bytes(b'same')
    report=inspect_assets(tmp_path,'2e5c4732-a40a-4d20-b954-a61507aabc75',True)
    assert report['duplicateGroups']==[['a.png','b.png']]
    assert (folder/'a.png').exists() and (folder/'b.png').exists()


def test_slide_ids_cannot_escape_output_directory():
    for invalid in ['../escape','a/b','a\\b','..','']:
        with pytest.raises(ValueError):capture_slides.safe_slide_id(invalid)


def test_real_capture_uses_existing_engine_for_default_and_click_states(tmp_path, monkeypatch):
    monkeypatch.setenv("CREATOR_SKILL_PROJECT_ROOT", str(tmp_path))
    pytest.importorskip('playwright')
    from PIL import Image
    html='''<html><style>html,body{margin:0}main{width:1600px;height:900px;background:rgb(255,0,0)}</style><main class="ppt-slide-surface" data-scene-deck-capture data-deck-id="fixture" data-scene-id="one" data-scene-ids='["one"]'><button onclick="this.parentNode.style.background='rgb(0,0,255)'">Change</button></main></html>'''
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            self.send_response(200);self.send_header('Content-Type','text/html');self.end_headers();self.wfile.write(html.encode())
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),Handler)
    thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start()
    try:
        try:
            with capture_slides.browser_session(f'http://127.0.0.1:{server.server_port}') as (context,address):
                assert capture_slides.scene_ids(context,address,'fixture')==['one']
                before=capture_slides.capture_slide(context,address,'fixture','one',0)
                after=capture_slides.capture_slide(context,address,'fixture','one',0,[{'action':'click','selector':'button'}])
                assert before.size==after.size==(1600,900)
                assert before.getpixel((1000,500))==(255,0,0)
                assert after.getpixel((1000,500))==(0,0,255)
                # Exercise the command's UUID/page/state layout with real captures.
                from contextlib import nullcontext
                monkeypatch.setattr(capture_slides, 'ROOT', tmp_path)
                monkeypatch.setattr(capture_slides, 'resolve_module', lambda requested: (tmp_path, 'fixture', 'fixture-uuid'))
                monkeypatch.setattr(capture_slides, 'browser_session', lambda url, **kwargs: nullcontext((context,address)))
                command=['--module','fixture','--slide','one','--settle-ms','0']
                assert capture_slides.main(command)==0
                actions=tmp_path/'actions.json'
                actions.write_text(json.dumps({'one':[{'action':'click','selector':'button'}]}),encoding='utf-8')
                assert capture_slides.main(command+['--actions',str(actions),'--state','changed'])==0
                folder=tmp_path/'_scratchpad/screenshots'
                with Image.open(folder/'one.png') as saved:
                    assert saved.size==(1600,900) and saved.getpixel((1000,500))==(255,0,0)
                with Image.open(folder/'one/changed.png') as saved:
                    assert saved.size==(1600,900) and saved.getpixel((1000,500))==(0,0,255)
                assert capture_slides.main(command+['--format','thumbnails'])==0
                official=tmp_path/'assets/shuku-thumbnails'
                with Image.open(official/'one.webp') as saved:
                    assert saved.size==(1600,900) and saved.format=='WEBP'
                    assert saved.getpixel((200,100))[0]>250
                with Image.open(tmp_path/'assets/course-covers/one.webp') as cover:
                    assert cover.size==(1600,900) and cover.format=='WEBP'
                assert not (official/'one/changed.png').exists()
                assert capture_slides.main(command+['--format','both'])==0
                assert capture_slides.main(command+['--format','thumbnails','--state','changed'])==2
                assert capture_slides.main(command+['--actions',str(actions)])==2
                assert capture_slides.main(command+['--state','../escape'])==2
        except RuntimeError as exc:
            if 'No supported Chromium' in str(exc):pytest.skip(str(exc))
            raise
    finally:server.shutdown();server.server_close();thread.join(timeout=5)


@pytest.mark.skipif(not os.environ.get('CREATOR_SKILL_TEST_SHUKU_ROOT'), reason='Explicit Shuku checkout required for current runtime aliases')
def test_generated_scaffold_distinguishes_project_baseline_from_new_errors(tmp_path):
    from module.init_module import plan_module
    _,files=plan_module(tmp_path,'2e5c4732-a40a-4d20-b954-a61507aabc75',OUTLINE)
    result=subprocess.run(['node',str(Path(__file__).with_name('typecheck_scaffold.mjs'))],input=json.dumps(files),text=True,capture_output=True,cwd=ROOT,timeout=60,
                          env={**os.environ,'CREATOR_SKILL_PROJECT_ROOT':str(ROOT)})
    report=json.loads(result.stdout)
    assert report['environmentErrors']==[],report
    assert report['newIssues']==[],report
    assert report['coverage']['baselineCompared']
    assert report['status']==('blocked' if report['existingIssues'] else 'passed')
    assert result.returncode==(2 if report['existingIssues'] else 0)



def test_initializer_asset_failure_does_not_register_partial_course(tmp_path):
    (tmp_path/'modules').write_text('not a directory')
    with pytest.raises(OSError):initialize(tmp_path,'2e5c4732-a40a-4d20-b954-a61507aabc75',OUTLINE)
    assert not (tmp_path/'modules/2e5c4732-a40a-4d20-b954-a61507aabc75').exists()


def test_capture_entrypoint_is_owned_by_the_independent_skill():
    import os
    environment={**os.environ,'PYTHONPATH':str(ROOT/'backend/src')}
    result=subprocess.run([sys.executable,str(Path(__file__).resolve().parents[1]/'tools.py'),'capture.thumbnails','--help'],cwd=ROOT,env=environment,text=True,capture_output=True,timeout=10)
    assert result.returncode==0,result.stderr
