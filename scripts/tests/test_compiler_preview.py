"""Exercise the real browser compiler, iframe, assets and failure path together."""
import hashlib
import json
from pathlib import Path
import shutil
from urllib.parse import urlencode

import pytest

from checks.check_standalone_preview import preview, check_pages
from media.capture_slides import browser_session

SKILL = Path(__file__).resolve().parents[2]


def fingerprints(root):
    return {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in root.rglob('*') if p.is_file()}


@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_website_compiler_interaction_assets_reload_and_import_meta_failure(tmp_path):
    pytest.importorskip('playwright')
    from PIL import Image

    project = tmp_path / 'project'
    shutil.copytree(SKILL / 'starter', project)
    module = next((project / 'modules').iterdir())
    outline = json.loads((module / 'outlines.json').read_text(encoding='utf-8'))
    assets = module / 'assets'
    assets.mkdir()
    Image.new('RGB', (12, 12), 'teal').save(assets / 'sample.webp')
    page_source = module / 'pages/ScalePage/ScalePage.tsx'
    page_source.write_text('''import {useState} from 'react';
import {moduleAssetUrl} from '@shuku/course-runtime/react';
export function ScalePage(){const [n,setN]=useState(0);return <main style={{padding:100}}>
<h1>Interactive fixture</h1><button style={{padding:30,fontSize:32}} onClick={()=>setN(n+1)}>Count {n}</button>
<img alt="fixture asset" src={moduleAssetUrl('sample.webp')}/></main>}
''', encoding='utf-8')
    before = fingerprints(project)
    evidence = tmp_path / 'evidence'
    evidence.mkdir()
    with preview(shutil.which('node'), project, evidence) as address, browser_session(address) as (context, _):
        slide = outline['pages'][1]['id']
        result = check_pages(context, address, outline, evidence, actions={slide: [
            {'action':'click','selector':'button'},
            {'action':'expectText','selector':'button','value':'Count 1'},
        ]})
        assert result['interactions'] == {slide:2}, result
        assert not result['errors'], result
        assert result['toolchain']['engine'] == 'esbuild-wasm'
        assert result['toolchain']['format'] == 'iife'
        assert result['toolchain']['profile'] == 'shuku-react-v1'
        assert len(result['pages']) == len(outline['pages'])
        assert fingerprints(project) == before
        assert context.request.get(address + '/package.json').status == 404
        assert context.request.get(address + '/__creator/snapshot?course=unknown').status == 404

        page = context.new_page()
        requests = []
        page.on('request', lambda request: requests.append(request.url))
        page.goto(address + '/?' + urlencode({'course': outline['id'], 'page': outline['pages'][1]['id']}))
        page.locator('.compiled-course-surface[data-ready=true]').wait_for(timeout=45000)
        frame = page.frame_locator('iframe')
        page.bring_to_front()
        page.screenshot(path=str(evidence / 'interactive-before.png'))
        assert page.frames[1].evaluate('[innerWidth,innerHeight]') == [1600,900]
        # Current Chrome/Edge drop top-level CDP mouse events on large scaled
        # opaque frames (also reproduced without this app). Route native input
        # to the frame's CDP target; do not invoke React or synthetic DOM clicks.
        child = page.frames[1]
        child.evaluate("document.addEventListener('click',e=>window.__trustedClick=e.isTrusted,true)")
        rect = child.get_by_role('button', name='Count 0', exact=True).evaluate('b=>b.getBoundingClientRect().toJSON()')
        from playwright.sync_api import Error as BrowserError
        try:
            session = context.new_cdp_session(child)
        except BrowserError as error:
            if 'does not have a separate CDP session' not in str(error):
                raise
            child.get_by_role('button', name='Count 0', exact=True).click(timeout=5000)
        else:
            for kind in ['mouseMoved','mousePressed','mouseReleased']:
                session.send('Input.dispatchMouseEvent', {'type':kind,
                    'x':rect['x']+rect['width']/2, 'y':rect['y']+rect['height']/2,
                    'button':'none' if kind=='mouseMoved' else 'left',
                    'clickCount':0 if kind=='mouseMoved' else 1})
            session.detach()
        frame.get_by_role('button', name='Count 1', exact=True).wait_for(timeout=5000)
        assert child.evaluate('window.__trustedClick') is True
        assert page.get_by_role('button', name='发布到术库', exact=True).count() == 1
        page_source.write_text(page_source.read_text(encoding='utf-8').replace('Interactive fixture', 'Updated fixture'), encoding='utf-8')
        frame.get_by_role('heading', name='Updated fixture').wait_for(timeout=45000)
        page.locator('.compiled-course-surface[data-ready=true]').wait_for(timeout=45000)

        # Same pattern as submitted courses: Vite accepts this, website IIFE does not.
        page_source.write_text("const broken = new URL('../../assets/sample.webp', import.meta.url).href;\n" +
                               'export function ScalePage(){return <img src={broken}/>}', encoding='utf-8')
        error = page.locator('.compiled-course-status[role=alert]')
        error.wait_for(timeout=45000)
        assert 'Invalid URL' in error.inner_text()
        assert page.get_by_role('button', name='发布到术库', exact=True).count() == 0
        assert not any('/@vite/' in url or '/@react-refresh' in url for url in requests)

        # The submission checker must fail too, rather than silently screenshot a fallback.
        rejected = tmp_path / 'rejected'
        rejected.mkdir()
        failure = check_pages(context, address, outline, rejected)
        assert failure['errors'] and not failure['pages'], failure

