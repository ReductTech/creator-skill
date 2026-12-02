"""Extract PDF paint objects, text and embedded images with PyMuPDF."""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import pymupdf as fitz

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.visual_evaluation"
from .common import box_fields, intersection, new_output, pdf_arguments, write_json


def serial(value):
    if isinstance(value, (fitz.Point, fitz.Rect, fitz.Quad, fitz.Matrix, tuple, list)):
        return [serial(item) for item in value]
    if isinstance(value, dict):
        return {key: serial(item) for key, item in value.items()}
    return value


def path_samples(drawing):
    """Flatten PyMuPDF's path items into separate contours."""
    contours = []
    active = []

    def flush(close=False):
        if active:
            if close and active[0] != active[-1]:
                active.append(active[0])
            contours.append(active.copy())
            active.clear()

    for item in drawing["items"]:
        operator, *args = item
        if operator in {"re", "qu"}:
            flush(drawing["type"] == "f")
            if operator == "re":
                rect = args[0]
                points = [rect.tl, rect.tr, rect.br, rect.bl]
            else:
                quad = args[0]
                points = [quad.ul, quad.ur, quad.lr, quad.ll]
            contours.append([list(point) for point in [*points, points[0]]])
        elif operator in {"l", "c"}:
            start, *rest = [list(point) for point in args]
            if active and active[-1] != start:
                flush(drawing["type"] == "f")
            if not active:
                active.append(start)
            if operator == "l":
                active.extend(rest)
            else:
                first, second, end = rest
                for index in range(1, 33):
                    t = index / 32
                    s = 1 - t
                    active.append([s**3 * a + 3*s*s*t*b + 3*s*t*t*c + t**3*d
                                   for a, b, c, d in zip(start, first, second, end)])
        else:
            return None
    flush(drawing.get("closePath") or drawing["type"] == "f")
    return contours


def vector_objects(page, add, issues):
    scopes = []
    represented = set()
    try:
        drawings = page.get_drawings(extended=True)
    except TypeError:
        drawings = page.get_drawings()
        issues.append({"status": "partial", "feature": "drawing_clip_and_group_api"})
    for drawing in drawings:
        level = drawing.get("level", 0)
        while scopes and scopes[-1][0] >= level:
            scopes.pop()
        parent = scopes[-1][1] if scopes else None
        kind = drawing["type"]
        if kind in {"clip", "group"}:
            bounds = drawing.get("scissor") if kind == "clip" else drawing.get("rect")
            if bounds is not None:
                item = add(kind, bounds, parent=parent, eligible=False, raw_drawing=serial(drawing),
                           origin={"api": "get_drawings", "pdf_object_type": kind})
                if item:
                    scopes.append((level, item))
            continue
        operators = [item[0] for item in drawing["items"]]
        if len(operators) == 1:
            element_type = {"re": "rect", "l": "line", "c": "curve", "qu": "polygon"}.get(operators[0], "path")
        elif operators and all(operator == "l" for operator in operators) and (
            drawing.get("closePath") or drawing["items"][0][1] == drawing["items"][-1][-1]
        ):
            element_type = "polygon"
        else:
            element_type = "path"
        samples = path_samples(drawing)
        opacity = 1
        for _, scope in scopes:
            if scope["element_type"] == "group":
                opacity *= scope["raw_drawing"].get("opacity", 1)
        coverage = list(drawing["rect"])
        geometry_clipped = False
        for _, scope in scopes:
            if scope["element_type"] == "clip":
                clipped = intersection(coverage, scope["bbox"]) if coverage else None
                clip_items = scope["raw_drawing"]["items"]
                rectangular = len(clip_items) == 1 and clip_items[0][0] == "re"
                geometry_clipped |= not rectangular or clipped != coverage
                coverage = clipped
        if coverage is not None:
            add(element_type, drawing["rect"], parent=parent,
                visible_bbox=coverage, paths=samples, geometry_clipped=geometry_clipped, raw_drawing=serial(drawing),
                fill=serial(drawing.get("fill")), stroke=serial(drawing.get("color")),
                opacity=opacity, fill_opacity=drawing.get("fill_opacity"),
                stroke_opacity=drawing.get("stroke_opacity"), stroke_width=drawing.get("width"),
                visible=opacity > 0 and any(
                    drawing.get(paint) is not None and drawing.get(alpha) != 0
                    for paint, alpha in (("fill", "fill_opacity"), ("color", "stroke_opacity"))
                ),
                paint_order=drawing.get("seqno"), status="partial" if geometry_clipped or samples is None else "extracted",
                origin={"api": "get_drawings", "sequence": drawing.get("seqno")})
        if drawing.get("seqno") is not None:
            sequence = drawing["seqno"]
            represented.add(sequence)
            # PyMuPDF combines a fill followed by a stroke into a single fs path.
            if kind == "fs":
                represented.add(sequence + 1)
    return represented


