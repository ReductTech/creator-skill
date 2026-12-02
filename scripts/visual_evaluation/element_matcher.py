"""Deterministic one-to-one assignment and local split/merge matching."""

from collections import Counter
from difflib import SequenceMatcher
from itertools import combinations
from math import dist, exp, hypot
import unicodedata

import numpy as np
from scipy.optimize import linear_sum_assignment

from .common import bounds_iou, union_bounds
from .contours import nearest_distances, rgba, sample_paths

MATCH_MIN = 0.72
CANDIDATE_MIN = 0.64
AMBIGUITY_MARGIN = 0.05
TEXT = {"text", "span", "character"}
IMAGE = {"image", "img", "canvas", "video"}


def family(element):
    kind = element["element_type"]
    if kind in TEXT and element.get("text_content"):
        return "text"
    if kind in IMAGE:
        return "image"
    return "geometry"


def comparable_text(text):
    return " ".join(unicodedata.normalize("NFKC", text).casefold().split())


def box_gap(a, b):
    return hypot(max(0, a[0] - b[2], b[0] - a[2]), max(0, a[1] - b[3], b[1] - a[3]))


def size_and_center(bounds):
    x0, y0, x1, y1 = bounds
    return (x1-x0, y1-y0), ((x0+x1)/2, (y0+y1)/2)


def extent_similarity(a, b, floor):
    size_a, _ = size_and_center(a)
    size_b, _ = size_and_center(b)
    return exp(-sum(abs(x-y) / max(x, y, floor) for x, y in zip(size_a, size_b)))


def paint_similarity(a, b, roles):
    values = []
    for role in roles:
        color_a, color_b = rgba(a, role), rgba(b, role)
        if color_a and color_b:
            values.append(max(0, 1 - dist(color_a, color_b) / 2))
    return sum(values) / len(values) if values else 0.7


def pair_candidate(a, b):
    kind = family(a)
    if kind != family(b):
        return 0
    first, second = a["normalized"], b["normalized"]
    bounds_a, bounds_b = first["bbox"], second["bbox"]
    displacement = dist(first["center"], second["center"])
    if displacement > (0.22 if kind == "text" else 0.17) and box_gap(bounds_a, bounds_b) > 0.025:
        return 0
    position = exp(-displacement / 0.065)
    size = extent_similarity(bounds_a, bounds_b, 0.012)
    region = 1 if first["region"] == second["region"] else 0.7
    ancestors_a, ancestors_b = set(first["ancestors"]), set(second["ancestors"])
    hierarchy = 1 if ancestors_a & ancestors_b else 0.7
    if kind == "text":
        text = SequenceMatcher(None, comparable_text(a["text_content"]),
                               comparable_text(b["text_content"]), autojunk=False).ratio()
        paint = paint_similarity(a, b, ("text",))
        return 0.36*position + 0.18*size + 0.36*text + 0.06*paint + 0.03*region + 0.01*hierarchy
    exact_type = a["element_type"] == b["element_type"]
    style = paint_similarity(a, b, ("fill", "stroke"))
    geometry = 0.85 if a.get("paths") and b.get("paths") else 0.65
    if a.get("paths") and b.get("paths"):
        closed = lambda element: any(path[0] == path[-1] for path in element["paths"] if len(path) > 2)
        if closed(a) != closed(b):
            geometry = 0.35
    type_score = 1 if exact_type or kind == "image" else 0.72
    return (0.38*position + 0.30*size + 0.12*type_score + 0.08*style
            + 0.07*geometry + 0.03*region + 0.02*hierarchy)


