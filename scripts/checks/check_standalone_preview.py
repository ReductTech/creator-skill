"""Render a staged course with the bundled player in an isolated browser."""
import argparse
from contextlib import contextmanager
import json
import os
from pathlib import Path
import subprocess
import sys
import time
from urllib.parse import urlencode

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(SCRIPTS), str(SCRIPTS / "common")]
from _common import emit_result, report_error, resolve_module
from media.capture_slides import browser_session


@contextmanager
def preview(node, project, evidence):
    ready = evidence / "preview-ready.json"
    env = {**os.environ, "CREATOR_SKILL_PREVIEW_CACHE": str(project.parent / "preview-cache"),
           "SHUKU_API_URL": ""}
    runner = SCRIPTS.parent / "player-preview/scripts/start.mjs"
    with (evidence / "preview-server.log").open("w", encoding="utf-8") as log:
        with subprocess.Popen(
            [node, str(runner), "--project", str(project), "--standalone", "--port", "0", "--ready-file", str(ready)],
            stdout=log, stderr=subprocess.STDOUT, env=env,
        ) as server:
            try:
                deadline = time.monotonic() + 30
                while time.monotonic() < deadline:
                    if server.poll() is not None:
                        raise RuntimeError("独立预览启动失败，见 preview-server.log。")
                    if ready.is_file():
                        try:
                            port = json.loads(ready.read_text(encoding="utf-8"))["port"]
                        except json.JSONDecodeError:
                            time.sleep(0.1)
                            continue
                        yield f"http://127.0.0.1:{port}"
                        return
                    time.sleep(0.1)
                raise RuntimeError("独立预览启动超时，见 preview-server.log。")
            finally:
                if server.poll() is None:
                    server.terminate()
                    try:
                        server.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        server.kill()


def check_pages(context, base_url, outline, evidence):
    checked, errors = [], []
    deadline = time.monotonic() + 200
    modes = [('ppt', item) for item in outline['pages']] if outline.get('ppt', {}).get('entry') else []
    if outline.get('entry'):
        modes.append(('guide', outline['pages'][0]))
    for index, (mode, item) in enumerate(modes, 1):
        if time.monotonic() >= deadline:
            errors.append({'error': '同款预览检查超时，剩余页面未验证。'})
            break
        page = context.new_page()
        try:
            query = urlencode({'course':outline['id'], 'view':mode, 'page':item['id']})
            page.goto(f'{base_url}/?{query}', wait_until='domcontentloaded', timeout=15000)
            page.wait_for_function("document.querySelector('.compiled-course-surface[data-ready=true],.compiled-course-status[role=alert],#root > .preview-status[role=alert]')", timeout=45000)
            error = page.locator('.compiled-course-status[role=alert],#root > .preview-status[role=alert]')
            if error.count():
                raise RuntimeError(error.inner_text())
            frame = next(frame for frame in page.frames if frame != page.main_frame)
            if mode == 'ppt':
                scene = frame.locator('[data-scene-id]')
                if scene.get_attribute('data-scene-id') != item['id']:
                    raise RuntimeError('实际页面与大纲身份不一致')
            else:
                scene = frame.locator('body')
            failed_images = frame.evaluate("async()=>{await Promise.all([...document.images].map(i=>i.decode().catch(()=>{})));return [...document.images].filter(i=>!i.complete||!i.naturalWidth).map(i=>i.getAttribute('src'))}")
            if failed_images:
                raise RuntimeError('页面图片加载失败：'+str(failed_images)[:300])
            filename = f'{mode}-{index:03}.png'
            scene.screenshot(path=str(evidence / filename), timeout=15000)
            checked.append({'id':item['id'], 'mode':mode, 'screenshot':filename})
        except Exception as error:
            errors.append({'page':item['id'], 'mode':mode, 'error':str(error)})
        finally:
            page.close()
    if not checked and not errors:
        errors.append({'error':'课程没有可预览入口'})
    toolchain = context.request.get(base_url+'/__creator/toolchain').json()
    return {'pages':checked, 'errors':errors, 'toolchain':toolchain}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--module', required=True)
    parser.add_argument('--project', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--node', required=True)
    args = parser.parse_args()
    try:
        _, outline = resolve_module(args.module, args.project)
        args.evidence.mkdir(parents=True)
        with preview(args.node, args.project, args.evidence) as address, browser_session(address) as (context, _):
            result = check_pages(context, address, outline, args.evidence)
    except (OSError, RuntimeError, ValueError) as error:
        return report_error(error)
    emit_result(result, status='failed' if result['errors'] else 'passed')
    return 1 if result['errors'] else 0


if __name__ == '__main__':
    raise SystemExit(main())