def text_objects(page, blocks, add, issues):
    try:
        traces = page.get_texttrace()
    except AttributeError:
        traces = []
        issues.append({"status": "partial", "feature": "text_paint_order"})
    # A trace can cover several spans. Repeated origins may have fill and stroke.
    trace_by_origin = {}
    for trace in traces:
        for character in trace["chars"]:
            key = (character[0], *(round(axis, 2) for axis in character[2]))
            trace_by_origin.setdefault(key, {})[trace["seqno"]] = trace

    for block in blocks:
        if block["type"] != 0:
            continue
        block_id = block["number"]
        for line_index, line in enumerate(block["lines"]):
            line_text = "".join("".join(c["c"] for c in span["chars"]) for span in line["spans"])
            line_item = add("text", line["bbox"], eligible=False, text_content=line_text,
                            direction=list(line["dir"]), writing_mode=line["wmode"],
                            origin={"api": "get_text(rawdict)", "block": block_id, "line": line_index})
            if not line_item:
                continue
            line_item["visible"] = False
            for span_index, span in enumerate(line["spans"]):
                chars = span["chars"]
                span_origin = {"api": "get_text(rawdict)", "block": block_id,
                               "line": line_index, "span": span_index}
                font_size = span["size"]
                color = list(fitz.sRGB_to_rgb(span["color"]))
                paint = {}
                for char in chars:
                    if len(char["c"]) == 1:
                        key = (ord(char["c"]), *(round(axis, 2) for axis in char["origin"]))
                        paint.update(trace_by_origin.get(key, {}))
                visible = span.get("alpha", 255) > 0 and (
                    not paint or any(trace["type"] != 3 and trace["opacity"] > 0 for trace in paint.values())
                )
                style = {"fill": [component / 255 for component in color], "font_family": span["font"],
                         "font_size": font_size, "font_flags": span["flags"],
                         "char_flags": span.get("char_flags"), "direction": list(line["dir"]),
                         "opacity": span.get("alpha", 255) / 255, "visible": visible}
                span_item = add("span", span["bbox"], parent=line_item,
                                text_content="".join(char["c"] for char in chars),
                                origin_point=list(span["origin"]), paint_order=min(paint, default=None),
                                paint_orders=sorted(paint), origin=span_origin, **style)
                if span_item:
                    line_item["visible"] |= span_item["visible"]
                    for char_index, char in enumerate(chars):
                        add("character", char["bbox"], parent=span_item, eligible=False,
                            text_content=char["c"], origin_point=list(char["origin"]),
                            origin={**span_origin, "character": char_index}, **style)


