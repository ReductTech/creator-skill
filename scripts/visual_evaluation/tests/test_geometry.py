import unittest
from math import hypot

from scripts.visual_evaluation.element_matcher import match_elements
from scripts.visual_evaluation.geometry_metrics import color_difference, evaluate_geometry, geometry_for
from scripts.visual_evaluation.tests.test_matching import document, element


def rectangle(bounds):
    x0, y0, x1, y1 = bounds
    return [[[x0, y0], [x1, y0], [x1, y1], [x0, y1], [x0, y0]]]


class GeometryTests(unittest.TestCase):
    def test_position_size_iou_shape_and_color(self):
        first, second = [10, 20, 30, 40], [13, 24, 34, 46]
        a = element("a", "rect", first, paths=rectangle(first), fill=[1, 0, 0])
        b = element("b", "rect", second, paths=rectangle(second), fill_rgba=[0, 0, 1, 1])
        document([a, b])
        metrics = geometry_for([a], [b])
        self.assertAlmostEqual(metrics["position"]["x_offset"], 0.035)
        self.assertAlmostEqual(metrics["position"]["y_offset"], 0.05)
        self.assertAlmostEqual(metrics["position"]["center_distance"], hypot(0.035, 0.05))
        self.assertAlmostEqual(metrics["position"]["position_error"], (77/4)**0.5 / 100)
        self.assertAlmostEqual(metrics["size"]["width_error"], 0.01)
        self.assertAlmostEqual(metrics["size"]["height_error"], 0.02)
        self.assertAlmostEqual(metrics["size"]["size_error"], hypot(0.01, 0.02))
        self.assertAlmostEqual(metrics["size"]["bounding_box_iou"], 272/590)
        self.assertGreater(metrics["shape"]["shape_similarity"], metrics["shape"]["path_similarity"])
        self.assertAlmostEqual(metrics["color"]["fill_color_difference"]["delta_e76"], 176.314, places=2)
        self.assertEqual(metrics["color"]["stroke_color_difference"]["status"], "not_evaluated")

    def test_white_compositing_and_text(self):
        opacity = color_difference([0, 0, 0, 1], [0, 0, 0, 0.5])
        self.assertAlmostEqual(opacity["delta_e76"], 53.389, places=2)
        self.assertEqual(opacity["foreground_delta_e76"], 0)
        self.assertEqual(opacity["alpha_error"], 0.5)
        a = element("a", "span", [10, 20, 30, 28], text_content="Known", font_size=10, fill=[0, 0, 0])
        b = element("b", "text", [10, 21, 30, 29], text_content="Know", rendered_font_size=11,
                    text_color_rgba=[0, 0, 0, 1])
        document([a, b])
        metrics = geometry_for([a], [b])
        text = metrics["text"]
        self.assertFalse(text["text_exact_match"])
        self.assertAlmostEqual(text["text_similarity"], 8/9)
        self.assertAlmostEqual(text["font_size_error"], 1/hypot(100, 100))
        self.assertAlmostEqual(text["text_position_error"], 0.01)
        self.assertEqual(text["font_color_difference"]["delta_e76"], 0)
        self.assertEqual(metrics["shape"]["status"], "not_evaluated")

    def test_uncertain_matches_do_not_change_score(self):
        a = element("a", "rect", [10, 20, 20, 30])
        b = element("b", "rect", [10, 20, 20, 30])
        ambiguous = [30, 60, 60, 70]
        left = document([a, element("x", "rect", ambiguous)])
        right = document([b, element("y", "rect", ambiguous), element("z", "rect", ambiguous)])
        left["source"], right["source"] = "pdf", "html"
        report = evaluate_geometry(left, right, match_elements(left, right))
        self.assertEqual(report["summary"]["score"], 1)
        self.assertEqual(report["summary"]["uncertain"], 1)
        self.assertEqual(report["summary"]["scored_matches"], 1)
        self.assertEqual(report["summary"]["uncertain_target_elements"], 2)
        self.assertEqual(report["regions"]["middle-center"]["uncertain"], 1)

    def test_connections_with_known_modules_and_unresolved_direction(self):
        def diagram(prefix, direction, include=True):
            left, right = [5, 38, 25, 62], [75, 38, 95, 62]
            nodes = [element(prefix+"l", "rect", left, paths=rectangle(left)),
                     element(prefix+"r", "rect", right, paths=rectangle(right))]
            if include:
                nodes.append(element(prefix+"s", "path", paths=[[[25, 50], [75, 50]]],
                                     **{f"marker_{direction}": "url(#arrow)"}))
            result = document(nodes)
            result["source"] = prefix
            return result

        a = diagram("a", "end")
        for direction, include, status in (
            ("end", True, "matched"), ("start", True, "wrong_connection"),
            ("none", True, "uncertain"), ("end", False, "missing_connection"),
        ):
            with self.subTest(status=status):
                b = diagram("b", direction, include)
                reports = evaluate_geometry(a, b, match_elements(a, b))["connections"]
                self.assertGreaterEqual(reports["summary"][status], 1)
                if status == "uncertain":
                    self.assertIsNone(reports["summary"]["score"])
