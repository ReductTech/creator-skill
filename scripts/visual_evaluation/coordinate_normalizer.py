"""Map rendered elements to the local, displayed PDF Figure in points."""

from math import hypot

from .common import box_fields, intersection, union_bounds

IDENTITY = [1, 0, 0, 1, 0, 0]


def affine(point, matrix):
    x, y = point
    a, b, c, d, e, f = matrix
    return [a*x + c*y + e, b*x + d*y + f]


def compose(outer, inner):
    a, b, c, d, _, _ = outer
    g, h, i, j, x, y = inner
    return [a*g + c*h, b*g + d*h, a*i + c*j, b*i + d*j, *affine([x, y], outer)]


def map_box(box, point):
    x0, y0, x1, y1 = box
    corners = [point([x, y]) for x in (x0, x1) for y in (y0, y1)]
    return [min(p[0] for p in corners), min(p[1] for p in corners),
            max(p[0] for p in corners), max(p[1] for p in corners)]


def dimensions(box):
    width, height = box[2] - box[0], box[3] - box[1]
    if min(width, height) <= 0:
        raise ValueError("Figure has no area after rendering")
    return width, height


def margins(outer, inner):
    return dict(zip(("left", "top", "right", "bottom"),
                    (inner[0]-outer[0], inner[1]-outer[1], outer[2]-inner[2], outer[3]-inner[3])))


def svg_layout(figure, coordinate_space):
    svg = figure.get("svg")
    if not svg or not svg.get("viewbox") or not svg.get("screen_ctm"):
        return None
    x, y, width, height = svg["viewbox"]
    if min(width, height) <= 0:
        return None
    sx, sy = coordinate_space.get("scroll", [0, 0])
    matrix = compose([1, 0, 0, 1, sx, sy], svg["screen_ctm"])
    if abs(matrix[0]*matrix[3] - matrix[1]*matrix[2]) < 1e-12:
        return None
    rendered = map_box([x, y, x+width, y+height], lambda point: affine(point, matrix))
    scale_x, scale_y = hypot(matrix[0], matrix[1]), hypot(matrix[2], matrix[3])
    return {
        **svg, "viewbox_to_document_matrix": matrix, "projected_viewbox_bbox_css_px": rendered,
        "viewbox_axis_scales_css_px": [scale_x, scale_y],
        "viewbox_axis_scale_ratio": scale_x/scale_y,
        "letterbox_css_px": margins(svg["viewport_bbox"], rendered),
        "container_insets_css_px": margins(figure["bbox"], rendered),
    }


def figure_frame(report, reference=None):
    figure, space = report["figure"], report["coordinate_space"]
    rotation = space.get("rotation_matrix", IDENTITY)
    container = figure.get("display_bbox", figure["bbox"])
    svg = svg_layout(figure, space)
    use_projected_viewbox = bool(svg and svg["is_selected_root"])
    basis = svg["projected_viewbox_bbox_css_px"] if use_projected_viewbox else container
    width, height = dimensions(basis)
    view_width, view_height = dimensions(container)
    ref_width, ref_height = reference or (width, height)
    ref_box = [0, 0, ref_width, ref_height]
    diagonal = hypot(ref_width, ref_height)
    scale = min(ref_width/width, ref_height/height)
    # Centered contain in rendered coordinates. This preserves stretch, rotation,
    # and layout already introduced by the browser instead of undoing its CTM.
    left = (ref_width-width*scale)/2
    top = (ref_height-height*scale)/2
    displayed_to_figure = [scale, 0, 0, scale, left-basis[0]*scale, top-basis[1]*scale]
    raw_to_figure = compose(displayed_to_figure, rotation)
    fitted = [left, top, left+width*scale, top+height*scale]
    if svg:
        svg["viewbox_to_figure_matrix"] = compose(raw_to_figure, svg["viewbox_to_document_matrix"])
        svg["letterbox_pt"] = {key: value*scale for key, value in svg["letterbox_css_px"].items()}
        svg["container_insets_pt"] = {key: value*scale for key, value in svg["container_insets_css_px"].items()}
    return {
        "method": "centered_uniform_fit" if reference is not None else "local_origin",
        "basis": "projected_svg_viewbox" if use_projected_viewbox else "figure_bounds",
        "basis_bbox": basis, "container_bbox": container,
        "raw_unit": space.get("unit"),
        "width": ref_width, "height": ref_height, "diagonal": diagonal,
        "reference_bbox_pt": ref_box, "reference_aspect_ratio": ref_width/ref_height,
        "aspect_ratio": width/height, "container_aspect_ratio": view_width/view_height,
        "aspect_ratio_delta": width/height - ref_width/ref_height,
        "container_aspect_ratio_delta": view_width/view_height - ref_width/ref_height,
        "uniform_scale": scale, "raw_to_figure_matrix": raw_to_figure,
        "display_to_figure_matrix": displayed_to_figure,
        "fitted_bbox_pt": fitted, "fit_margins_pt": margins(ref_box, fitted),
        "svg": svg,
        "position_unit": "fraction of the shared PDF Figure width or height",
        "isotropic_unit": "fraction of the shared PDF Figure diagonal",
    }


