"""Raw UTF-8 SVG bytes bind identical assets/definitions across all readers."""
from contextlib import contextmanager
from functools import partial
from hashlib import sha256
from http.server import SimpleHTTPRequestHandler,ThreadingHTTPServer
import json
from pathlib import Path
import re
import subprocess
import shutil
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import quote
import unittest

from scripts.component_extraction.component_library_page import build_library_page
from scripts.component_extraction.examples.group_roundtrip import roundtrip
from scripts.component_extraction.group_api import operate


def fixture(root,endings=('\r\n','\r\n')):
    index=root/'catalogue';index.mkdir();components=[];entries=[];instances=[];raw={}
    for n,eol in enumerate(endings):
        key='component-byte-'+str(n)
        svg=(('\ufeff' if n else '')+'<svg xmlns="http://www.w3.org/2000/svg" viewBox="-2 3 24 14">'+eol+
             '<desc>原始字节：α 与中文</desc>'+eol+'<path id="shape" d="M0 4H20V14H0Z" fill="teal"/>'+eol+'</svg>'+eol).encode('utf-8')
        folder=root/'component-library/components'/key;folder.mkdir(parents=True);(folder/'component.svg').write_bytes(svg)
        rep=index/'entries'/key;rep.mkdir(parents=True);(rep/'representative.svg').write_bytes(svg)
        entries.append({'entry_id':'asset-'+str(n),'name':key,'representative_instance_id':key,
            'representative_svg':'entries/'+key+'/representative.svg','source_instance_count':1,'variants':[{'instance_ids':[key]}]})
        instances.append({'instance_id':key,'component_id':key,'name':key,'original_svg':'../component-library/components/'+key+'/component.svg','associated_labels':[]})
        components.append({'svg_file':'component-library/components/'+key+'/component.svg','name':key,
            'source_component_id':key,'source_instance_id':key,'viewBox':[-2,3,24,14],'matrix':[1,0,0,1,50*n,20]})
        raw[key]=svg
    catalogue={'entries':entries,'instances':instances,'assemblies':[]}
    file=root/'fixture.json';file.write_bytes(json.dumps({'components':components},ensure_ascii=False).encode('utf-8'))
    return index,catalogue,file,raw


def registry(path):
    text=path.read_bytes().decode('utf-8');match=re.search(r'<script id="component-data" type="application/json">(.*?)</script>',text,re.S)
    return json.loads(match[1])


@contextmanager
def browser(root):
    from scripts.media import capture_slides
    from playwright.sync_api import sync_playwright
    class Handler(SimpleHTTPRequestHandler):
        def log_message(self,*args):pass
    server=ThreadingHTTPServer(('127.0.0.1',0),partial(Handler,directory=str(root)));Thread(target=server.serve_forever,daemon=True).start()
    capture_slides.load_dependencies()
    try:
        with sync_playwright() as pw,capture_slides.launch_browser(pw) as engine:
            context=engine.new_context(permissions=['clipboard-read','clipboard-write']);page=context.new_page()
            page.goto('http://127.0.0.1:'+str(server.server_address[1])+'/pages/'+quote('组件库.html'))
            yield page
    finally:server.shutdown();server.server_close()


