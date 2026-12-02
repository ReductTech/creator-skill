"""Conservative directed connections between unambiguous figure modules."""

from collections import Counter
from itertools import combinations
from math import acos, degrees, dist, exp, hypot
from statistics import mean

from .element_matcher import family


def closed(path):
    return len(path) >= 4 and dist(path[0], path[-1]) < 1e-5


def marker(value):
    return bool(value and value != "none")


def boundary_distance(point, box):
    x, y = point
    x0, y0, x1, y1 = box
    if x0 <= x <= x1 and y0 <= y <= y1:
        return min(x-x0, x1-x, y-y0, y1-y)
    return hypot(max(x0-x, x-x1, 0), max(y0-y, y-y1, 0))


def module_for(point, modules):
    candidates = sorted((boundary_distance(point, item["normalized"]["bbox"]), item["element_id"])
                        for item in modules)
    near = [item for item in candidates if item[0] <= 0.017]
    if not near or (len(near) > 1 and near[1][0] - near[0][0] < 0.004):
        return None
    return near[0][1]


def triangle_corners(path):
    """Accept explicit three-vertex contours and reject ambiguous arrowheads."""
    if not closed(path):
        return None
    points = path[:-1]
    if len(points) == 3:
        return points
    # Browser arclength sampling can put the SVG corner between two samples.
    corners = []
    for i, point in enumerate(points):
        a, b = points[i-1], points[(i+1) % len(points)]
        length = dist(a, point) * dist(b, point)
        if length:
            cosine = sum((x-y)*(z-y) for x, y, z in zip(a, point, b)) / length
            if cosine > -0.8:
                corners.append(point)
    if len(corners) == 3:
        return corners
    return None


def find_tip(endpoint, from_point, heads, shaft_length):
    choices = []
    direction = [b-a for a, b in zip(from_point, endpoint)]
    for row, corners in heads:
        for tip_index, tip in enumerate(corners):
            a, b = [point for index, point in enumerate(corners) if index != tip_index]
            base = [(x+y)/2 for x, y in zip(a, b)]
            head_length = dist(base, tip)
            if not 0.001 < head_length <= min(0.045, shaft_length*0.45):
                continue
            if dist(a, b) > head_length * 2 or dist(endpoint, base) > head_length * 0.65:
                continue
            vector = [y-x for x, y in zip(base, tip)]
            alignment = sum(x*y for x, y in zip(vector, direction)) / (head_length * dist(endpoint, from_point))
            if alignment >= 0.85:
                choices.append((row["element_id"], tip))
    return choices[0] if len(choices) == 1 else None


def infer_edges(elements):
    geometry = [item for item in elements if item["score_eligible"] and family(item) == "geometry"]
    reliable = [item for item in geometry
                if not any((item["normalized"]["bounds_clipped"], item.get("geometry_clipped"),
                            item.get("paint_limitation")))]
    modules = []
    heads = []
    for item in reliable:
        normalized = item["normalized"]
        paths = normalized["paths"]
        triangles = [triangle_corners(path) for path in paths]
        heads.extend((item, corners) for corners in triangles if corners)
        if (min(normalized["width"], normalized["height"]) >= 0.009
                and (item["element_type"] == "rect" or (len(paths) == 1 and closed(paths[0]) and not triangles[0]))):
            modules.append(item)

    edges = []
    for item in geometry:
        item_id = item["element_id"]
        paths = item["normalized"]["paths"]
        open_paths = [path for path in paths if len(path) >= 2 and not closed(path)
                      and dist(path[0], path[-1]) >= 0.013]
        start_marker, end_marker = marker(item.get("marker_start")), marker(item.get("marker_end"))
        if len(open_paths) != 1:
            if start_marker or end_marker:
                edges.append({"shaft_id": item_id, "status": "uncertain", "reason": "Shaft unavailable or ambiguous"})
            continue
        shaft = open_paths[0]
        a, b = shaft[0], shaft[-1]
        if start_marker or end_marker:
            evidence = "svg_marker"
            tip_a, tip_b = (item_id, a) if start_marker else None, (item_id, b) if end_marker else None
        else:
            length = dist(a, b)
            tip_a = find_tip(a, shaft[1], heads, length) if dist(a, shaft[1]) > 0 else None
            tip_b = find_tip(b, shaft[-2], heads, length) if dist(b, shaft[-2]) > 0 else None
            evidence = "triangle_at_shaft_endpoint"
        if not tip_a and not tip_b:
            node_a, node_b = module_for(a, modules), module_for(b, modules)
            if node_a and node_b and node_a != node_b:
                edges.append({"shaft_id": item_id, "status": "uncertain", "reason": "Direction unavailable",
                              "module_candidates": sorted([node_a, node_b])})
            continue
        for tail, tip in ((a, tip_b), (b, tip_a)):
            if tip is None:
                continue
            head_id, end = tip
            start_node, end_node = module_for(tail, modules), module_for(end, modules)
            known = item in reliable and start_node and end_node and start_node != end_node
            edges.append({
                "shaft_id": item_id, "head_id": head_id, "status": "identified" if known else "uncertain",
                "start": tail, "end": end, "direction": [y-x for x, y in zip(tail, end)],
                "start_module_id": start_node, "end_module_id": end_node, "evidence": evidence,
                **({} if known else {"reason": "Endpoints do not identify two distinct modules reliably"}),
            })
    return edges