def normalize_report(report, *, reference=None):
    """Map original coordinates into PDF Figure points and retain score projections."""
    frame = figure_frame(report, reference)
    report["figure"]["normalization"] = frame
    matrix = frame["raw_to_figure_matrix"]
    scale = frame["uniform_scale"]
    width, height, diagonal = frame["width"], frame["height"], frame["diagonal"]

    def convert(point):
        return affine(point, matrix)

    def fraction(point):
        return [point[0]/width, point[1]/height]

    elements = {item["element_id"]: item for item in report["elements"]}
    for element in elements.values():
        bounds = element["bbox"]
        visible_bounds = element.get("visible_bbox", bounds)
        paths = element.get("paths") or []
        direction = element.get("direction")
        if isinstance(direction, list):
            direction = affine(direction, [*(value/scale for value in matrix[:4]), 0, 0])
        size = element.get("rendered_font_size", element.get("font_size"))
        screen_transform = element.get("transform")
        local_to_figure = None
        if element.get("namespace") == "svg" and isinstance(screen_transform, list):
            sx, sy = report["coordinate_space"].get("scroll", [0, 0])
            local_to_figure = compose(matrix, compose([1, 0, 0, 1, sx, sy], screen_transform))
        converted = {
            **box_fields(map_box(bounds, convert)),
            "unit": "pt",
            "visible_bbox": map_box(visible_bounds, convert) if visible_bounds is not None else None,
            "paths": [[convert(point) for point in path] for path in paths],
            "text_origin": convert(element["origin_point"]) if element.get("origin_point") else None,
            "direction": direction, "font_size": size*scale if size else None,
            "svg_local_to_figure_matrix": local_to_figure,
        }
        element["figure_coordinates"] = converted
        data = {
            **box_fields(map_box(converted["bbox"], fraction)),
            "visible_bbox": map_box(converted["visible_bbox"], fraction) if visible_bounds is not None else None,
            "isotropic_bbox": [value/diagonal for value in converted["bbox"]],
            "paths": [[fraction(point) for point in path] for path in converted["paths"]],
            "isotropic_paths": [[[axis/diagonal for axis in point] for point in path] for path in converted["paths"]],
            "text_origin": fraction(converted["text_origin"]) if converted["text_origin"] is not None else None,
            "direction": direction, "font_size": converted["font_size"]/diagonal if size else None,
            "bounds_clipped": bool(visible_bounds and any(abs(a-b) > 1e-6 for a, b in zip(bounds, visible_bounds))),
        }
        parent = elements.get(element.get("parent_id"))
        lineage = []
        while parent:
            lineage.append(parent)
            parent = elements.get(parent.get("parent_id"))
        for node in [element, *lineage]:
            region = dict(node.get("attributes", [])).get("data-region")
            if region:
                break
        else:
            region = region_for(data["center"])
        data["region"] = region
        data["ancestors"] = [node["element_type"] for node in lineage]
        element["normalized"] = data

    # Full-canvas filled rectangles do not describe content insets.
    boxes = []
    for element in elements.values():
        if not element["score_eligible"]:
            continue
        converted = element["figure_coordinates"]
        fill = element.get("fill_rgba")
        filled = fill[3] > 0 if fill else element.get("fill") not in (None, "none")
        if element["element_type"] == "rect" and filled and not element.get("stroke") and any(
            all(abs(x-y) <= 0.05 for x, y in zip(converted["bbox"], box))
            for box in (frame["fitted_bbox_pt"], frame["reference_bbox_pt"])
        ):
            continue
        if converted["visible_bbox"] is not None:
            visible = intersection(converted["visible_bbox"], frame["reference_bbox_pt"])
            if visible is not None:
                boxes.append(visible)
    frame["content_bbox_pt"] = union_bounds(boxes) if boxes else None
    frame["content_margins_pt"] = margins(frame["reference_bbox_pt"], frame["content_bbox_pt"]) if boxes else None
    return report


def normalize_pair(source, target, *, anchors=None):
    normalize_report(source)
    source_frame = source["figure"]["normalization"]
    normalize_report(target, reference=(source_frame["width"], source_frame["height"]))
    target_frame = target["figure"]["normalization"]
    a, b = source_frame["content_margins_pt"], target_frame["content_margins_pt"]
    target_frame["content_margin_delta_pt"] = {key: b[key]-a[key] for key in a} if a and b else None
    target_frame["anchor_validation"] = validate_anchors(source, target, anchors)
    return source, target


def validate_anchors(source, target, anchors):
    if anchors is None:
        return {"status": "not_provided", "used_for_fit": False, "pairs": []}
    if not isinstance(anchors, list):
        raise ValueError("Anchors must be a JSON array of source_element_id and target_element_id records")
    source_ids = {item["element_id"]: item["figure_coordinates"]["center"] for item in source["elements"]}
    target_ids = {item["element_id"]: item["figure_coordinates"]["center"] for item in target["elements"]}
    pairs = []
    for anchor in anchors:
        if not isinstance(anchor, dict):
            raise ValueError("Each anchor must be a JSON object")
        left, right = anchor.get("source_element_id"), anchor.get("target_element_id")
        if not isinstance(left, str) or not isinstance(right, str) or left not in source_ids or right not in target_ids:
            raise ValueError(f"Unknown anchor element IDs: {left!r}, {right!r}")
        offset = [b-a for a, b in zip(source_ids[left], target_ids[right])]
        pairs.append({
            "source_element_id": left, "target_element_id": right,
            "source_center_pt": source_ids[left], "target_center_pt": target_ids[right],
            "offset_pt": offset, "center_distance_pt": hypot(*offset),
        })
    return {"status": "evaluated", "used_for_fit": False, "pairs": pairs}


def region_for(center):
    x, y = center
    return f"{('top', 'middle', 'bottom')[min(2, max(0, int(y * 3)))]}-" \
           f"{('left', 'center', 'right')[min(2, max(0, int(x * 3)))]}"
