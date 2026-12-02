"""Write a standalone coordinate inspector from a completed evaluation."""

import json
from pathlib import Path


def write_inspector(output, source, target, matching):
    def compact(report):
        elements = {}
        for element in report["elements"]:
            if not element["score_eligible"]:
                continue
            converted = element["figure_coordinates"]
            elements[element["element_id"]] = {
                "type": element["element_type"], "label": element.get("text_content") or element.get("dom_id"),
                "raw_bbox": element["bbox"], "local_bbox": element.get("local_bbox"),
                "viewbox_bbox": element.get("viewbox_bbox"), "screen_ctm": element.get("transform"),
                "bbox_pt": converted["bbox"], "center_pt": converted["center"],
                "local_to_figure": converted["svg_local_to_figure_matrix"],
            }
        return {"frame": report["figure"]["normalization"], "elements": elements}

    data = {
        "source": compact(source), "target": compact(target),
        "rows": [{key: row[key] for key in ("match_id", "source_element_ids", "target_element_ids", "status")}
                 for row in matching["matches"]],
    }
    payload = json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    template = Path(__file__).with_name("element_inspector.html").read_text(encoding="utf-8")
    Path(output).write_text(template.replace("__FIGURE_REPORT_JSON__", payload), encoding="utf-8")