def evaluate_connections(source, target, matching):
    a, b = infer_edges(source), infer_edges(target)
    source_matches, target_matches = {}, {}
    forward, reverse = {}, {}
    for match in matching["matches"]:
        if match["status"] != "matched":
            continue
        left, right = match["source_element_ids"], match["target_element_ids"]
        source_matches.update((key, match["match_id"]) for key in left)
        target_matches.update((key, match["match_id"]) for key in right)
        if len(left) == len(right) == 1:
            forward[left[0]], reverse[right[0]] = right[0], left[0]

    def expected(edge, mapping):
        return tuple(mapping.get(edge.get(f"{side}_module_id")) for side in ("start", "end"))

    def endpoints(edge):
        return expected(edge, {edge.get(f"{side}_module_id"): edge.get(f"{side}_module_id")
                               for side in ("start", "end")})

    def plausible(edge, nodes):
        identified = [node for node in endpoints(edge) if node]
        candidates = edge.get("module_candidates", identified)
        return not candidates or all(node in nodes for node in candidates)

    relations, consumed = [], set()

    def record(first, second, status, score=None, **values):
        match_id = source_matches.get(first["shaft_id"]) if first else target_matches.get(second["shaft_id"])
        relations.append({"source": first, "target": second, "status": status,
                          "score": score, "match_id": match_id, **values})

    for first in a:
        nodes = expected(first, forward)
        if first["status"] != "identified" or None in nodes:
            record(first, None, "uncertain", reason=first.get("reason", "Module correspondence unavailable"))
            continue
        shaft_match = source_matches.get(first["shaft_id"])
        candidates = [(i, edge) for i, edge in enumerate(b) if i not in consumed and edge["status"] == "identified"
                      and (endpoints(edge) in (nodes, nodes[::-1]) or
                           (shaft_match and target_matches.get(edge["shaft_id"]) == shaft_match
                            and all(endpoint in reverse for endpoint in endpoints(edge))))]
        exact = [(i, edge) for i, edge in candidates if endpoints(edge) == nodes]
        candidates = exact or candidates
        if len(candidates) > 1:
            record(first, None, "uncertain", reason="Several comparable target connections")
        elif candidates:
            i, second = candidates[0]
            consumed.add(i)
            start_error, end_error = dist(first["start"], second["start"]), dist(first["end"], second["end"])
            u, v = first["direction"], second["direction"]
            cosine = sum(x*y for x, y in zip(u, v)) / (hypot(*u) * hypot(*v))
            angle = degrees(acos(max(-1, min(1, cosine))))
            same = endpoints(second) == nodes
            record(first, second, "matched" if same else "wrong_connection",
                   exp(-(start_error+end_error)/0.06) * (1-angle/180) if same else 0,
                   start_error=start_error, end_error=end_error, direction_error_degrees=angle)
        elif any(edge["status"] == "uncertain" and plausible(edge, nodes) for edge in b):
            record(first, None, "uncertain", reason="Target may contain an unresolved connection")
        else:
            record(first, None, "missing_connection", 0)

    for i, second in enumerate(b):
        if i in consumed:
            continue
        nodes = expected(second, reverse)
        if second["status"] != "identified" or None in nodes or any(
                (edge["status"] == "uncertain" and plausible(edge, nodes))
                or (edge["status"] == "identified" and endpoints(edge) in (nodes, nodes[::-1])) for edge in a):
            record(None, second, "uncertain", reason=second.get("reason", "Source correspondence unresolved"))
        else:
            record(None, second, "extra_connection", 0)
    counts = Counter(relation["status"] for relation in relations)
    values = [relation["score"] for relation in relations if relation["score"] is not None]
    return {"relations": relations, "summary": {
        "score": mean(values) if values else None,
        **{status: counts[status] for status in
           ("matched", "wrong_connection", "missing_connection", "extra_connection", "uncertain")},
    }}
