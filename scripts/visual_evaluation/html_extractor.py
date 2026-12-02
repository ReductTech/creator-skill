"""Collect rendered SVG and DOM geometry with a real Chromium browser."""

import argparse
import mimetypes
from pathlib import Path
from urllib.parse import quote, unquote, urlsplit

from playwright.sync_api import Error as PlaywrightError, sync_playwright

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.visual_evaluation"
from .common import new_output, write_json
from scripts.media import capture_slides


def html_arguments(parser):
    parser.add_argument("--html", required=True, help="local HTML/SVG file or HTTP(S) page URL")
    parser.add_argument("--selector", help="unique CSS selector for the figure")
    parser.add_argument("--viewport", type=parse_viewport, default=(1600, 900), metavar="WIDTHxHEIGHT")
    parser.add_argument("--device-scale-factor", type=float, default=1)
    parser.add_argument("--wait-for", help="CSS selector that signals the page is ready")
    parser.add_argument("--timeout-ms", type=int, default=30000)


def parse_viewport(value):
    try:
        width, height = map(int, value.lower().split("x"))
        if min(width, height) <= 0:
            raise ValueError
    except ValueError as exc:
        raise argparse.ArgumentTypeError("expected positive WIDTHxHEIGHT") from exc
    return width, height


def local_page(context, source):
    """Give local builds an HTTP origin so relative JS modules and fonts can load."""
    path = Path(source).resolve(strict=True)
    if not path.is_file():
        raise ValueError(f"Expected an HTML or SVG file: {path}")
    root = path.parent
    origin = "http://paperfigure.local"

    def serve(route):
        try:
            relative = unquote(urlsplit(route.request.url).path).lstrip("/")
            file = (root / relative).resolve()
            if not file.is_relative_to(root) or not file.is_file():
                route.fulfill(status=404, body="Asset not found")
                return
            mime = {".js": "text/javascript", ".mjs": "text/javascript"}.get(file.suffix)
            route.fulfill(path=file, content_type=mime or mimetypes.guess_type(file)[0])
        except (OSError, ValueError):
            route.fulfill(status=404, body="Asset not found")

    context.route(f"{origin}/**", serve)
    return f"{origin}/{quote(path.name)}", str(path)