@pytest.mark.skipif(not shutil.which('node'), reason='Node required')
def test_tracking_example_in_real_compiler_with_local_host_double(tmp_path):
    pytest.importorskip('playwright')
    project = tmp_path / 'project'
    shutil.copytree(SKILL / 'starter', project)
    module = next((project / 'modules').iterdir())
    outline = json.loads((module / 'outlines.json').read_text(encoding='utf-8'))
    folder = module / 'pages/ScalePage'
    shutil.copyfile(SKILL / 'assets/examples/tracking/TrackingExample.tsx', folder / 'TrackingExample.tsx')
    (folder / 'ScalePage.tsx').write_text(
        "export {TrackingExample as ScalePage} from './TrackingExample';", encoding='utf-8')
    evidence = tmp_path / 'evidence'
    evidence.mkdir()
    with preview(shutil.which('node'), project, evidence) as address, browser_session(address) as (context, _):
        page = context.new_page()
        page.goto(address + '/?' + urlencode({'course': outline['id'], 'page': outline['pages'][1]['id']}))
        page.locator('.compiled-course-surface[data-ready=true]').wait_for(timeout=45000)
        page.evaluate('''() => {
          window.calls = [];
          window.addEventListener('message', e => {
            const m=e.data;
            if (m?.channel!=='shuku-course-v1' || !m.action?.startsWith('presentation.')) return;
            e.stopImmediatePropagation();
            window.calls.push(m);
            const fail=[1,3].includes(window.calls.length);
            e.source.postMessage({channel:m.channel,id:m.id,status:fail?503:200,
              body:fail?{error:'测试失败'}:m.action==='presentation.save'?{ok:true}:
                {submission_id:'local-test',submitted_at:'2026-12-20'}},'*');
          },true);
        }''')
        frame = page.frame_locator('iframe')
        button = frame.get_by_role('button', name='提交选择')
        assert button.is_disabled()
        frame.get_by_role('radio', name='动画').evaluate('el=>el.click()')
        button.evaluate('el=>el.click()')
        frame.get_by_text('暂存失败', exact=False).wait_for(timeout=5000)
        button.evaluate('el=>{el.click();el.click()}')
        frame.get_by_role('button', name='重试原提交').evaluate('el=>el.click()',timeout=5000)
        frame.get_by_text('提交成功，回执 local-test', exact=False).wait_for(timeout=5000)
        assert button.is_disabled()
        calls = page.evaluate('window.calls')
        assert [m['action'] for m in calls] == ['presentation.save']*2 + ['presentation.submit']*2
        assert calls[1]['value']=={'choice':'animation'}
        assert calls[0]['interactionId']==calls[1]['interactionId']


