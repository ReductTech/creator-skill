"""Local player annotations, CLI round trips and reversible page changes."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.skipif(not shutil.which("node"), reason="Node required")


def cli(folder, *args, fails=False):
    proc = subprocess.run(["node", ROOT / "bin/creator.mjs", *args], cwd=folder,
                          capture_output=True, encoding="utf8", timeout=100)
    assert (proc.returncode != 0) == fails, proc.stdout + proc.stderr
    return json.loads(proc.stdout or proc.stderr)


def test_page_operations_and_undo(tmp_path):
    project = tmp_path / "lesson"
    module = Path(cli(tmp_path, "init", project)["modulePath"])
    original = cli(project, "inspect")["pages"]
    entry = module / "StarterPpt.tsx"
    before = entry.read_bytes()
    cli(project, "page", "add", "示例", "--name", "../Unsafe", fails=True)
    assert entry.read_bytes() == before
    new = cli(project, "page", "add", "对照", "--name", "ComparePage", "--snippet", "讲稿")
    assert cli(project, "inspect", "3") == new["page"]
    copied = cli(project, "page", "duplicate", original[1]["id"], "--name", "OtherScale")
    assert copied["page"]["id"] not in {p["id"] for p in original}
    assert copied["number"] == 3
    assert (Path(copied["source"]) / "ScalePage.tsx").is_file()
    cli(project, "page", "move", "3", "2")
    diff = cli(project, "diff", "2")
    assert diff["before"]["page"] == 3 and diff["after"]["page"] == 2
    assert cli(project, "inspect", "3") == original[1]
    assert cli(project, "check", ".")["status"] == "passed"
    pytest.importorskip("playwright")
    captures = cli(project, "screenshot", "--all")
    assert [c["id"] for c in captures["pages"]] == [p["id"] for p in cli(project, "inspect")["pages"]]
    prev = entry.read_bytes()
    cli(project, "page", "remove", "2")
    assert not Path(copied["source"]).exists()
    assert cli(project, "inspect", "2") == original[1]
    cli(project, "undo")
    assert entry.read_bytes() == prev and Path(copied["source"]).is_dir()
    cli(project, "undo", fails=True)
    cli(project, "page", "remove", "3")
    entry.write_bytes(entry.read_bytes() + b"\n// later edits")
    cli(project, "undo", fails=True)
    assert entry.read_bytes().endswith(b"later edits")


def test_edit_diff_undo_and_conflict(tmp_path):
    project = tmp_path / "lesson"
    module = Path(cli(tmp_path, "init", project)["modulePath"])
    source = module / "pages/ScalePage/ScalePage.tsx"
    before = source.read_bytes()
    cli(project, "edit", "2")
    source.write_bytes(before + b"\n// corrected")
    diff = cli(project, "diff", "2")
    assert diff["pending"] and "corrected" in diff["files"][0]["after"]
    cli(project, "undo", fails=True)
    cli(project, "create", "2", "--record", "checked")
    cli(project, "undo")
    assert source.read_bytes() == before
    cli(project, "edit", "2")
    source.write_bytes(before + b"\n// corrected")
    cli(project, "create", "2", "--record", "checked")
    source.write_bytes(before + b"\n// additional change")
    cli(project, "undo", fails=True)
    assert source.read_bytes().endswith(b"additional change")


def test_scaffold_partial_deck_and_reject_dynamic_entry(tmp_path):
    project = tmp_path / "lesson"
    module = Path(cli(tmp_path, "init", project, "--blank")["modulePath"])
    source = tmp_path / "draft.json"
    source.write_text(json.dumps({"pages": [{"title": str(i)} for i in range(4)]}))
    pages = cli(project, "outline", "save", source)["pages"]
    cli(project, "outline", "approve")
    cli(project, "samples", "set", "1,4")
    for n in ("1", "4"):
        cli(project, "create", n, "--record", "designed")
    cli(project, "samples", "approve")
    assert cli(project, "create", "4")["scaffold"].endswith(pages[3]["id"])
    cli(project, "page", "scaffold", "4", "--name", "GraphPage")
    assert "scaffold" not in cli(project, "create", "4")
    cli(project, "page", "scaffold", "1", "--name", "OpeningPage")
    assert cli(project, "status")["approved"]
    assert cli(project, "inspect")["pages"] == pages
    cli(project, "page", "scaffold", "4", fails=True)
    assert {p.name for p in (module / "pages").iterdir()} == {"OpeningPage", "GraphPage"}
    entry = module / "Presentation.tsx"
    data = entry.read_text(encoding="utf8")
    assert data.index(pages[0]["id"]) < data.index(pages[3]["id"])
    other = module / "helper.ts"
    other.write_text("import {GraphPage} from './pages/GraphPage/GraphPage';", encoding="utf8")
    cli(project, "page", "remove", "4", fails=True)
    assert entry.read_text(encoding="utf8") == data
    entry.write_text("export const deck = {scenes: buildScenes()};", encoding="utf8")
    cli(project, "page", "remove", "1", fails=True)
    assert cli(project, "inspect")["pages"] == pages
    assert (module / "pages/OpeningPage/OpeningPage.tsx").exists()


def test_feedback_and_interaction_round_trip(tmp_path):
    pytest.importorskip("playwright")
    from checks.check_standalone_preview import preview, browser_session
    from PIL import Image

    project = tmp_path / "lesson"
    module = Path(cli(tmp_path, "init", project)["modulePath"])
    uid = cli(project, "inspect", "2")["id"]
    evidence = tmp_path / "evidence"
    evidence.mkdir()
    with preview(shutil.which("node"), project, evidence) as url, browser_session(url) as (context, _):
        endpoint = url + "/__creator/feedback?course=" + module.name
        assert context.request.post(endpoint, data={}).status == 403
        page = context.new_page()
        page.goto(url + "/?course=" + module.name + "&page=" + uid)
        page.locator(".compiled-course-surface[data-ready=true]").wait_for(timeout=45000)
        page.frames[1].locator("input").press("End")
        page.get_by_role("button", name="批注", exact=True).click()
        bounds = page.locator(".fb-draw").bounding_box()
        assert bounds["width"] > 500
        def drag(x, y, x2, y2):
            page.mouse.move(bounds["x"] + x*bounds["width"], bounds["y"] + y*bounds["height"])
            page.mouse.down()
            page.mouse.move(bounds["x"] + x2*bounds["width"], bounds["y"] + y2*bounds["height"], steps=5)
            page.mouse.up()
        drag(.96, .60, .68, .40)
        page.get_by_role("textbox", name="修改意见").fill("增加动画")
        page.get_by_role("button", name="箭头").click()
        drag(.5, .3, .68, .42)
        page.get_by_role("button", name="保存", exact=True).click()
        page.locator(".fb-pin").wait_for(timeout=15000)
        assert cli(project, "feedback", "list")["feedback"][0]["comment"] == "增加动画"
        task = cli(project, "agent")
        assert task["openFeedback"] == [{"id": 1, "page": uid, "show": "creator feedback show 1",
                                         "edit": "creator edit " + uid,
                                         "resolveAfterReview": "creator feedback resolve 1"}]
        note = cli(project, "feedback", "show", "1")
        assert Path(note["marked"]).is_file()
        assert note["page"] == uid and note["status"] == "open" and not note["sourceChanged"]
        assert [m["type"] for m in note["marks"]] == ["rect", "arrow"]
        assert abs(note["marks"][0]["x"] - 1088) < 3
        with Image.open(note["before"]) as image:
            assert image.size == (1600, 900)
            # The square is enlarged only after the slider has moved to 3.
            assert image.convert("RGB").getpixel((480, 300)) == (23, 107, 135)
        cli(project, "page", "move", "2", "1")
        assert cli(project, "feedback", "show", "1")["pageNumber"] == 1
        page.locator(".compiled-course-surface[data-ready=true]").wait_for()
        assert cli(project, "status")["openFeedback"] == [{"id": 1, "page": uid}]
        cli(project, "feedback", "resolve", "1", "--actions", "missing.json", fails=True)
        assert cli(project, "feedback", "show", "1")["status"] == "open"
        replay = tmp_path / "replay.json"
        replay.write_text(json.dumps({uid: [{"action": "press", "selector": "input", "value": "End"}]}))
        resolved = cli(project, "feedback", "resolve", "1", "--actions", replay)
        assert resolved["afterActions"] and not cli(project, "status")["openFeedback"]
        assert not cli(project, "agent")["openFeedback"]
        assert resolved["status"] == "resolved" and Path(resolved["after"]).exists()
        assert cli(project, "diff", "1")["after"] == resolved["after"]
        page.locator(".fb-tools summary").click()
        page.get_by_text("已处理", exact=True).click(timeout=9000)
        assert page.locator(".fb-pair img").count() == 2
        assert all(img.evaluate("async el=>{await el.decode();return el.naturalWidth}") == 1600
                   for img in page.locator(".fb-pair img").all())
    plan = tmp_path / "actions.json"
    for valid in (True, False):
        plan.write_text(json.dumps({uid: [
            {"action": "press", "selector": "input", "value": "End"},
            {"action": "expectText", "selector": "body", "value": "面积 9.00 倍" if valid else "错误答案"},
        ]}))
        report = cli(project, "test", "interaction", "--actions", plan, fails=not valid)
        assert report["ok"] == valid
        if valid:
            assert report["interactions"] == {uid: 2}
            assert Path(report["pages"][0]["afterScreenshot"]).exists()
    assert not (tmp_path / "lesson.zip").exists()
