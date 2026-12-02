"""Run the PDF-only extraction, grouping, and Inspector pipeline."""

if __name__=='__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from scripts.component_extraction.component_cli import main as _checked_main
    raise SystemExit(_checked_main(['extract',*sys.argv[1:]]))


import argparse
from base64 import b64encode
import json
from pathlib import Path

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.component_extraction"

from .component_exporter import encode_path
from .component_grouper import group_components, TYPES
from .pdf_primitive_extractor import extract_primitives
from ..visual_evaluation.common import new_output, pdf_arguments, write_json


def write_inspector(output, extraction, grouping):
    matrix=extraction["figure"]["normalization"]["raw_to_figure_matrix"]
    primitives=[]
    for item in extraction["primitives"]:
        geom=item["figure_coordinates"]
        raw=item.get("raw_drawing")
        try:
            outline=encode_path(raw,matrix) if raw and raw.get("items") else None
        except ValueError:
            outline=None
        primitives.append({
            "id":item["primitive_id"],"kind":item["element_type"],"bbox":geom["bbox"],
            "page_bbox":item["bbox"],"fingerprint":item["fingerprint"],"eligible":item["score_eligible"],
            "paint_order":item.get("paint_order"),"source":item["source"],"outline":outline,
            "raw_drawing":raw, "text":item.get("text_content"),"image_file":item.get("image_file"),
            "style":{key:item.get(key) for key in ("fill","stroke","stroke_width","opacity","fill_opacity",
                                                  "stroke_opacity","font_family","font_size")},
            "restorability":item["restorability"],
        })
    png=b64encode((output/"original.png").read_bytes()).decode()
    payload={"source":extraction["source"],"figure":extraction["figure"],"image":"data:image/png;base64,"+png,
             "primitives":primitives,"grouping":grouping,"types":TYPES}
    template=Path(__file__).with_name("component_inspector.html").read_text(encoding="utf-8")
    script=Path(__file__).with_name("component_inspector.js").read_text(encoding="utf-8")
    document=template.replace("__INSPECTOR_SCRIPT__",script).replace(
        "__FIGURE_DATA__",json.dumps(payload,ensure_ascii=False,separators=(",",":")).replace("<","\\u003c"))
    (output/"component_inspector.html").write_text(document,encoding="utf-8")


def run_extraction(pdf,page,bbox,destination):
    with new_output(destination) as output:
        extraction=extract_primitives(pdf,page,bbox,output)
        candidates=group_components(extraction)
        write_json(output/"candidates.json",candidates)
        write_inspector(output,extraction,candidates)
    return extraction,candidates


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    pdf_arguments(parser)
    parser.add_argument("--output",type=Path,required=True)
    options=parser.parse_args()
    try:
        extraction,candidates=run_extraction(options.pdf,options.page,options.bbox,options.output)
    except (OSError,ValueError,RuntimeError) as exc:
        parser.exit(2,f"{exc}\n")
    print(json.dumps({"primitives":extraction["counts"],"components":candidates["counts"]}))


if __name__=="__main__":
    main()
