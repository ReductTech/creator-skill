"""Run the shipped Live player on the exact staged source, without publishing."""
import json
import os
import subprocess
import time
from pathlib import Path

from module.local_validation import snapshot_files


def check_live(files, manifest, root):
    from playwright.sync_api import sync_playwright, Error
    from media import capture_slides
    capture_slides.load_dependencies()
    staged = snapshot_files(files, root)
    board = json.loads(staged[manifest].read_text(encoding='utf-8-sig'))
    ready = root / 'server.json'
    launcher = Path(__file__).resolve().parents[2] / 'player-preview/scripts/start.mjs'
    command = ['node', str(launcher), '--project', str(root), '--module', board['id'],
               '--port', '0', '--standalone', '--ready-file', str(ready)]
    with subprocess.Popen(command, env={**os.environ, 'CREATOR_SKILL_OPEN':'0'},
                          stdout=subprocess.DEVNULL, stderr=subprocess.PIPE) as server:
        try:
            deadline = time.monotonic() + 30
            while not ready.exists() or not ready.stat().st_size:
                if server.poll() is not None:
                    raise RuntimeError(server.stderr.read().decode('utf8', 'replace')[-1000:])
                if time.monotonic() > deadline:
                    raise RuntimeError('演播预览启动超时')
                time.sleep(.1)
            port = json.loads(ready.read_text())['port']
            with sync_playwright() as driver:
                browser = capture_slides.launch_browser(driver)
                page = browser.new_page()
                page.goto(f"http://127.0.0.1:{port}/?course={board['id']}")
                page.wait_for_selector('.compiled-course-surface[data-ready=true], [role=alert]', timeout=35000)
                if page.locator('[role=alert]').count():
                    raise RuntimeError(page.locator('[role=alert]').first.inner_text()[:600])
                page.locator('.live-controls, [role=alert]').first.wait_for(timeout=5000)
                if page.locator('[role=alert]').count():
                    raise RuntimeError(page.locator('[role=alert]').first.inner_text()[:600])
                frame = page.frame_locator('.compiled-course-surface iframe')
                cursor = 0
                for scene in board['scenes']:
                    page.eval_on_selector('.compiled-course-surface iframe',
                        '''(node,timeMs)=>node.contentWindow.postMessage({channel:'shuku-live-v2',
                           type:'set-time',timeMs},'*')''', cursor)
                    frame.locator('[data-scene='+json.dumps(scene['id'])+']').wait_for(timeout=6000)
                    cursor += scene['durationMs']
                browser.close()
        except Error as exc:
            raise RuntimeError('演播场景渲染失败：' + str(exc)[:500]) from exc
        finally:
            if server.poll() is None:
                server.terminate()
    return staged
