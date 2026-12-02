"""Extract PDF operators, paint primitives and provenance in Figure coordinates."""

if __name__=='__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from scripts.component_extraction.component_cli import main as _checked_main
    raise SystemExit(_checked_main(['extract-primitives',*sys.argv[1:]]))


import argparse
from collections import Counter
from hashlib import sha256
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import shutil

import pymupdf

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.component_extraction"

from .pdf_operations import inventory
from .pdf_font_linkage import link_fonts
from ..visual_evaluation.common import intersection, new_output, pdf_arguments, write_json
from ..visual_evaluation.coordinate_normalizer import normalize_report
from ..visual_evaluation.pdf_extractor import extract_pdf


def encloses(outer, inner, allowance=0.2):
    return all(outer[i] - allowance <= inner[i] and inner[i+2] <= outer[i+2]+allowance for i in (0, 1))


def read_fonts(document, page, output):
    directory = output / "pdf_fonts"
    directory.mkdir()
    records = {}
    for xref, _, kind, base, name, encoding, *_ in page.get_fonts(full=True):
        key = str(xref)
        if key in records:
            continue
        font = {"xref": xref, "pdf_name": base, "resource_name": name,
                "format": kind, "encoding": encoding, "asset": None}
        if xref:
            _, extension, _, data = document.extract_font(xref)
            if data and extension in {"ttf", "otf", "cff", "pfa", "pfb", "cid"}:
                path = directory / f"xref-{xref}.{extension}"
                path.write_bytes(data)
                font.update(format=extension, asset=f"pdf_fonts/{path.name}")
        records[key] = font
    return records


def align_paint_operations(operations, paint_log):
    raw = []
    for row in operations:
        code = row["operator"]
        if code in {"f","F","f*","B","B*","b","b*"}:
            raw.append(("fill-path",row))
        if code in {"S","s","B","B*","b","b*"}:
            raw.append(("stroke-path",row))
        if code == "INLINE IMAGE" or row.get("resource",{}).get("subtype") == "/Image":
            raw.append(("fill-image",row))
    rendered = [(order,item[0]) for order,item in enumerate(paint_log)
                if item[0] in {"fill-path","stroke-path","fill-image"}]
    if [kind for kind,_ in raw] != [kind for _,kind in rendered]:
        return {}
    return {order:row for (order,_),(_,row) in zip(rendered,raw)}