def image_objects(page, blocks, clip, output, add, issues, paint_log):
    assets = output / "pdf_images"
    assets.mkdir()
    image_blocks = [block for block in blocks if block["type"] == 1]
    blocks_by_number = {block["number"]: block for block in image_blocks}
    resources = page.get_images(full=True)
    try:
        placements = page.get_image_info(xrefs=True)
    except (AttributeError, TypeError):
        placements = []
        issues.append({"status": "partial", "feature": "image_xref_and_placement_api"})
        for xref in dict.fromkeys(resource[0] for resource in resources):
            if hasattr(page, "get_image_rects"):
                placements.extend({"bbox": list(bounds), "transform": list(matrix), "xref": xref}
                                  for bounds, matrix in page.get_image_rects(xref, transform=True))
        placements.extend({**block, "xref": 0} for block in image_blocks if not any(
            list(block["bbox"]) == list(image["bbox"]) for image in placements
        ))
    mask_xrefs = {image[0]: image[1] for image in resources}
    image_paints = [(index, bounds) for index, (operation, bounds, *_) in enumerate(paint_log)
                    if operation == "fill-image"]
    for index, placed in enumerate(placements):
        if intersection(placed["bbox"], clip) is None:
            continue
        block = blocks_by_number.get(placed.get("number"))
        if not block or list(block["bbox"]) != list(placed["bbox"]):
            block = next((candidate for candidate in image_blocks
                          if list(candidate["bbox"]) == list(placed["bbox"])
                          and candidate.get("transform") == placed.get("transform")), {})
        xref = placed.get("xref", 0)
        embedded = None
        if xref:
            try:
                embedded = page.parent.extract_image(xref)
            except (RuntimeError, ValueError):
                pass
        data = embedded or block
        extension = data.get("ext")
        stem = f"xref-{xref}" if xref else f"inline-{index + 1:04d}"
        filename = f"{stem}.{extension}" if data.get("image") and extension else None
        if filename and not (assets / filename).exists():
            (assets / filename).write_bytes(data["image"])
        mask_xref = mask_xrefs.get(xref) or (embedded or {}).get("smask")
        mask_name = None
        if mask_xref:
            mask = page.parent.extract_image(mask_xref)
            if mask and mask.get("image"):
                mask_name = f"xref-{mask_xref}.{mask['ext']}"
                (assets / mask_name).write_bytes(mask["image"])
        elif block.get("mask"):
            mask_name = f"{stem}-mask.png"
            (assets / mask_name).write_bytes(block["mask"])
        digest = placed.get("digest")
        paint_order = None
        for position, (order, bounds) in enumerate(image_paints):
            if all(abs(a-b) < 0.002 for a, b in zip(bounds, placed["bbox"])):
                paint_order = order
                image_paints.pop(position)
                break
        add("image", placed["bbox"], xref=xref or None, image_format=extension, paint_order=paint_order,
            image_file=f"pdf_images/{filename}" if filename else None,
            mask_xref=mask_xref, mask_file=f"pdf_images/{mask_name}" if mask_name else None,
            image_width=placed.get("width", data.get("width")),
            image_height=placed.get("height", data.get("height")), transform=serial(placed.get("transform")),
            image_digest=digest.hex() if digest else None, image_clip_bbox=None,
            figure_intersection_bbox=intersection(placed["bbox"], clip),
            status="partial", origin={"api": "get_image_info", "placement": index, "xref": xref or None,
                                      "data_api": "extract_image" if embedded else "get_text(rawdict)"})


