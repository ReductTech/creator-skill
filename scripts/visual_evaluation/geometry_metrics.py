"""Evaluate accepted PaperFigure matches using element geometry and paint."""

from collections import Counter, defaultdict
from difflib import SequenceMatcher
from math import dist, exp, hypot, sqrt
from statistics import mean

import numpy as np

from .common import bounds_iou, union_bounds
from .connections import evaluate_connections
from .contours import nearest_distances, rgba, sample_paths
from .element_matcher import family


def lab(rgb):
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055)**2.4 for v in rgb]
    r, g, b = linear
    xyz = [(0.4124564*r + 0.3575761*g + 0.1804375*b) / 0.95047,
           0.2126729*r + 0.7151522*g + 0.0721750*b,
           (0.0193339*r + 0.1191920*g + 0.9503041*b) / 1.08883]
    x, y, z = [v**(1/3) if v > (6/29)**3 else v / (3*(6/29)**2) + 4/29 for v in xyz]
    return [116*y - 16, 500*(x-y), 200*(y-z)]


def color_difference(a, b):
    def composite(color):
        return [channel*color[3] + (1-color[3]) for channel in color[:3]]

    return {
        "status": "evaluated",
        "delta_e76": dist(lab(composite(a)), lab(composite(b))),
        "foreground_delta_e76": dist(lab(a[:3]), lab(b[:3])) if a[3] and b[3] else None,
        "alpha_error": abs(a[3] - b[3]),
        "source_rgba": a, "target_rgba": b, "background": "white",
    }


def unavailable(reason):
    return {"status": "not_evaluated", "reason": reason}


def paint_metric(source, target, role):
    def paint(elements):
        resolved = []
        for item in elements:
            value = rgba(item, role)
            if value and value[3] > 0:
                resolved.append(value)
            elif value is None:
                raw = item.get(role)
                if raw not in (None, "none"):
                    return None
        unique = {tuple(round(v, 4) for v in color): color for color in resolved}
        return list(unique.values())

    first, second = paint(source), paint(target)
    if first is None or second is None:
        return unavailable("Non-solid or unresolved paint")
    if not first and not second:
        return unavailable("Paint absent on both sides")
    if role == "text" and (not first or not second):
        return unavailable("Text paint unavailable")
    if len(first) > 1 or len(second) > 1:
        return unavailable("Group has several distinct paints for this role")
    return color_difference((first or [[1, 1, 1, 0]])[0], (second or [[1, 1, 1, 0]])[0])


def outline_metrics(source, target):
    def points(side):
        if any(item["normalized"]["bounds_clipped"] or item.get("paint_limitation")
               or item.get("geometry_clipped") or not item["normalized"]["isotropic_paths"] for item in side):
            return np.empty((0, 2))
        return sample_paths([path for item in side for path in item["normalized"]["isotropic_paths"]])

    a, b = points(source), points(target)
    if not len(a) or not len(b):
        return unavailable("Comparable unclipped vector contours unavailable")

    def fit(points):
        lo, hi = points.min(axis=0), points.max(axis=0)
        span = (hi-lo).max()
        return (points - (hi+lo)/2) / span

    def chamfer(first, second):
        return (first.mean() + second.mean()) / 2

    visual_a, visual_b = fit(a), fit(b)
    relative = float(chamfer(*nearest_distances(visual_a, visual_b)))
    forward, reverse = nearest_distances(a, b)
    positioned = float(chamfer(forward, reverse))
    tolerance = 0.003
    edge = float((np.mean(forward <= tolerance) + np.mean(reverse <= tolerance)) / 2)
    return {"status": "evaluated", "shape_similarity": exp(-relative / 0.055),
            "path_similarity": exp(-positioned / 0.012), "edge_similarity": edge,
            "shape_chamfer": relative, "path_chamfer": positioned, "edge_tolerance": tolerance}


def text_metrics(source, target, position):
    if not all(family(item) == "text" for item in [*source, *target]):
        return unavailable("Pair does not consist of text elements")
    a = " ".join(item["text_content"] for item in source)
    b = " ".join(item["text_content"] for item in target)
    sizes_a = [item["normalized"]["font_size"] for item in source]
    sizes_b = [item["normalized"]["font_size"] for item in target]
    font_error = abs(mean(sizes_a) - mean(sizes_b)) if all(sizes_a + sizes_b) else None
    return {
        "status": "evaluated", "source_text": a, "target_text": b, "text_exact_match": a == b,
        "text_similarity": SequenceMatcher(None, a, b, autojunk=False).ratio(),
        "font_size_error": font_error, "font_color_difference": paint_metric(source, target, "text"),
        "text_position_error": position["center_distance"],
    }


def geometry_for(source, target):
    a = union_bounds(item["normalized"]["bbox"] for item in source)
    b = union_bounds(item["normalized"]["bbox"] for item in target)
    edges = [after-before for before, after in zip(a, b)]
    dx, dy = (edges[0]+edges[2])/2, (edges[1]+edges[3])/2
    position = {"position_error": sqrt(mean(value**2 for value in edges)),
                "center_distance": hypot(dx, dy), "x_offset": dx, "y_offset": dy}
    dw, dh = abs(edges[2]-edges[0]), abs(edges[3]-edges[1])
    size = {"width_error": dw, "height_error": dh, "size_error": hypot(dw, dh),
            "bounding_box_iou": bounds_iou(a, b)}
    text = text_metrics(source, target, position)
    colors = {f"{role}_color_difference": paint_metric(source, target, role) for role in ("fill", "stroke")}
    shape = outline_metrics(source, target)
    metrics = {"position": position, "size": size, "color": colors, "text": text, "shape": shape}
    if all("figure_coordinates" in item for item in [*source, *target]):
        source_pt = union_bounds(item["figure_coordinates"]["bbox"] for item in source)
        target_pt = union_bounds(item["figure_coordinates"]["bbox"] for item in target)
        x0, y0, x1, y1 = (b-a for a, b in zip(source_pt, target_pt))
        delta_x, delta_y = (x0+x1)/2, (y0+y1)/2
        delta_w, delta_h = x1-x0, y1-y0
        metrics["figure_geometry_pt"] = {
            "source_bbox": source_pt, "target_bbox": target_pt,
            "center_offset": [delta_x, delta_y], "center_distance": hypot(delta_x, delta_y),
            "size_delta": [delta_w, delta_h], "size_error": hypot(delta_w, delta_h),
            "position_error": sqrt(mean(value**2 for value in (x0, y0, x1, y1))),
        }
    return metrics


