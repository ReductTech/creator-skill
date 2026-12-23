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
from media.capture_slides import apply_actions, browser_session, load_actions


@contextmanager
def preview(node, project, evidence):
    ready = evidence / "preview-ready.json"
    env = {**os.environ, "CREATOR_SKILL_PREVIEW_CACHE": str(project.parent / "preview-cache"),
           "SHUKU_API_URL": "", "CREATOR_SKILL_OPEN": "0"}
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


def check_images(frame):
    failed = frame.evaluate('''async () => {
        await Promise.all([...document.images].map(i => i.decode().catch(() => {})));
        return [...document.images].filter(i => !i.complete || !i.naturalWidth).map(i => i.getAttribute('src'));
    }''')
    if failed:
        raise RuntimeError('页面图片加载失败：' + str(failed)[:300])


def check_pages(context, base_url, outline, evidence, *, numbers=None, actions=None, audit=None):
    completed = {}
    checked, errors, interaction_errors = [], [], []
    deadline = time.monotonic() + 200
    modes = [('ppt', item) for item in outline['pages']] if outline.get('ppt', {}).get('entry') else []
    if numbers is not None:
        modes = [modes[i - 1] for i in numbers]
        deadline += 60 * len(numbers)
    elif outline.get('entry'):
        modes.append(('guide', outline['pages'][0]))
    for index, (mode, item) in enumerate(modes, 1):
        if time.monotonic() >= deadline:
            errors.append({'error': '同款预览检查超时，剩余页面未验证。'})
            break
        page = context.new_page()
        running_actions = False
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
            if numbers is not None:
                frame.wait_for_function('''() => document.fonts.status === "loaded" &&
                    !document.querySelector('[data-capture-ready="false"],[aria-busy="true"]')''', timeout=15000)
            check_images(frame)
            steps = (actions or {}).get(item['id']) if mode == 'ppt' else None
            if numbers is not None or steps:
                if numbers is not None:
                    index = numbers[index - 1]
                # Remove player chrome and scaling only in the isolated capture tab.
                page.add_style_tag(content='''
                    .compiled-course-surface, .compiled-course-surface > iframe {
                        position:fixed!important; inset:0!important; transform:none!important;
                        width:1600px!important; height:900px!important; z-index:2147483647!important;
                    }
                    *:has(.compiled-course-surface) {
                        transform:none!important; overflow:visible!important; border-radius:0!important;
                    }''')
            filename = f'{mode}-{index:03}.png'
            target_image = page.locator('.compiled-course-surface[data-ready=true] > iframe') if numbers is not None else scene
            target_image.screenshot(path=str(evidence / filename), timeout=15000)
            record = {'id':item['id'], 'mode':mode, 'screenshot':filename}
            if audit:
                from checks.scene_audit import AUDIT
                record[audit] = frame.evaluate(AUDIT, audit)
            checked.append(record)
            if steps:
                running_actions = True
                for step_index, step in enumerate(steps, 1):
                    try:
                        apply_actions(frame, [step])
                        if error.count():
                            raise RuntimeError(error.inner_text())
                    except Exception as failure:
                        raise RuntimeError(f"第 {step_index} 步 {step['action']} 失败：{failure}") from failure
                frame.wait_for_function('''() => document.fonts.status === 'loaded' &&
                    !document.querySelector('[data-capture-ready="false"],[aria-busy="true"]')''', timeout=15000)
                check_images(frame)
                if error.count() or scene.get_attribute('data-scene-id', timeout=5000) != item['id']:
                    raise RuntimeError('交互后页面异常或已离开目标页面。')
                after = f'{mode}-{index:03}-after.png'
                target_image.screenshot(path=str(evidence / after), timeout=15000)
                record['afterScreenshot'] = after
                completed[item['id']] = len(steps)
        except Exception as error:
            target = interaction_errors if running_actions else errors
            target.append({'page':item['id'], 'mode':mode, 'error':str(error)})
        finally:
            page.close()
    if not checked and not errors:
        errors.append({'error':'课程没有可预览入口'})
    toolchain = context.request.get(base_url+'/__creator/toolchain').json()
    for slide in (actions or {}).keys() - completed.keys():
        if not any(e.get('page') == slide for e in errors + interaction_errors):
            interaction_errors.append({'page':slide, 'error':'未执行指定页面的交互动作。'})
    return {'pages':checked, 'errors':errors, 'toolchain':toolchain,
            'interactions':completed, 'interactionErrors':interaction_errors}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--module', required=True)
    parser.add_argument('--project', required=True, type=Path)
    parser.add_argument('--evidence', required=True, type=Path)
    parser.add_argument('--node', required=True)
    parser.add_argument('--actions', type=Path)
    args = parser.parse_args()
    try:
        _, outline = resolve_module(args.module, args.project)
        actions = load_actions(args.actions) if args.actions else None
        args.evidence.mkdir(parents=True)
        with preview(args.node, args.project, args.evidence) as address, browser_session(address) as (context, _):
            result = check_pages(context, address, outline, args.evidence, actions=actions)
    except (OSError, RuntimeError, ValueError) as error:
        return report_error(error)
    failed = bool(result['errors'] or result['interactionErrors'])
    emit_result(result, status='failed' if failed else 'passed')
    return int(failed)


if __name__ == '__main__':
    raise SystemExit(main())
