import unittest

from scripts.visual_evaluation.common import box_fields, union_bounds
from scripts.visual_evaluation.coordinate_normalizer import normalize_report
from scripts.visual_evaluation.element_matcher import match_elements


def element(identity, kind, bbox=None, *, paths=None, **attributes):
    if bbox is None:
        points = [point for path in paths for point in path]
        bbox = union_bounds([x, y, x, y] for x, y in points)
    return {"element_id": identity, "element_type": kind, **box_fields(bbox),
            "paths": paths, "score_eligible": True, **attributes}


def document(elements, *, figure=None, coordinate_space=None):
    return normalize_report({
        "elements": elements, "figure": figure or {"bbox": [0, 0, 100, 100]},
        "coordinate_space": coordinate_space or {},
    })


class MatchingTests(unittest.TestCase):
    def test_pdf_rotation_and_browser_css_coordinates_normalize(self):
        a = element("p", "rect", [30, 30, 90, 60])
        b = element("h", "rect", [220, 100, 280, 220])
        pdf = document([a], figure={"bbox": [10, 10, 205, 160], "display_bbox": [20, 10, 170, 205]},
                       coordinate_space={"rotation_matrix": [0, 1, -1, 0, 180, 0]})
        html = document([b], figure={"bbox": [20, 60, 320, 450]},
                        coordinate_space={"device_pixel_ratio": 2})
        self.assertEqual(a["normalized"]["bbox"], b["normalized"]["bbox"])
        self.assertEqual(a["bbox"], [30, 30, 90, 60])
        self.assertEqual(match_elements(pdf, html)["summary"]["matched_cardinalities"], {"1:1": 1})

    def test_one_to_one_and_unmatched(self):
        pdf = document([element("p", "rect", [10, 20, 35, 40]),
                        element("missing", "span", [65, 0, 75, 10], text_content="Else")])
        html = document([element("h", "rect", [11, 20, 36, 40]),
                         element("extra", "image", [60, 60, 90, 90])])
        results = match_elements(pdf, html)
        self.assertEqual([match["status"] for match in results["matches"]], ["matched", "missing", "extra"])
        self.assertEqual(results["matches"][0]["target_element_id"], "h")

    def test_split_and_merge_arrow(self):
        shaft = [[10, 50], [75, 50]]
        head = [[75, 47], [82, 50], [75, 53], [75, 47]]
        for reverse in (False, True):
            with self.subTest(reverse=reverse):
                single = document([element("whole", "path", paths=[shaft, head])])
                parts = document([element("shaft", "line", paths=[shaft]),
                                  element("head", "polygon", paths=[head])])
                first, second = (parts, single) if reverse else (single, parts)
                result = match_elements(first, second)
                match, = result["matches"]
                self.assertEqual(match["cardinality"], "2:1" if reverse else "1:2")
                self.assertTrue(match["is_group_match"])
                self.assertEqual(match["status"], "matched")

    def test_coincident_fill_and_stroke_match_as_one_object(self):
        outline = [[[20, 20], [55, 20], [55, 30], [20, 30], [20, 20]]]
        combined = element("p", "rect", paths=outline, fill=[1, 0, 0], stroke=[0, 0, 0])
        reversed_outline = [outline[0][3:] + outline[0][1:4]]
        fill = element("fill", "path", paths=reversed_outline, fill=[1, 0, 0])
        stroke = element("stroke", "path", paths=reversed_outline, stroke=[0, 0, 0])
        report = match_elements(document([combined]), document([fill, stroke]))
        match, = report["matches"]
        self.assertEqual((match["status"], match["cardinality"]), ("matched", "1:2"))
        self.assertEqual(match["matching_method"], "complementary_paint_layers")

    def test_exact_duplicates_remain_uncertain(self):
        rect = [20, 20, 40, 40]
        pdf = document([element("p", "rect", rect)])
        html = document([element("h1", "rect", rect), element("h2", "rect", rect)])
        match, = match_elements(pdf, html)["matches"]
        self.assertEqual(match["status"], "uncertain")
        self.assertEqual(len(match["candidates"]), 2)

    def test_empty_inputs(self):
        self.assertEqual(match_elements(document([]), document([]))["matches"], [])
        self.assertEqual(match_elements(document([]), document([element("h", "rect", [10, 20, 30, 40])]))
                         ["summary"]["extra"], 1)
