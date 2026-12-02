import json
import tempfile
import unittest
from pathlib import Path

import pymupdf
from playwright.sync_api import sync_playwright

from scripts.media import capture_slides
from scripts.visual_evaluation.coordinate_normalizer import affine, normalize_pair
from scripts.visual_evaluation.pdf_extractor import extract_pdf
from scripts.visual_evaluation.run_evaluation import run_evaluation


class CoordinateNormalizationTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.pdf = self.root / "known.pdf"
        with pymupdf.open() as document:
            page = document.new_page(width=200, height=100)
            page.draw_rect(pymupdf.Rect(40, 22, 90, 47), color=None, fill=(1, 0, 0))
            document.save(self.pdf)

    def render(self, key, *, viewport=(640, 480), dpr=1, width="50vw", height="25vw",
               preserve="xMidYMid meet", x=20, element_width=50, anchors=None):
        page = self.root / f"{key}.html"
        page.write_text(
            '<!doctype html><style>body{margin:15px 30px}'
            f'svg{{display:block;width:{width};height:{height}}}</style>'
            f'<svg id="figure" viewBox="-20 10 200 100" preserveAspectRatio="{preserve}">'
            f'<rect id="box" x="{x}" y="32" width="{element_width}" height="25" fill="red"/>'
            '</svg>', encoding="utf-8",
        )
        out = self.root / key
        report = run_evaluation(self.pdf, 1, None, page, out, selector="#figure",
                                viewport=viewport, device_scale_factor=dpr, anchors=anchors)
        target = json.loads((out / "html_elements.json").read_text(encoding="utf-8"))
        row, = report["elements"]
        self.assertEqual(row["status"], "matched")
        return report, target, row, out

    def test_same_figure_score_at_multiple_sizes_and_dpr_plus_inspector(self):
        a, target_a, row_a, folder = self.render("small")
        b, target_b, row_b, _ = self.render("large", viewport=(1200, 800), dpr=2)
        self.assertNotEqual(row_a["target_elements"][0]["bbox"], row_b["target_elements"][0]["bbox"])
        self.assertAlmostEqual(a["summary"]["score"], b["summary"]["score"], places=5)
        for row in (row_a, row_b):
            for measured, expected in zip(row["metrics"]["figure_geometry_pt"]["target_bbox"], (40, 22, 90, 47)):
                self.assertAlmostEqual(measured, expected, places=4)
        self.assertAlmostEqual(target_a["figure"]["normalization"]["uniform_scale"], 0.625)
        self.assertAlmostEqual(target_b["figure"]["normalization"]["uniform_scale"], 1/3)
        matrix = row_b["target_elements"][0]["figure_coordinates"]["svg_local_to_figure_matrix"]
        for actual, expected in zip(affine([20, 32], matrix), (40, 22)):
            self.assertAlmostEqual(actual, expected, places=5)

        capture_slides.load_dependencies()
        with sync_playwright() as playwright, capture_slides.launch_browser(playwright) as browser:
            page = browser.new_page()
            page.goto((folder / "element_inspector.html").as_uri())
            page.locator("#search").fill("pdf-000001")
            self.assertEqual(page.locator("#match option").count(), 1)
            self.assertIn("Figure 包围盒（pt）", page.locator("#target").inner_text())
            shown_box = json.loads(page.locator("#target dd").nth(1).text_content())
            for measured, expected in zip(shown_box, (40, 22, 90, 47)):
                self.assertAlmostEqual(measured, expected, places=4)
            self.assertIn("浏览器文档坐标 → Figure", page.locator("#frame").text_content())

    def test_letterbox_is_recorded_without_reshaping_the_figure(self):
        report, target, row, _ = self.render("wide", width="80vw", height="25vw")
        frame = target["figure"]["normalization"]
        self.assertEqual(frame["basis"], "projected_svg_viewbox")
        self.assertAlmostEqual(frame["svg"]["letterbox_css_px"]["left"], 96)
        self.assertAlmostEqual(frame["svg"]["letterbox_css_px"]["right"], 96)
        self.assertAlmostEqual(frame["aspect_ratio_delta"], 0)
        self.assertAlmostEqual(frame["container_aspect_ratio_delta"], 1.2)
        self.assertAlmostEqual(row["metrics"]["figure_geometry_pt"]["center_distance"], 0, places=5)
        self.assertAlmostEqual(report["canvas"]["target"]["normalization"]["svg"]["letterbox_pt"]["left"], 60)

    def test_real_offset_size_error_and_nonuniform_scale_remain_visible(self):
        control, _, _, _ = self.render("control")
        moved, target, row, _ = self.render(
            "moved", x=27, anchors=[{"source_element_id":"pdf-000001","target_element_id":"html-000002"}],
        )
        anchor_report = target["figure"]["normalization"]["anchor_validation"]
        self.assertFalse(anchor_report["used_for_fit"])
        self.assertAlmostEqual(anchor_report["pairs"][0]["center_distance_pt"], 7, places=5)
        self.assertAlmostEqual(row["metrics"]["figure_geometry_pt"]["center_offset"][0], 7, places=5)

        resized, _, row, _ = self.render("resized", element_width=58)
        self.assertAlmostEqual(row["metrics"]["figure_geometry_pt"]["size_delta"][0], 8, places=5)
        stretched, target, row, _ = self.render("stretched", width="60vw", preserve="none")
        frame = target["figure"]["normalization"]
        self.assertAlmostEqual(frame["svg"]["viewbox_axis_scale_ratio"], 1.2)
        self.assertAlmostEqual(frame["aspect_ratio_delta"], 0.4)
        self.assertAlmostEqual(frame["raw_to_figure_matrix"][0], frame["raw_to_figure_matrix"][3])
        self.assertGreater(row["metrics"]["figure_geometry_pt"]["size_error"], 4)
        for result in (moved, resized, stretched):
            self.assertLess(result["summary"]["score"], control["summary"]["score"] - 0.03)

    def test_html_container_keeps_svg_position_inside_its_bounds(self):
        source = {"figure": {"bbox": [10, 20, 210, 120]}, "coordinate_space": {}, "elements": []}
        target = {
            "figure": {"bbox": [40, 60, 440, 260], "svg": {
                "is_selected_root": False, "screen_ctm": [2, 0, 0, 2, 60, 60],
                "viewbox": [0, 0, 180, 100], "viewport_bbox": [60, 60, 420, 260],
            }},
            "coordinate_space": {},
            "elements": [{"element_id": "html-000001", "element_type": "rect",
                          "bbox": [60, 60, 100, 100], "score_eligible": True}],
        }
        normalize_pair(source, target)
        frame = target["figure"]["normalization"]
        self.assertEqual(frame["basis"], "figure_bounds")
        self.assertEqual(frame["svg"]["container_insets_pt"], {"left":10,"top":0,"right":10,"bottom":0})
        self.assertEqual(target["elements"][0]["figure_coordinates"]["bbox"], [10, 0, 30, 20])

    def test_multipage_pdf_requires_a_smaller_explicit_figure_region(self):
        pdf = self.root / "paper.pdf"
        with pymupdf.open() as document:
            for _ in range(2):
                document.new_page(width=200, height=100)
            document.save(pdf)
        for bounds in (None, (0, 0, 200, 100)):
            with self.assertRaisesRegex(ValueError, "[Ff]igure"):
                extract_pdf(pdf, 1, bounds, self.root, require_figure_bbox=True)
        result = extract_pdf(pdf, 1, (20, 10, 170, 90), self.root, require_figure_bbox=True)
        self.assertEqual(result["figure"]["bbox"], [20, 10, 170, 90])
