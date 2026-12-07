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
        result = check_pages(context, address, outline, evidence)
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
        session = context.new_cdp_session(child)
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