def metric_score(metrics, connections):
    position = metrics["position"]
    size = metrics["size"]
    components = {
        "position": exp(-position["center_distance"] / 0.045),
        "size": exp(-size["size_error"] / 0.065),
    }
    if size["bounding_box_iou"] is not None:
        components["size"] = mean((components["size"], size["bounding_box_iou"]))
    shape, text = metrics["shape"], metrics["text"]
    if shape["status"] == "evaluated":
        components["shape"] = mean(shape[name] for name in ("shape_similarity", "path_similarity", "edge_similarity"))
    if text["status"] == "evaluated":
        components["text"] = text["text_similarity"]
        if text["font_size_error"] is not None:
            components["text"] = mean((components["text"], exp(-text["font_size_error"] / 0.025)))
        colors = [text["font_color_difference"]]
    else:
        colors = list(metrics["color"].values())
    evaluated_colors = [exp(-color["delta_e76"]/30 - color["alpha_error"])
                        for color in colors if color["status"] == "evaluated"]
    if evaluated_colors:
        components["color"] = mean(evaluated_colors)
    connection_scores = [item["score"] for item in connections if item["score"] is not None]
    if connection_scores:
        components["connections"] = mean(connection_scores)
    return mean(components.values()), components


def statistics(rows):
    scored = [row for row in rows if row["score"] is not None]
    status_counts = Counter(row["status"] for row in rows)
    result = {
        "score": mean(row["score"] for row in scored) if scored else None,
        "scored_matches": len(scored),
        **{status: status_counts[status] for status in ("matched", "missing", "extra", "uncertain")},
        "uncertain_source_elements": sum(len(row["source_elements"]) for row in rows if row["status"] == "uncertain"),
        "uncertain_target_elements": sum(len(row["target_elements"]) for row in rows if row["status"] == "uncertain"),
    }
    for category, names in {
        "position": ("position_error", "center_distance", "x_offset", "y_offset"),
        "size": ("width_error", "height_error", "size_error", "bounding_box_iou"),
        "shape": ("shape_similarity", "path_similarity", "edge_similarity"),
        "text": ("text_exact_match", "text_similarity", "font_size_error", "text_position_error"),
    }.items():
        result[category] = {}
        for name in names:
            values = [row["metrics"][category].get(name) for row in scored]
            values = [value for value in values if value is not None]
            result[category][name] = {"mean": mean(values) if values else None, "count": len(values)}
    result["color"] = {}
    for role in ("fill", "stroke", "font"):
        category = "text" if role == "font" else "color"
        values = [row["metrics"][category].get(f"{role}_color_difference", {}) for row in scored]
        deltas = [value["delta_e76"] for value in values if value.get("status") == "evaluated"]
        result["color"][f"{role}_delta_e76"] = {"mean": mean(deltas) if deltas else None, "count": len(deltas)}
    return result


def evaluate_geometry(pdf, html, matching):
    source = {item["element_id"]: item for item in pdf["elements"]}
    target = {item["element_id"]: item for item in html["elements"]}
    connections = evaluate_connections(list(source.values()), list(target.values()), matching)
    connections_by_match = defaultdict(list)
    for connection in connections["relations"]:
        if connection["match_id"]:
            connections_by_match[connection["match_id"]].append(connection)
    rows = []
    by_region = defaultdict(list)
    for match in matching["matches"]:
        a = [source[key] for key in match["source_element_ids"]]
        b = [target[key] for key in match["target_element_ids"]]
        regions = sorted({item["normalized"]["region"] for item in a or b})
        linked = connections_by_match[match["match_id"]]
        row = {**match, "source_elements": a, "target_elements": b, "regions": regions,
               "metrics": None, "score": None, "score_components": {}, "connections": linked}
        if match["status"] == "matched":
            row["metrics"] = geometry_for(a, b)
            row["score"], row["score_components"] = metric_score(row["metrics"], linked)
        rows.append(row)
        for region in regions:
            by_region[region].append(row)

    return {
        "schema_version": 1, "source": pdf["source"], "target": html["source"],
        "canvas": {"source": pdf["figure"], "target": html["figure"]},
        "summary": {**statistics(rows), "matching": matching["summary"],
                    "source_extracted": len(source), "target_extracted": len(target),
                    "source_aspect_ratio": pdf["figure"]["normalization"]["aspect_ratio"],
                    "target_aspect_ratio": html["figure"]["normalization"]["aspect_ratio"]},
        "regions": {key: statistics(by_region[key]) for key in sorted(by_region)},
        "elements": rows, "connections": connections,
        "excluded": {
            side: [{"element_id": item["element_id"], "element_type": item["element_type"],
                    "status": item.get("status"), "visible": item.get("visible")}
                   for item in items.values() if not item["score_eligible"]]
            for side, items in (("source", source), ("target", target))
        },
    }
