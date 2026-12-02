import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from xml.etree import ElementTree

import pymupdf

from scripts.component_extraction.component_exporter import encode_path, export_components, validated_review
from scripts.component_extraction.run_extraction import run_extraction


class PdfComponentsTests(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.pdf = self.root / "source.pdf"
        with pymupdf.open() as document:
            page = document.new_page(width=180, height=180)
            page.draw_rect((25, 32, 94, 55), color=(0,0,0), fill=(0.4,0.7,0.8))
            page.insert_text((29, 46), "Pool", fontsize=9)
            page.draw_bezier((25,100),(45,70),(65,120),(92,100), color=(0,0,0))
            document.save(self.pdf)
        self.crop = (15, 22, 150, 145)

    def test_pdf_only_inputs_repeat_with_unrelated_html(self):
        a = self.root / "first"
        b = self.root / "second"
        primitives, candidates = run_extraction(self.pdf, 1, self.crop, a)
        (self.root / "figure.html").write_text("<svg><rect width='1000'/></svg>", encoding="utf-8")
        repeat, repeated_candidates = run_extraction(self.pdf, 1, self.crop, b)
        self.assertEqual(primitives, repeat)
        self.assertEqual(candidates, repeated_candidates)
        self.assertEqual((a/"pdf_operations.json").read_bytes(), (b/"pdf_operations.json").read_bytes())
        self.assertEqual((a/"component_inspector.html").read_bytes(), (b/"component_inspector.html").read_bytes())
        self.assertEqual(primitives["figure"]["normalization"]["raw_to_figure_matrix"], [1,0,0,1,-15,-22])
        block = next(c for c in candidates["components"] if c["component_type"] == "Block")
        self.assertEqual(block["name"], "Pool")
        self.assertGreaterEqual(len(block["primitive_ids"]), 2)

    def test_confirmed_review_export_and_fingerprint_mismatch(self):
        source = self.root / "extraction"
        primitives, candidates = run_extraction(self.pdf, 1, self.crop, source)
        block = next(c for c in candidates["components"] if c["component_type"] == "Block")
        curve = next(x for x in primitives["primitives"] if x["element_type"] == "curve")
        review = {"schema_version": 1, "figure_id": primitives["source"]["figure_id"],
                  "primitive_fingerprints": {x["primitive_id"]: x["fingerprint"] for x in primitives["primitives"]},
                  "components":[{**block,"status":"confirmed"},
                     {"component_id":"component-manual-curve", "name":"Curve", "component_type":"Connection",
                      "status":"confirmed","parent_id":None,"primitive_ids":[curve["primitive_id"]]}]}
        destination = self.root / "library"
        destination.mkdir()
        result = export_components(primitives, review, source, destination)
        self.assertEqual(len(result["components"]), 2)
        folder = destination / "components/component-manual-curve"
        geometry = json.loads((folder/"geometry.json").read_text())
        self.assertIn("C ", geometry["primitives"][0]["component_svg_path"])
        self.assertEqual(geometry["primitives"][0]["page_bbox"], curve["bbox"])
        svg = ElementTree.parse(folder/"component.svg").getroot()
        self.assertTrue(any(node.tag.endswith("path") and node.get("data-primitive-id") for node in svg.iter()))
        review["primitive_fingerprints"][curve["primitive_id"]] = "changed"
        with self.assertRaisesRegex(ValueError, "changed"):
            validated_review(primitives, review)

    def test_tied_arrow_tips_are_kept_as_alternatives(self):
        path = self.root / "ambiguous.pdf"
        with pymupdf.open() as document:
            page = document.new_page(width=200, height=120)
            page.draw_line((20, 55), (40, 55), color=(0,0,0))
            page.draw_polyline([(38, 53), (45,55), (38,57)], closePath=True, color=None, fill=(0,0,0))
            page.draw_polyline([(38, 52), (46,55), (38,58)], closePath=True, color=None, fill=(0,0,0))
            document.save(path)
        _, groups = run_extraction(path, 1, None, self.root/"ambiguous")
        alternatives = groups["alternatives"]
        self.assertEqual(len(alternatives), 2)
        self.assertTrue(all(c["status"]=="uncertain" and "competing_tip" in c["grouping_evidence"]
                            for c in alternatives))
        self.assertEqual(len(set(alternatives[0]["primitive_ids"]) & set(alternatives[1]["primitive_ids"])), 1)

    def test_vector_export_preserves_cubic_coordinates_and_closed_rectangles(self):
        path = encode_path({"items":[["c",[10,20],[15,5],[20,18],[30,12]],
                                     ["re",[31,12,41,20],-1]]}, [1,0,0,1,-10,-10])
        self.assertTrue(path.startswith("M 0 10 C 5 -5 10 8 20 2"))
        self.assertTrue(path.endswith("Z"))
