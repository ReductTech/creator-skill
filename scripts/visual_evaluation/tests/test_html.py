import tempfile
import unittest
from pathlib import Path

from PIL import Image

from scripts.visual_evaluation.html_extractor import extract_html


class HtmlExtractionTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        html = self.root / "fixture.html"
        html.write_text("""<!doctype html><style>
        body { margin: 0; } #figure {position: absolute; left: 20px; top: 15px;
        width: 300px; height: 200px} svg { position: absolute; display: block; }
        #label { position: absolute; left: 240px; top: 10px; color: blue; }
        </style><div id="figure"><svg width="200" height="100" viewBox="0 0 100 50">
          <defs><rect id="definition" width="20" height="10"/></defs>
          <g id="group" transform="translate(10 5) scale(2)">
            <rect id="shape" x="5" y="2" width="15" height="8" fill="#ff0000"/>
            <line id="line" x1="0" y1="0" x2="10" y2="0" stroke="black"/>
            <circle id="hidden" cx="6" cy="6" r="3" style="opacity:0"/>
          </g>
        </svg><span id="label">Known</span>
        <span id="zero"></span></div>""", encoding="utf-8")
        self.report = extract_html(str(html), self.root, selector="#figure", viewport=(600, 400),
                                   device_scale_factor=2)
        self.by_id = {row["dom_id"]: row for row in self.report["elements"] if row.get("dom_id")}

    def test_svg_coordinates_and_transform(self):
        shape = self.by_id["shape"]
        self.assertEqual(shape["bbox"], [60, 33, 120, 65])
        self.assertEqual(shape["local_bbox"], [5, 2, 20, 10])
        self.assertEqual(shape["viewbox_bbox"], [20, 9, 50, 25])
        self.assertEqual(shape["transform"], [4, 0, 0, 4, 40, 25])
        self.assertIn(["fill", "#ff0000"], shape["attributes"])
        self.assertEqual(shape["parent_id"], self.by_id["group"]["element_id"])
        self.assertTrue(shape["score_eligible"])
        self.assertFalse(self.by_id["group"]["score_eligible"])

    def test_html_coordinates_visibility_and_dpr(self):
        self.assertEqual(self.report["figure"]["bbox"], [20, 15, 320, 215])
        self.assertEqual(self.by_id["label"]["bbox"][:2], [260, 25])
        self.assertTrue(self.by_id["line"]["score_eligible"])
        for element in ("hidden", "definition", "zero"):
            self.assertFalse(self.by_id[element]["visible"], element)
        text, = [row for row in self.report["elements"] if row["element_type"] == "text"]
        self.assertEqual(text["text_content"], "Known")
        self.assertTrue(text["score_eligible"])
        self.assertEqual(self.report["coordinate_space"]["device_pixel_ratio"], 2)
        with Image.open(self.root / "rendered.png") as image:
            self.assertEqual(image.size, (600, 400))

    def test_standalone_svg_path_with_separate_contours(self):
        source = self.root / "standalone.svg"
        source.write_text(
            '<svg xmlns="http://www.w3.org/2000/svg" width="120" height="80">'
            '<path id="p" d="m 10,10 l 10,0 m 10,10 l 0,10" stroke="black" fill="none"/></svg>',
            encoding="utf-8",
        )
        report = extract_html(str(source), self.root, selector="svg")
        path, = [row for row in report["elements"] if row["element_type"] == "path"]
        self.assertEqual([segment[0] for segment in path["local_paths"]], [[10, 10], [30, 20]])
        self.assertEqual([segment[-1] for segment in path["local_paths"]], [[20, 10], [30, 30]])