def group_candidates(singles, parts, scores):
    """Yield connected two/three-part hypotheses with union and contour evidence."""
    samples = {}

    def points(element, dense=False):
        key = (element["element_id"], dense)
        if key not in samples:
            paths = element["normalized"]["paths"]
            samples[key] = sample_paths(paths, spacing=0.001 if dense else 0.004,
                                        limit=192 if dense else 48)
        return samples[key]

    def roles(element):
        return {role for role in ("fill", "stroke") if (paint := rgba(element, role)) and paint[3] > 0}

    for i, single in enumerate(singles):
        if family(single) != "geometry" or not single.get("paths"):
            continue
        bbox = single["normalized"]["bbox"]
        size, center = size_and_center(bbox)
        span = max(size)
        if span < 0.006:
            continue
        nearby = []
        for j, part in enumerate(parts):
            if family(part) != "geometry" or not part.get("paths"):
                continue
            part_box = part["normalized"]["bbox"]
            if all(part_box[axis] >= bbox[axis] - 0.012 and part_box[axis+2] <= bbox[axis+2] + 0.012
                   for axis in range(2)) and box_gap(bbox, part_box) <= 0.008:
                part_size, part_center = size_and_center(part_box)
                if 0.06*span <= max(part_size) <= 1.15*span + 0.008:
                    nearby.append((dist(center, part_center), j))
        nearest = sorted(nearby)[:8]
        # PDF often combines identical fill and stroke contours into one paint
        # object while the browser exposes two coincident paths.
        if roles(single) == {"fill", "stroke"}:
            for j, k in combinations(sorted(index for _, index in nearest), 2):
                first, second = parts[j], parts[k]
                first_roles, second_roles = roles(first), roles(second)
                if not first_roles or not second_roles or first_roles & second_roles:
                    continue
                if max(abs(a-b) for member in (first, second)
                       for a, b in zip(bbox, member["normalized"]["bbox"])) > 0.0015:
                    continue
                a = points(single, dense=True)
                layer_points = [points(member, dense=True) for member in (first, second)]
                if not len(a) or any(not len(layer) for layer in layer_points):
                    continue
                if all(max(map(np.max, nearest_distances(a, layer))) <= 0.0025 for layer in layer_points):
                    paint = (paint_similarity(single, first, first_roles)
                             + paint_similarity(single, second, second_roles)) / 2
                    yield 0.96 + 0.04*paint, i, (j, k), "complementary_paint_layers"
        for count in (2, 3):
            for indexes in combinations(sorted(j for _, j in nearest), count):
                members = [parts[j] for j in indexes]
                boxes = [member["normalized"]["bbox"] for member in members]
                if all(member.get("parent_id") != members[0].get("parent_id") for member in members[1:]):
                    continue
                seen = {0}
                for _ in members[1:]:
                    seen.update(j for j in range(count) if any(
                        box_gap(boxes[j], boxes[k]) <= min(0.012, max(0.003, 0.1*span)) for k in seen
                    ))
                if len(seen) != count:
                    continue
                combined = union_bounds(boxes)
                _, group_center = size_and_center(combined)
                union_score = extent_similarity(bbox, combined, max(0.008, span * 0.22))
                if dist(center, group_center) > min(0.018, 0.22*span) or union_score < 0.73:
                    continue
                if any(bounds_iou(boxes[j], boxes[k]) is not None and bounds_iou(boxes[j], boxes[k]) > 0.8
                       for j, k in combinations(range(count), 2)):
                    continue
                single_points = points(single)
                group_points = np.concatenate([points(member) for member in members])
                if not len(single_points) or not len(group_points):
                    continue
                forward, reverse = nearest_distances(single_points, group_points)
                tolerance = min(0.012, max(0.003, 0.11*span))
                coverage = (np.mean(forward <= tolerance) + np.mean(reverse <= tolerance)) / 2
                if coverage < 0.83:
                    continue
                # Every member must explain some of the single contour that the
                # other members miss, or contain separate painted detail.
                if any(not len(points(member)) or
                       np.mean(nearest_distances(points(member), single_points)[0] <= tolerance) < 0.65
                       for member in members):
                    continue
                if any(max(scores[k, j] for k in range(len(singles)) if k != i) > scores[i, j] + 0.12
                       for j in indexes if len(singles) > 1):
                    continue
                value = float(0.50*union_score + 0.43*coverage + 0.07*exp(-dist(center, group_center)/0.012))
                strongest_single = max(scores[i, j] for j in indexes)
                if value >= 0.84 and value - strongest_single >= 0.08:
                    yield value, i, indexes, "connected_contour_union"


