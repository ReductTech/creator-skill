"""Capture selected source pages through the same compiler as the local player."""
import argparse
import json
import math
from pathlib import Path
import tempfile

from checks.check_standalone_preview import preview, browser_session, check_pages, load_actions


def sheet(files, destination):
    from PIL import Image, ImageDraw
    columns = min(3, len(files))
    canvas = Image.new("RGB", (columns * 416, math.ceil(len(files) / columns) * 260), "#edf1f6")
    draw = ImageDraw.Draw(canvas)
    for index, file in enumerate(files):
        x, y = index % columns * 416 + 8, index // columns * 260 + 8
        with Image.open(file) as image:
            canvas.paste(image.resize((400, 225), Image.Resampling.LANCZOS), (x, y))
        draw.text((x, y + 228), file.stem, fill="#172745")
    canvas.save(destination)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("node")
    parser.add_argument("project", type=Path)
    parser.add_argument("outline", type=Path)
    parser.add_argument("numbers")
    parser.add_argument("output", type=Path)
    parser.add_argument("--contact-sheet", action="store_true")
    parser.add_argument("--audit", choices=['consistency','accessibility'])
    parser.add_argument("--actions", type=Path)
    parser.add_argument("--keep-pages", action="store_true")
    args = parser.parse_args()
    outline = json.loads(args.outline.read_text(encoding="utf-8-sig"))
    numbers = [int(n) for n in args.numbers.split(",")]
    if not outline.get("ppt", {}).get("entry") or not all(1 <= i <= len(outline["pages"]) for i in numbers):
        raise ValueError("请检查 PPT 入口和页码")
    actions = None
    if args.actions:
        try:
            actions = load_actions(args.actions)
            selected = {outline["pages"][n - 1]["id"] for n in numbers}
            if not actions.keys() <= selected:
                raise ValueError("动作文件中有不属于本次检查的页面 UUID。")
            if not args.keep_pages:
                numbers = [n for n in numbers if outline["pages"][n - 1]["id"] in actions]
        except ValueError as error:
            print(json.dumps({"ok": False, "status": "failed", "error": str(error)}))
            return 1
    args.output.mkdir(parents=True, exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="capture-", dir=args.output))
    try:
        with preview(args.node, args.project, out) as url, browser_session(url) as (context, _):
            result = check_pages(context, url, outline, out, numbers=numbers, actions=actions, audit=args.audit)
        if args.audit=='consistency':
            rows = [p for p in result['pages'] if p['id']!=outline['pages'][0]['id']]
            fields = ('heading','fonts','sizes')
            result['differences'] = [k for k in fields if len({str(row[args.audit][k]) for row in rows})>1]
        files = []
        for item in result["pages"]:
            file = out / item["screenshot"]
            item["screenshot"] = str(file)
            if "afterScreenshot" in item:
                item["afterScreenshot"] = str(out / item["afterScreenshot"])
            files.append(file)
        if args.contact_sheet and files:
            sheet(files, out / "contact-sheet.png")
            result["contactSheet"] = str(out / "contact-sheet.png")
        result["ok"] = not result["errors"] and not result["interactionErrors"]
        result["status"] = "passed" if result["ok"] else "failed"
        result["output"] = str(out)
        (out / "report.json").write_text(json.dumps(result, indent=2), encoding="utf8")
        print(json.dumps(result))
        return int(not result["ok"])
    except Exception as exc:
        print(json.dumps({"ok": False, "error": str(exc), "output": str(out)}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
