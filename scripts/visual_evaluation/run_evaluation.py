"""Extract and compare PDF and browser figure elements in one run."""

import argparse
import json
from pathlib import Path

from playwright.sync_api import Error as PlaywrightError

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.visual_evaluation"
from .common import new_output, pdf_arguments, write_json
from .coordinate_normalizer import normalize_pair
from .element_inspector import write_inspector
from .element_matcher import match_elements
from .geometry_metrics import evaluate_geometry
from .html_extractor import extract_html, html_arguments
from .pdf_extractor import extract_pdf


def run_evaluation(pdf, page, bbox, html, output, *, anchors=None, **browser_options):
    with new_output(output) as staging:
        source = extract_pdf(pdf, page, bbox, staging, require_figure_bbox=True)
        target = extract_html(html, staging, **browser_options)
        normalize_pair(source, target, anchors=anchors)
        matches = match_elements(source, target)
        geometry = evaluate_geometry(source, target, matches)
        for name, report in (
            ("pdf_elements", source), ("html_elements", target), ("matches", matches),
            ("geometry_report", geometry),
        ):
            write_json(staging / f"{name}.json", report)
        write_inspector(staging / "element_inspector.html", source, target, matches)
    return geometry


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    pdf_arguments(parser)
    html_arguments(parser)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--anchors", type=Path, help="JSON array of element ID pairs to validate after conversion")
    args = parser.parse_args()
    try:
        anchors = json.loads(args.anchors.read_text(encoding="utf-8")) if args.anchors else None
        geometry = run_evaluation(
            args.pdf, args.page, args.bbox, args.html, args.output, anchors=anchors, selector=args.selector,
            viewport=args.viewport, device_scale_factor=args.device_scale_factor,
            wait_for=args.wait_for, timeout_ms=args.timeout_ms,
        )
    except (OSError, ValueError, RuntimeError, PlaywrightError) as exc:
        parser.exit(2, f"{exc}\n")
    print(json.dumps({
        "output": str(args.output.resolve()), "matching": geometry["summary"]["matching"],
        "geometry_score": geometry["summary"]["score"], "connections": geometry["connections"]["summary"],
    }, ensure_ascii=True))


if __name__ == "__main__":
    main()