def extract_html(source, output, *, selector=None, viewport=(1600, 900),
                 device_scale_factor=1, wait_for=None, timeout_ms=30000,
                 full_document_screenshot=False, verify_assets=False,
                 preserve_local_resource_paths=False, max_image_pixels=4000000,
                 audit_figure_capture=False):
    output = Path(output)
    source = str(source)
    issues = []
    capture_slides.load_dependencies()
    with sync_playwright() as playwright, capture_slides.launch_browser(playwright) as browser:
        context = browser.new_context(
            viewport=dict(zip(("width", "height"), viewport)),
            device_scale_factor=device_scale_factor, reduced_motion="reduce",
        )
        if urlsplit(source).scheme in {"http", "https"}:
            url, identity = source, source
        elif preserve_local_resource_paths:
            identity = str(Path(source).resolve(strict=True))
            url = Path(identity).as_uri()
        else:
            url, identity = local_page(context, source)
        page = context.new_page()
        page.set_default_timeout(timeout_ms)
        page.on("pageerror", lambda error: issues.append({"status": "partial", "feature": "page_error", "detail": error.message}))
        page.on("requestfailed", lambda request: issues.append(
            {"status": "partial", "feature": "request_failed", "detail": request.failure,
             "resource_type": request.resource_type}
        ))
        page.on("response", lambda response: issues.append(
            {"status": "partial", "feature": "resource_response", "http_status": response.status,
             "resource_type": response.request.resource_type}
        ) if response.status >= 400 else None)
        response = page.goto(url, wait_until="load", timeout=timeout_ms)
        if response is not None and response.status >= 400:
            raise ValueError(f"Figure page returned HTTP {response.status}")
        if wait_for:
            page.locator(wait_for).first.wait_for(state="visible")
        page.wait_for_function("() => document.fonts.status === 'loaded'")
        readiness = None
        if verify_assets:
            from .render_assets import wait_for_assets
            readiness = wait_for_assets(page, timeout_ms, max_image_pixels)
            if readiness["status"] != "ready":
                issues.append({"status": "partial", "feature": "asset_readiness", "detail": readiness["status"]})
        script = Path(__file__).with_name("collect_rendered_elements.js").read_text(encoding="utf-8")
        if selector:
            root = page.locator(selector)
            root.first.wait_for(state="visible")
            if root.count() != 1:
                raise ValueError(f"Expected one figure matching {selector!r}")
        else:
            root = page.locator(":root")
        crop_to_root = bool(selector) or root.evaluate("(node) => node.namespaceURI === 'http://www.w3.org/2000/svg'")
        browser_data = root.evaluate(script, {"selected": crop_to_root})
        capture_audit = None
        if audit_figure_capture:
            capture_audit = root.evaluate(r"""root => {
              const r=root.getBoundingClientRect();
              const bounds=[r.left+scrollX,r.top+scrollY,r.right+scrollX,r.bottom+scrollY];
              const rootStyle=getComputedStyle(root);
              const clips=rootStyle.overflowX==='hidden' && rootStyle.overflowY==='hidden';
              const risks=[];
              for(const node of root.querySelectorAll('*')) {
                if(node.closest('defs,clipPath,mask,marker,pattern,symbol')) continue;
                const s=getComputedStyle(node),b=node.getBoundingClientRect();
                if(s.display==='none'||s.visibility!=='visible'||Number(s.opacity)===0) continue;
                if(s.filter!=='none'||s.boxShadow!=='none') risks.push('filter_or_shadow_capture_extent');
                if(!clips && b.width+b.height>0) {
                  const pad=16+4*(parseFloat(s.strokeWidth)||0);
                  bounds[0]=Math.min(bounds[0],b.left+scrollX-pad);
                  bounds[1]=Math.min(bounds[1],b.top+scrollY-pad);
                  bounds[2]=Math.max(bounds[2],b.right+scrollX+pad);
                  bounds[3]=Math.max(bounds[3],b.bottom+scrollY+pad);
                }
              }
              const documentBounds=[0,0,Math.max(innerWidth,document.documentElement.scrollWidth),
                                            Math.max(innerHeight,document.documentElement.scrollHeight)];
              return {requested_bbox_css_px:bounds,document_bbox_css_px:documentBounds,
                root_clips_overflow:clips,risks:[...new Set(risks)],
                policy:'Include descendant geometry plus conservative stroke padding unless root clips; reject unsupported effects or uncaptured negative content'};
            }""")
        standalone_svg = full_document_screenshot and page.evaluate(
            "document.documentElement.namespaceURI === 'http://www.w3.org/2000/svg'"
        )
        if crop_to_root and (not full_document_screenshot or standalone_svg):
            root.screenshot(path=output / "rendered.png")
        else:
            page.screenshot(path=output / "rendered.png", full_page=True)
        report = {
            "schema_version": 1,
            "source": {"kind": "rendered_dom", "file_or_url": identity, "selector": selector},
            "coordinate_space": {"unit": "css_px", "origin": "document top-left",
                                 "axes": "right, down", **browser_data["coordinate_space"]},
            "figure": browser_data["figure"], "browser": {"engine": "chromium", "version": browser.version},
            "artifacts": {"render": "rendered.png"},
            "issues": issues + browser_data["issues"], "elements": browser_data["elements"],
        }
        if full_document_screenshot:
            report["artifacts"]["render_scope"] = "figure" if standalone_svg else "full_document"
            report["artifacts"]["render_origin_document_css_px"] = browser_data["figure"]["bbox"][:2] if standalone_svg else [0, 0]
        if readiness is not None:
            report["asset_readiness"] = readiness
        if capture_audit is not None:
            report["capture_audit"] = capture_audit
    write_json(output / "html_elements.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    html_arguments(parser)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    try:
        with new_output(args.output) as output:
            extract_html(args.html, output, selector=args.selector, viewport=args.viewport,
                         device_scale_factor=args.device_scale_factor, wait_for=args.wait_for,
                         timeout_ms=args.timeout_ms)
    except (OSError, RuntimeError, ValueError, PlaywrightError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
