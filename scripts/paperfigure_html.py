"""Package the existing Groups canvas as editable, self-contained HTML.

No PDF conversion, grouping, placement, or clipboard algorithms live here.
"""
import argparse
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parent
WEB = ROOT / 'component_extraction' / 'web'
SAVE = ROOT / 'integration' / 'html-save.js'


def inline_page(scene=None):
    page = (WEB / 'reuse-canvas.html').read_bytes().decode('utf-8')
    def css(match):
        return '<style>' + (WEB / match[1]).read_bytes().decode('utf-8') + '</style>'
    def js(match):
        code = (WEB / match[1]).read_bytes().decode('utf-8')
        return '<script>' + re.sub(r'</script', r'<\\/script', code, flags=re.I) + '</script>'
    page = re.sub(r'<link rel="stylesheet" href="([^"/]+)">', css, page)
    page = re.sub(r'<script src="([^"/]+)"></script>', js, page)
    data = json.dumps(scene, ensure_ascii=False, separators=(',', ':')).replace('<', '\\u003c')
    extra = '<script type="application/json" id="paperfigure-initial-scene">' + data + '</script>'
    extra += '<script>' + SAVE.read_text('utf-8') + '</script>'
    page = page.replace('</body>', extra + '</body>')
    page = page.replace('<a href="组件库.html" target="_blank" rel="noopener">在新标签页打开组件库</a>', '')
    return page


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--scene', type=Path, help='Existing paperfigure-scene-v1 JSON; omitted for an empty canvas.')
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        parser.error('Output exists; choose a new HTML path.')
    scene = json.loads(args.scene.read_text('utf-8-sig')) if args.scene else None
    if scene is not None and (not isinstance(scene, dict) or scene.get('protocol') != 'paperfigure-scene-v1'):
        parser.error('Expected paperfigure-scene-v1; Groups validates assets and hierarchy when opening.')
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(inline_page(scene), encoding='utf-8')
    print(json.dumps({'html': str(args.output.resolve()), 'self_contained': True, 'scene_embedded': scene is not None}))


if __name__ == '__main__':
    main()