def match_elements(pdf, html):
    source = [item for item in pdf["elements"] if item["score_eligible"]]
    target = [item for item in html["elements"] if item["score_eligible"]]
    scores = np.array([[pair_candidate(a, b) for b in target] for a in source], dtype=float)
    scores = scores.reshape((len(source), len(target)))
    available_s, available_t = set(range(len(source))), set(range(len(target)))
    rows = []

    def record(s, t, status, method, value=None, **details):
        source_ids = [source[i]["element_id"] for i in s]
        target_ids = [target[j]["element_id"] for j in t]
        rows.append({
            "match_id": f"match-{len(rows)+1:06d}", "source_element_ids": source_ids, "target_element_ids": target_ids,
            "source_element_id": source_ids[0] if len(source_ids) == 1 else None,
            "target_element_id": target_ids[0] if len(target_ids) == 1 else None,
            "matching_score": round(float(value), 6) if value is not None else None,
            "matching_method": method, "is_group_match": max(len(s), len(t)) > 1,
            "cardinality": f"{len(s)}:{len(t)}", "status": status, **details,
        })
        available_s.difference_update(s)
        available_t.difference_update(t)

    if source and target:
        groups = [(value, (i,), js, method) for value, i, js, method in group_candidates(source, target, scores)]
        groups.extend((value, ii, (j,), method)
                      for value, j, ii, method in group_candidates(target, source, scores.T))
        groups.sort(key=lambda row: (-row[0], row[1], row[2]))
        for index, (value, ss, tt, method) in enumerate(groups):
            if not set(ss) <= available_s or not set(tt) <= available_t:
                continue
            ambiguous = [other for other in groups[index+1:]
                         if value - other[0] < AMBIGUITY_MARGIN and set(other[1]) <= available_s
                         and set(other[2]) <= available_t and (set(ss) & set(other[1]) or set(tt) & set(other[2]))]
            if ambiguous:
                all_s = sorted(set(ss).union(*(other[1] for other in ambiguous)))
                all_t = sorted(set(tt).union(*(other[2] for other in ambiguous)))
                options = [{"source_element_ids": [source[i]["element_id"] for i in aa],
                            "target_element_ids": [target[j]["element_id"] for j in bb],
                            "matching_score": round(score, 6)}
                           for score, aa, bb, _ in [(value, ss, tt, method), *ambiguous]]
                record(all_s, all_t, "uncertain", "competing_contour_groups", value, candidates=options)
            else:
                record(ss, tt, "matched", method, value)

    s_order, t_order = sorted(available_s), sorted(available_t)
    if s_order and t_order:
        remaining = scores[np.ix_(s_order, t_order)]
        count_s, count_t = remaining.shape
        weights = np.zeros((count_s, count_t + count_s))
        weights[:, :count_t] = np.where(remaining >= MATCH_MIN, remaining - MATCH_MIN + 1e-6, -1)
        for row, column in zip(*linear_sum_assignment(weights, maximize=True)):
            if column >= count_t or remaining[row, column] < MATCH_MIN:
                continue
            value = remaining[row, column]
            row_competitor = np.max(np.delete(remaining[row], column), initial=0)
            column_competitor = np.max(np.delete(remaining[:, column], row), initial=0)
            if value - max(row_competitor, column_competitor) >= AMBIGUITY_MARGIN:
                record((s_order[row],), (t_order[column],), "matched", "geometry_text_assignment", value)

    # Connect only locally competitive unresolved candidates. A long chain
    # of weaker alternatives would otherwise hide individual missing objects.
    best_source = {i: max((scores[i, j] for j in available_t), default=0) for i in available_s}
    best_target = {j: max((scores[i, j] for i in available_s), default=0) for j in available_t}
    plausible = {i: {j for j in available_t if scores[i, j] >=
                     max(CANDIDATE_MIN, best_source[i] - 0.08, best_target[j] - 0.08)}
                 for i in available_s}
    for start in sorted(available_s):
        if start not in available_s:
            continue
        ss, tt = {start}, set()
        while True:
            old_count = len(ss) + len(tt)
            tt.update(set().union(*(plausible[i] for i in ss)) & available_t)
            ss.update(i for i in available_s if plausible[i] & tt)
            if len(ss) + len(tt) == old_count:
                break
        if tt:
            candidates = sorted(
                ({"source_element_id": source[i]["element_id"], "target_element_id": target[j]["element_id"],
                  "matching_score": round(float(scores[i, j]), 6)}
                 for i in sorted(ss) for j in sorted(tt & plausible[i])),
                key=lambda item: (-item["matching_score"], item["source_element_id"], item["target_element_id"]),
            )
            record(sorted(ss), sorted(tt), "uncertain", "competing_or_weak_candidates",
                   candidates[0]["matching_score"], candidates=candidates)
    for i in sorted(available_s):
        record((i,), (), "missing", None)
    for j in sorted(available_t):
        record((), (j,), "extra", None)

    summary = Counter(row["status"] for row in rows)
    matched = Counter(row["cardinality"] for row in rows if row["status"] == "matched")
    return {
        "schema_version": 1, "matches": rows,
        "summary": {"source_elements": len(source), "target_elements": len(target),
                    **{status: summary[status] for status in ("matched", "uncertain", "missing", "extra")},
                    "matched_cardinalities": dict(matched)},
        "thresholds": {"match": MATCH_MIN, "candidate": CANDIDATE_MIN, "margin": AMBIGUITY_MARGIN},
    }