def extract_primitives(pdf_path, page_number, bbox, output):
    from .runtime_contract import require_environment
    require_environment()
    pdf_path = Path(pdf_path).resolve(strict=True)
    output = Path(output)
    with TemporaryDirectory() as temp:
        extracted = normalize_report(extract_pdf(pdf_path, page_number, bbox, Path(temp)))
        shutil.copyfile(Path(temp) / "original.png", output / "original.png")
        shutil.copytree(Path(temp) / "pdf_images", output / "pdf_images")
    frame = extracted["figure"]["normalization"]
    coordinate_space = extracted["coordinate_space"]
    raw = inventory(pdf_path, page_number, coordinate_space["pdf_to_unrotated_matrix"],
                    frame["raw_to_figure_matrix"])
    write_json(output / "pdf_operations.json", raw)
    with pymupdf.open(pdf_path) as document:
        page = document[page_number - 1]
        fonts = read_fonts(document, page, output)
        full_paint_log = page.get_bboxlog()
        from .pdf_compositing import recover_missing_stencils
        recover_missing_stencils(extracted,raw,document,page,output)
        paint = [{"paint_order": index, "operation": row[0], "page_bbox": list(row[1])}
                 for index, row in enumerate(full_paint_log)
                 if intersection(row[1], extracted["figure"]["bbox"]) is not None]

    operator_map = align_paint_operations(raw["operations"], full_paint_log)
    forms_by_id = {form["instance_id"]: form for form in raw["forms"]}
    sha = sha256(pdf_path.read_bytes()).hexdigest()
    cut = ",".join(format(value, ".12g") for value in extracted["figure"]["bbox"])
    source_key = sha256(f"{sha}:{page_number}:{cut}".encode()).hexdigest()
    elements = []
    for item in extracted["elements"]:
        element = dict(item)
        key = element.pop("element_id")
        element["primitive_id"] = key.replace("pdf-", "primitive-")
        if element["parent_id"]:
            element["parent_id"] = element["parent_id"].replace("pdf-", "primitive-")
        bounds = element["figure_coordinates"]["bbox"]
        nearby = [form for form in raw["forms"] if form["figure_bbox"] and encloses(form["figure_bbox"], bounds)]
        xrefs = {form["xref"] for form in nearby if form["xref"] is not None}
        # Actual font identity is added below from scoped Tf/text-show evidence.
        font_refs = []
        xrefs.update(font_refs)
        if element.get("xref"):
            xrefs.add(element["xref"])
        orders = [element.get("paint_order")]
        if element.get("raw_drawing", {}).get("type") == "fs":
            orders.append(orders[0]+1)
        linked = [operator_map[order] for order in orders if order in operator_map]
        form_id = linked[0]["form_instance_id"] if linked and len(linked)==len(orders) else None
        lineage = []
        while form_id:
            lineage.append(form_id)
            form_id = forms_by_id[form_id]["parent_id"]
        element["source"].update(
            form_instance_candidates=[form["instance_id"] for form in nearby],
            form_instance_lineage=lineage,
            form_association="aligned_vector_paint_sequence" if linked else "spatial_containment_candidate",
            font_xrefs=font_refs, object_xrefs=sorted(xrefs | {
                forms_by_id[key]["xref"] for key in lineage if forms_by_id[key]["xref"] is not None
            }),
            raw_operator_ids=list(dict.fromkeys(op["operation_id"] for op in linked)) or None,
        )
        signature_keys = ("element_type","bbox","raw_drawing","text_content","origin_point","paint_order",
                          "xref","transform","fill","stroke","font_family","font_size")
        identity = {name:element.get(name) for name in signature_keys}
        element["fingerprint"] = sha256(json.dumps(identity,sort_keys=True).encode()).hexdigest()
        element["restorability"] = element["status"]
        if element["element_type"] in {"text", "span", "character"}:
            element["restorability"] = "partial"
        elements.append(element)
    # MuPDF may alias byte-identical color streams to one xref even when their
    # actual Do resources carry different masks. Keep each invocation's resource.
    with pymupdf.open(pdf_path) as document:
        for element in elements:
            if element['element_type']!='image':continue
            operation=operator_map.get(element.get('paint_order'),{})
            original_xref=operation.get('resource',{}).get('xref')
            if not original_xref:continue
            data=document.extract_image(original_xref)
            if not data or not data.get('image'):raise ValueError('IMAGE_ORIGINAL_RESOURCE_UNAVAILABLE')
            element['source']['renderer_reported_xref']=element.get('xref')
            element['source']['xref']=original_xref
            element['source']['resource_instance_id']=operation['operation_id']
            element['xref']=original_xref
            name=f"pdf_images/xref-{original_xref}.{data['ext']}"
            (output/name).write_bytes(data['image']);element['image_file']=name
            mask=data.get('smask') or 0;element['mask_xref']=mask;element['mask_file']=None
            if mask:
                decoded=document.extract_image(mask)
                if not decoded or not decoded.get('image'):raise ValueError('IMAGE_ORIGINAL_MASK_UNAVAILABLE')
                name=f"pdf_images/xref-{mask}.{decoded['ext']}"
                (output/name).write_bytes(decoded['image']);element['mask_file']=name
    result = {"schema_version": 1, "source": {**extracted["source"], "sha256": sha, "figure_id": source_key},
              "coordinate_space": coordinate_space, "figure": extracted["figure"], "fonts": fonts,
              "artifacts": {"render": "original.png", "operations": "pdf_operations.json",
                            "images": "pdf_images/", "fonts": "pdf_fonts/"},
              "counts": {"operators": raw["counts"], "primitives": len(elements),
                         "groupable_primitives": sum(x["score_eligible"] for x in elements),
                         "by_type": dict(sorted(Counter(x["element_type"] for x in elements).items())),
                         "form_invocations": len(raw["forms"]), "figure_paint_records": len(paint)},
              "forms": raw["forms"], "paint_log": paint, "primitives": elements,
              "limitations": [*extracted["limitations"],
                              "Vector/image operators are linked only when the full operator-type sequence agrees with MuPDF. Spatial Form associations are candidates.",
                              "Fonts are inventoried separately. Form matrices represent stream-level graphics CTM, not reconstructed glyph matrices."],
              "issues": [*extracted["issues"], *raw["issues"]]}
    from .runtime_contract import snapshot
    result["producer_environment"]=snapshot()
    result,raw,table=link_fonts(result,pdf_path)
    write_json(output / "pdf_operations.json",raw)
    write_json(output / "font-linkage-table.json",table)
    write_json(output / "primitives.json", result)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    pdf_arguments(parser)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        with new_output(args.output) as output:
            result = extract_primitives(args.pdf, args.page, args.bbox, output)
        print(result["counts"])
    except (OSError, RuntimeError, ValueError) as exc:
        parser.exit(2, f"{exc}\n")


if __name__ == "__main__":
    main()
