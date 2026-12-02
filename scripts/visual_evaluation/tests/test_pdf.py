import tempfile
import unittest
from pathlib import Path

import pymupdf as fitz

from scripts.visual_evaluation.pdf_extractor import extract_pdf


class PdfExtractionTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name)
        self.pdf = self.root / "source.pdf"
        with fitz.open() as document:
            page = document.new_page(width=300, height=240)
            page.draw_rect(fitz.Rect(50, 40, 110, 70), color=(0, 0, 1), fill=(1, 0, 0))
            page.insert_text((60, 97), "Known", fontsize=12)
            pixel = fitz.Pixmap(fitz.csRGB, fitz.IRect(0, 0, 2, 2), False)
            pixel.clear_with(128)
            self.xref = page.insert_image(fitz.Rect(140, 40, 164, 64), pixmap=pixel)
            page.set_cropbox(fitz.Rect(20, 10, 240, 190))
            page.set_rotation(90)
            document.save(self.pdf)
        self.report = extract_pdf(self.pdf, 1, (10, 10, 205, 160), self.root)

    def by_type(self, kind):
        return [element for element in self.report["elements"] if element["element_type"] == kind]

    def test_rectangle_position_crop_and_rotation(self):
        self.assertEqual(self.by_type("rect")[0]["bbox"], [30, 30, 90, 60])
        self.assertEqual(self.by_type("rect")[0]["fill"], [1, 0, 0])
        self.assertEqual(self.by_type("unsupported"), [])
        self.assertEqual(self.report["figure"]["display_bbox"], [20, 10, 170, 205])
        self.assertEqual(self.report["coordinate_space"]["rotation"], 90)
        image = fitz.Pixmap(self.root / "original.png")
        self.assertEqual((image.width, image.height), (300, 390))
        self.assertTrue((self.root / "source.svg").is_file())

    def test_text_span_character_and_paint_order(self):
        span, = self.by_type("span")
        self.assertEqual(span["text_content"], "Known")
        self.assertEqual(span["origin_point"], [40, 87])
        self.assertAlmostEqual(span["bbox"][1], 74.1, places=2)
        self.assertEqual(span["direction"], [1, 0])
        self.assertEqual(span["font_size"], 12)
        self.assertIsInstance(span["paint_order"], int)
        self.assertEqual(len(self.by_type("character")), 5)
        self.assertFalse(self.by_type("text")[0]["score_eligible"])

    def test_image_data_and_placement(self):
        image, = self.by_type("image")
        self.assertEqual(image["xref"], self.xref)
        self.assertEqual(image["bbox"], [120, 30, 144, 54])
        self.assertIsInstance(image["paint_order"], int)
        self.assertEqual((image["image_width"], image["image_height"]), (2, 2))
        self.assertTrue((self.root / image["image_file"]).read_bytes().startswith(b"\x89PNG"))