class SvgByteIdentityTests(unittest.TestCase):
    def test_registry_download_and_original_bytes_preserve_all_line_endings(self):
        for ending in ('\r\n','\n','\r','\r\n\n'):
            with self.subTest(ending=repr(ending)),TemporaryDirectory() as tmp:
                root=Path(tmp);index,cat,_,raw=fixture(root,(ending,ending));out=root/'pages'
                result=build_library_page(cat,index,out);records=registry(out/'组件库.html')
                for r in records:self.assertEqual(r['svg'].encode('utf-8'),raw[r['sourceComponentId']])
                for name,value in result['actual_export_svg_sha256'].items():
                    self.assertEqual(sha256((out/name).read_bytes()).hexdigest(),value)
                self.assertEqual(set(result['actual_export_svg_sha256'].values()),{sha256(v).hexdigest() for v in raw.values()})

    def test_Python_and_Node_examples_produce_identical_assets_and_group_definition(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);_,_,file,raw=fixture(root);py=roundtrip(file)
            script=Path(__file__).resolve().parents[1]/'examples/group_roundtrip.cjs'
            run=subprocess.run([shutil.which('node'),str(script),str(file),str(root/'node-output')],capture_output=True,text=True,encoding='utf-8')
            self.assertEqual(run.returncode,0,run.stderr);js=json.loads((root/'node-output/result.json').read_text('utf-8'))
            expected={'svg-'+sha256(v).hexdigest() for v in raw.values()}
            self.assertEqual(set(py['state']['assets']),expected);self.assertEqual(py['state']['assets'],js['state']['assets'])
            self.assertEqual(py['definition']['definition_id'],js['definition']['definition_id'])
            for key,value in raw.items():self.assertEqual((root/'component-library/components'/key/'component.svg').read_bytes(),value)

    def test_native_clipboard_and_browser_save_match_Python_and_reuse_one_definition(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);index,cat,file,raw=fixture(root);build_library_page(cat,index,root/'pages');py=roundtrip(file)
            components=json.loads(file.read_text('utf-8'))['components']
            with browser(root) as page:
                for key,value in raw.items():
                    page.evaluate('async key=>{libraryClipboard.select(key);await libraryClipboard.copySelected()}',key)
                    p=json.loads(page.evaluate('navigator.clipboard.readText()'));self.assertEqual(p['svg'].encode('utf-8'),value)
                    self.assertEqual(page.evaluate('svg=>PaperFigureGroups.hash(svg)',p['svg']),sha256(value).hexdigest())
                result=page.evaluate('''async components=>{
                    const records=JSON.parse(document.querySelector('#component-data').textContent);let s=PaperFigureGroups.scene();
                    async function op(action,parameters){const r=await PaperFigureGroups.operate(s,action,parameters);if(r.status!=='success')throw Error(r.error.message);s=r.state;return r.result;}
                    const ids=[];for(const c of components){const p={...c,svg:records.find(r=>r.sourceComponentId===c.source_component_id).svg};delete p.svg_file;ids.push((await op('component_add',p)).component_id);}
                    await op('select',{ids});const g=(await op('group',{name:'共享素材组合'})).group_id;
                    await op('group_update',{id:g,translate:[20,15]});await op('group_update',{id:g,scale:1.25});
                    const first=await op('group_save',{id:g,name:'共享素材组合'});const second=await op('group_save',{id:g,name:'共享素材组合'});
                    return {definition:first.definition,assets:s.assets,count:Object.keys(s.catalogue.definitions).length,reused:second.reused_definition};
                }''',components)
                self.assertEqual(result['definition']['definition_id'],py['definition']['definition_id'])
                self.assertEqual(result['assets'],py['state']['assets']);self.assertEqual(result['count'],1);self.assertTrue(result['reused'])

    def test_legacy_saved_catalogue_is_retained_loadable_and_not_rewritten(self):
        with TemporaryDirectory() as tmp:
            root=Path(tmp);index,cat,file,raw=fixture(root);build_library_page(cat,index,root/'pages')
            # Legacy normalization is reproduced in memory only, never applied
            # to the original SVGs or deduplication algorithm.
            def group(use_legacy):
                s=None;ids=[]
                for c in json.loads(file.read_text('utf-8'))['components']:
                    p={k:v for k,v in c.items() if k!='svg_file'};p['svg']=raw[c['source_component_id']].decode('utf-8')
                    if use_legacy:p['svg']=p['svg'].replace('\r\n','\n')
                    r=operate(s,'component_add',p);self.assertEqual(r['status'],'success');s=r['state'];ids.append(r['result']['component_id'])
                r=operate(s,'group',{'ids':ids,'name':'已保存素材'});return r['state'],r['result']['group_id']
            legacy,key=group(True);old=operate(legacy,'group_save',{'id':key,'name':'旧素材，请保留'})
            old_catalogue=old['state']['catalogue'];old_id=old['result']['definition']['definition_id'];new,key=group(False)
            with browser(root) as page:
                page.evaluate('c=>localStorage.setItem(PaperFigureGroupCanvas.catalogueStorageKey,JSON.stringify(c))',old_catalogue)
                before=page.evaluate('localStorage.getItem(PaperFigureGroupCanvas.catalogueStorageKey)')
                page.reload();self.assertEqual(page.evaluate('localStorage.getItem(PaperFigureGroupCanvas.catalogueStorageKey)'),before)
                page.goto(page.url.rsplit('/',1)[0]+'/'+quote('复用画布.html'))
                page.evaluate('async s=>await reuseCanvas.importState(s)',new)
                page.evaluate('async()=>await reuseCanvas.saveSelected("新原始字节素材")')
                saved=page.evaluate('reuseCanvas.readCatalogue()');self.assertEqual(saved['definitions'][old_id],old_catalogue['definitions'][old_id]);self.assertEqual(len(saved['definitions']),2)
                page.evaluate('async d=>await reuseCanvas.execute("group_load",{definition:d})',old_catalogue['definitions'][old_id])
                again=page.evaluate('reuseCanvas.readCatalogue()');self.assertEqual(again,saved)
            for c in json.loads(file.read_text('utf-8'))['components']:self.assertEqual((root/c['svg_file']).read_bytes(),raw[c['source_component_id']])
