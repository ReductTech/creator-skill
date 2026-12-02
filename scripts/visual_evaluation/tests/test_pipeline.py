import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import pymupdf

from scripts.visual_evaluation.common import new_output


class PipelineTests(unittest.TestCase):
    def test_cli_reads_rotated_pdf_and_rendered_svg(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            pdf = root / "known.pdf"
            with pymupdf.open() as document:
                page = document.new_page(width=100, height=80)
                page.draw_rect(pymupdf.Rect(15, 20, 45, 35), color=None, fill=(1, 0, 0))
                page.set_rotation(90)
                document.save(pdf)
            html = root / "known.svg"
            html.write_text(
                '<svg xmlns="http://www.w3.org/2000/svg" width="160" height="200" viewBox="0 0 80 100">'
                '<rect x="45" y="15" width="15" height="30" fill="red"/></svg>',
                encoding="utf-8",
            )
            output = root / "evaluation"
            script = Path(__file__).resolve().parents[1] / "run_evaluation.py"
            run = subprocess.run([sys.executable, str(script), "--pdf", str(pdf), "--page", "1", "--bbox",
                                  "0,0,100,80", "--html", str(html), "--selector", "svg",
                                  "--output", str(output)], capture_output=True, text=True, timeout=60)
            self.assertEqual(run.returncode, 0, run.stderr)
            self.assertEqual({item.name for item in output.iterdir()}, {
                "pdf_elements.json", "html_elements.json", "matches.json", "geometry_report.json",
                "source.svg", "original.png", "rendered.png", "pdf_images", "element_inspector.html",
            })
            report = json.loads((output / "geometry_report.json").read_text(encoding="utf-8"))
            row, = report["elements"]
            self.assertEqual(row["status"], "matched")
            self.assertAlmostEqual(row["metrics"]["position"]["position_error"], 0)
            self.assertAlmostEqual(row["metrics"]["size"]["bounding_box_iou"], 1)
            self.assertEqual(row["metrics"]["color"]["fill_color_difference"]["delta_e76"], 0)
            self.assertGreater(row["metrics"]["shape"]["shape_similarity"], 0.92)

    def test_output_preserves_existing_and_discards_failed_run(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            result = root / "result"
            with self.assertRaises(RuntimeError):
                with new_output(result) as staged:
                    (staged / "file.txt").write_text("partial", encoding="utf-8")
                    raise RuntimeError
            self.assertFalse(result.exists())
            result.mkdir()
            original = result / "file.txt"
            original.write_text("original", encoding="utf-8")
            with self.assertRaises(ValueError), new_output(result):
                self.fail("Existing output must never be entered")
            self.assertEqual(original.read_text(encoding="utf-8"), "original")