def extract_pdf(pdf, page_number, bbox, output, *, require_figure_bbox=False):
    pdf = Path(pdf).resolve(strict=True)
    output = Path(output)
    elements, issues = [], []
    with fitz.open(pdf) as document:
        if not document.is_pdf or not 1 <= page_number <= len(document):
            raise ValueError(f"Expected a PDF page in the range 1–{len(document)}")
        if require_figure_bbox and len(document) > 1 and bbox is None:
            raise ValueError("Supply --bbox for the Figure region of a multi-page PDF")
        page = document[page_number - 1]
        unrotated = page.rect * page.derotation_matrix
        requested = fitz.Rect(bbox if bbox is not None else unrotated)
        clip = requested & unrotated
        if clip.is_empty:
            raise ValueError("The figure bbox has no area inside the PDF CropBox")
        if require_figure_bbox and len(document) > 1 and clip == unrotated:
            raise ValueError("Figure evaluation needs a region smaller than the full page of a multi-page PDF")
        display_clip = clip * page.rotation_matrix

        def add(kind, bounds, *, origin, parent=None, eligible=True, visible=True, **attributes):
            coverage = attributes.pop("visible_bbox", list(bounds))
            clipped = intersection(coverage, clip)
            if clipped is None:
                return None
            item = {
                "element_id": f"pdf-{len(elements) + 1:06d}", "element_type": kind,
                **box_fields(list(bounds)), "visible_bbox": clipped, "visible": visible,
                "score_eligible": eligible and visible,
                "parent_id": parent["element_id"] if parent else None,
                "depth": parent["depth"] + 1 if parent else 0, "status": "extracted",
                "source": {"kind": "pdf_objects", "file": str(pdf), "page": page_number, **origin},
                **attributes,
            }
            elements.append(item)
            return item

        represented = vector_objects(page, add, issues)
        # Infinite clip retains full glyph and image geometry around the figure crop.
        blocks = page.get_text("rawdict", clip=fitz.INFINITE_RECT())["blocks"]
        text_objects(page, blocks, add, issues)
        paint_log = page.get_bboxlog() if hasattr(page, "get_bboxlog") else []
        image_objects(page, blocks, clip, output, add, issues, paint_log)
        for order, (operation, bounds, *_) in enumerate(paint_log):
            if intersection(bounds, clip) is None:
                continue
            if operation == "fill-shade" or (operation.endswith("-path") and order not in represented):
                add("unsupported", bounds, eligible=False, paint_order=order, status="unsupported",
                    origin={"api": "get_bboxlog", "operation": operation, "sequence": order})
        page.get_pixmap(matrix=fitz.Matrix(2, 2), clip=display_clip, alpha=False).save(output / "original.png")
        svg_artifact = None
        if any(item.get("paths") for item in elements):
            try:
                generated = page.get_svg_image(text_as_path=True)
                x0, y0, x1, y1 = display_clip
                first, remainder = generated.split(">", 1)
                attributes = {"viewBox": f"{x0:g} {y0:g} {x1-x0:g} {y1-y0:g}",
                              "width": f"{x1-x0:g}", "height": f"{y1-y0:g}"}
                for name, value in attributes.items():
                    first = re.sub(rf'\b{name}="[^"]*"', f'{name}="{value}"', first, count=1)
                (output / "source.svg").write_text(f"{first}>{remainder}", encoding="utf-8")
                svg_artifact = {"file": "source.svg", "kind": "pymupdf_pdf_to_svg",
                                "scope": "figure viewBox over converted page content"}
            except (RuntimeError, ValueError) as exc:
                issues.append({"status": "partial", "feature": "svg_conversion", "detail": str(exc)})

        report = {
            "schema_version": 1, "source": {"kind": "pdf_objects", "file": str(pdf), "page": page_number},
            "coordinate_space": {"unit": "pt", "origin": "unrotated CropBox top-left",
                                 "axes": "right, down", "rotation": page.rotation,
                                 "media_box": list(page.mediabox), "crop_box": list(page.cropbox),
                                 "page_bbox": list(unrotated), "rotation_matrix": list(page.rotation_matrix),
                                 "pdf_to_unrotated_matrix": list(page.transformation_matrix)},
            "figure": {"requested_bbox": list(requested), "bbox": list(clip), "display_bbox": list(display_clip)},
            "artifacts": {"render": "original.png", "render_scale": 2,
                          "converted_svg": svg_artifact, "images": "pdf_images/"},
            "limitations": ["Path clipping uses scissor bounds; glyph/image clipping and occlusion are partial."],
            "issues": issues, "elements": elements,
        }
    write_json(output / "pdf_elements.json", report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    pdf_arguments(parser)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        with new_output(args.output) as output:
            extract_pdf(args.pdf, args.page, args.bbox, output)
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