def test_lesson_rating_is_scoped_to_page_in_bundled_preview(tmp_path):
    pytest.importorskip('playwright')
    project = tmp_path / 'project'
    shutil.copytree(SKILL / 'starter', project)
    module = next((project / 'modules').iterdir())
    outline = json.loads((module / 'outlines.json').read_text(encoding='utf-8'))
    (module/'pages/ScalePage/ScalePage.tsx').write_text('''import {useState} from 'react';
import {LessonFooter} from '@shuku/course-style/react';
import outline from '../../outlines.json';
export function ScalePage(){
  const [index, setIndex] = useState(0);
  return <><button id="next" onClick={()=>setIndex(1)}>Next</button>
    <LessonFooter title="Rating" developerIds={[]} pageKey={outline.pages[index].id} /></>;
}''',encoding='utf-8')
    evidence = tmp_path / 'evidence'
    evidence.mkdir()
    with preview(shutil.which('node'), project, evidence) as url, browser_session(url) as (context, _):
        page = context.new_page()
        page.set_default_timeout(10000)
        page.goto(url + '/?' + urlencode({'course':outline['id'], 'page':outline['pages'][1]['id']}))
        page.locator('.compiled-course-surface[data-ready=true]').wait_for(timeout=45000)
        page.evaluate('''() => {
          window.ratings = [];
          window.addEventListener('message', ({data}) => {
            if(data?.payload?.event === 'page_rating') window.ratings.push(data.payload.detail);
          });
        }''')
        frame = page.frame_locator('iframe')
        for index in range(2):
            if index:
                frame.locator('#next').press('Enter')
            frame.get_by_role('radio', name='5 星评分').press('Enter')
            frame.get_by_text('感谢你的评分。').wait_for()
        page.wait_for_function('window.ratings.length === 2')
        ratings = page.evaluate('window.ratings')
        assert [r['page_key'] for r in ratings] == [p['id'] for p in outline['pages']]
        assert len({r['state_key'] for r in ratings}) == 2


@pytest.mark.parametrize('start_bad', [False, True])
def test_page_failure_does_not_poison_next_scene(tmp_path, start_bad):
    pytest.importorskip('playwright')
    project = tmp_path / 'project'
    shutil.copytree(SKILL / 'starter', project)
    module = next((project / 'modules').iterdir())
    outline_path = module / 'outlines.json'
    outline = json.loads(outline_path.read_text(encoding='utf-8'))
    outline['pages'].append(dict(outline['pages'][0], id='7a58be17-c62a-41b1-9c96-3f15e1fbdf03', title='Missing'))
    outline_path.write_text(json.dumps(outline), encoding='utf-8')
    (module / 'pages/CoverPage/CoverPage.tsx').write_text(
        "export function CoverPage(){throw Error('Broken scene')}", encoding='utf-8')
    (module / 'pages/ScalePage/ScalePage.tsx').write_text("""
import {useState} from 'react';
export function ScalePage(){
 const [n,set]=useState(0);
 return <button onClick={()=>set(n+1)}>Recovered {n}</button>
}""", encoding='utf-8')
    evidence = tmp_path / 'evidence'
    evidence.mkdir()
    with preview(shutil.which('node'), project, evidence) as address, browser_session(address) as (context, _):
        page = context.new_page()
        page.goto(address + '/?' + urlencode({'course': outline['id'], 'view': 'ppt',
                  'page': outline['pages'][0 if start_bad else 1]['id']}))
        ready = page.locator('.compiled-course-surface[data-ready=true]')
        alert = page.locator('.compiled-course-status[role=alert]')
        def select(number):
            page.get_by_role('button', name=f'打开第{number}页：').click(timeout=5000)
        if not start_bad:
            ready.wait_for(timeout=45000)
            select(1)
        alert.wait_for(timeout=45000)
        assert 'Broken scene' in alert.inner_text()
        child = page.frames[1]
        child.evaluate('window.__samePreview = true')
        select(2)
        ready.wait_for(timeout=6000)
        select(3)
        alert.wait_for(timeout=6000)
        select(1)
        page.get_by_text('Broken scene', exact=False).first.wait_for(timeout=6000)
        select(2)
        ready.wait_for(timeout=6000)
        assert child.evaluate('window.__samePreview') is True
        child.get_by_role('button', name='Recovered 0').press('Enter', timeout=5000)
        child.get_by_text('Recovered 1').wait_for(timeout=5000)
        # An event-handler error after paint must not disable subsequent slides.
        child.evaluate("setTimeout(()=>{throw Error('late handler failure')},0)")
        alert.wait_for(timeout=6000)
        select(3)
        child.locator('[data-course-error]').wait_for(timeout=6000)
        select(2)
        ready.wait_for(timeout=6000)
        assert child.evaluate('window.__samePreview') is True
