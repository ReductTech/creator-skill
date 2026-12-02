"""Propose editable components from PDF geometry and provenance."""

import argparse
from collections import Counter
from hashlib import sha256
import json
from math import dist, hypot
from pathlib import Path

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.component_extraction"

from .pdf_primitive_extractor import encloses
from ..visual_evaluation.common import intersection, new_output, union_bounds, write_json

TYPES = ("Icon", "Block", "Arrow", "Connection", "Label", "Diagram Group", "Other")
VECTOR_TYPES = {"rect", "line", "curve", "path", "polygon"}


def box(item):
    return item["figure_coordinates"]["bbox"]


def area(bounds):
    return (bounds[2]-bounds[0])*(bounds[3]-bounds[1]) if bounds else 0


def gap(point, bounds):
    return hypot(*(max(bounds[i]-v, v-bounds[i+2], 0) for i,v in enumerate(point)))


def path_role(item):
    contours = item["figure_coordinates"]["paths"]
    if len(contours) != 1:
        return None
    path = contours[0]
    if len(path) < 2:
        return None
    return "closed" if dist(path[0],path[-1]) < 0.05 or item.get("fill") else "open"


def group_components(extraction):
    available = {p["primitive_id"]:p for p in extraction["primitives"] if p["score_eligible"]}
    figure = extraction["figure"]["normalization"]["reference_bbox_pt"]
    fig_area = area(figure)
    components, alternatives, owned = [], [], set()
    vectors = [p for p in available.values() if p["element_type"] in VECTOR_TYPES]
    labels = [p for p in available.values() if p["element_type"]=="span"]
    forms = extraction["forms"]

    def propose(kind, members, evidence, confidence, *, name=None, children=(), status="proposed", exclusive=True):
        direct = sorted({p["primitive_id"] for p in members})
        if exclusive and owned.intersection(direct):
            return None
        all_parts = sorted(set(direct).union(*(c["all_primitive_ids"] for c in children)))
        if not all_parts:
            return None
        bounds = union_bounds(box(available[k]) for k in all_parts)
        if area(bounds) >= 0.88*fig_area:
            return None
        fingerprint = sha256((kind+":"+",".join(all_parts)).encode()).hexdigest()[:16]
        component = {
            "component_id": f"component-{fingerprint}", "component_type":kind,
            "name":name or kind, "primitive_ids":direct, "all_primitive_ids":all_parts,
            "child_ids":[c["component_id"] for c in children], "parent_id":None,
            "component_bbox":bounds, "grouping_confidence":confidence, "grouping_evidence":evidence,
            "source_object_ids":sorted({xref for k in all_parts for xref in available[k]["source"]["object_xrefs"]}),
            "status":status,
        }
        if exclusive:
            components.append(component)
            owned.update(direct)
            for child in children:
                child["parent_id"] = component["component_id"]
        elif not any(c["component_id"]==component["component_id"] for c in alternatives):
            alternatives.append(component)
        return component

    # A closed outline and a fully contained visible label are independent signals.
    closed=[p for p in vectors if path_role(p)=="closed" and 0<area(box(p))<0.75*fig_area]
    blocks=[]
    for frame in sorted(closed,key=lambda p:(area(box(p)),p["primitive_id"])):
        key=frame["primitive_id"]
        if key in owned or area(box(frame))>=0.2*fig_area or min(
                frame["figure_coordinates"]["width"],frame["figure_coordinates"]["height"])<5:
            continue
        if not frame.get("fill") and sum(
                p is not frame and area(box(p))<0.6*area(box(frame)) and encloses(box(frame),box(p),0.5)
                for p in closed)>=2:
            continue
        contained=[p for p in labels if p["primitive_id"] not in owned and encloses(box(frame),box(p),0.6)
                   and area(box(p))>0 and area(box(p))<0.9*area(box(frame))]
        if not contained:
            continue
        outline=[p for p in closed if p["primitive_id"] not in owned and p is not frame
                 and all(abs(a-b)<0.15 for a,b in zip(box(frame),box(p)))
                 and bool(p.get("fill"))!=bool(frame.get("fill"))]
        label=" ".join(p.get("text_content","").strip() for p in contained)
        evidence=["closed_frame","label_inside_frame"]
        if outline:
            evidence.append("coincident_fill_and_outline")
        order=frame.get("paint_order")
        if order is not None and all(p.get("paint_order") is not None and p["paint_order"]>=order for p in contained):
            evidence.append("text_painted_after_frame")
        block=propose("Block",[frame,*outline,*contained],evidence,0.91,name=label or "Block")
        if block:
            blocks.append(block)

    # Shortcut heads can sit on the outside bend, away from both endpoints.
    for curve in vectors:
        if curve["primitive_id"] in owned or curve.get("paint_order") is None:
            continue
        geom=curve["figure_coordinates"]
        w,h=geom["width"],geom["height"]
        if not (18<w<100 and 10<h<120 and w>1.1*h and (
                (curve.get("stroke") and path_role(curve)=="open" and
                 any(op[0]=="c" for op in curve["raw_drawing"]["items"]))
                or len(geom["paths"])>=5)):
            continue
        next_paints=[p for p in vectors if p["primitive_id"] not in owned and p.get("paint_order") is not None
                     and 0 < p["paint_order"]-curve["paint_order"]<=2
                     and max(p["figure_coordinates"]["width"],p["figure_coordinates"]["height"])<=7
                     and p["figure_coordinates"]["center"][0]>geom["x"]+0.8*w
                     and gap(p["figure_coordinates"]["center"],box(curve))<=2]
        if any(p.get("fill") and max(p["figure_coordinates"]["width"],p["figure_coordinates"]["height"])>=3
               for p in next_paints):
            propose("Connection",[curve,*next_paints],
                    ["curved_or_dashed_path","tip_at_outside_bend","consecutive_paint_order"],
                    0.83,name="Residual connection")

    # Pair open shafts with tip contours at an endpoint. A tie remains a hypothesis.
    for shaft in vectors:
        sid=shaft["primitive_id"]
        if sid in owned or path_role(shaft)!="open" or not shaft.get("stroke"):
            continue
        stroke=shaft["figure_coordinates"]["paths"][0]
        span=max(shaft["figure_coordinates"]["width"],shaft["figure_coordinates"]["height"])
        if span<1:
            continue
        direction_of_shaft = ("residual_curve" if any(x[0]=="c" for x in shaft["raw_drawing"]["items"])
                              else "straight_shaft")
        options=[]
        for tip in closed:
            if tip["primitive_id"] in owned or not tip.get("fill"):
                continue
            w,h = tip["figure_coordinates"]["width"],tip["figure_coordinates"]["height"]
            if min(w,h)<0.65 or max(w,h)>min(12,max(6,span*0.85)):
                continue
            if dist(tip["fill"],shaft["stroke"])>0.25:
                continue
            contour=tip["figure_coordinates"]["paths"][0]
            for end,previous in ((stroke[0],stroke[1]),(stroke[-1],stroke[-2])):
                distance=gap(end,box(tip))
                if distance>max(0.8,0.25*max(w,h)):
                    continue
                dx,dy=end[0]-previous[0],end[1]-previous[1]
                length=hypot(dx,dy)
                projections=[((x-end[0])*dx+(y-end[1])*dy)/length for x,y in contour] if length else []
                if not projections or max(projections)<0.22*max(w,h) or min(projections)>max(w,h)*0.85:
                    continue
                order_a,order_b=shaft.get("paint_order"),tip.get("paint_order")
                order_gap=abs(order_a-order_b) if order_a is not None and order_b is not None else 10
                options.append((distance+0.15*min(order_gap,10),tip["primitive_id"],tip))
        options.sort(key=lambda x:x[:2])
        if options:
            first=options[0]
            evidence=["shaft_endpoint_contacts_tip","tip_points_along_shaft","stroke_fill_color_agreement",direction_of_shaft]
            if len(options)>1 and options[1][1]!=first[1] and options[1][0]-first[0]<0.35:
                for _,_,tip in options[:2]:
                    propose("Arrow",[shaft,tip],[*evidence,"competing_tip"],0.5,status="uncertain",exclusive=False)
            else:
                propose("Connection" if direction_of_shaft=="residual_curve" else "Arrow",[shaft,first[2]],
                        evidence,0.85,name="Residual connection" if direction_of_shaft=="residual_curve" else "Arrow")

    # Small Form placements are a provenance cue. Require actual painted members
    # and a corroborating color, overlap, or contour cue before proposing an icon.
    form_groups=[]
    for form in sorted(forms,key=lambda f:(area(f["figure_bbox"]) if f["figure_bbox"] else 0,f["instance_id"])):
        bounds=form["figure_bbox"]
        if not bounds or not 0<area(bounds)<fig_area*0.12:
            continue
        matching=[p for p in available.values() if p["element_type"] in VECTOR_TYPES | {"image"}
                  and p["primitive_id"] not in owned
                  and (p["source"]["form_instance_lineage"][-1:] and
                       form["instance_id"] in p["source"]["form_instance_lineage"] or
                       not p["source"]["form_instance_lineage"] and
                       form["instance_id"] in p["source"]["form_instance_candidates"])]
        if not matching or not any(p["element_type"] in VECTOR_TYPES for p in matching):
            continue
        paints=[p.get("fill") for p in matching if p.get("fill")]
        overlap=any(area(intersection(box(p),box(q)))>0 for i,p in enumerate(matching) for q in matching[:i])
        same_color=len(paints)>1 and any(dist(a,b)<0.05 for i,a in enumerate(paints) for b in paints[:i])
        shape=any(len(p.get("raw_drawing",{}).get("items",[]))>=4 for p in matching)
        exact=all(form["instance_id"] in p["source"]["form_instance_lineage"] for p in matching)
        if not (overlap or same_color or shape):
            continue
        evidence=["native_form_paint_sequence" if exact else "spatial_form_candidate"]
        evidence.extend(name for yes,name in ((overlap,"overlapping_painted_layers"),
                            (same_color,"repeated_fill_style"),(shape,"complex_vector_contour")) if yes)
        if not exact and len(matching)>1:
            propose("Icon",matching,evidence,0.55,status="uncertain",exclusive=False)
            continue
        kind="Diagram Group" if any(p["element_type"]=="image" for p in matching) else "Icon"
        component=propose(kind,matching,evidence,0.84 if exact else 0.63)
        if component:
            form_groups.append(component)

    # A repeated vertical frame pattern, separated at changes in color or labels.
    stage_runs=[]
    for block in sorted(blocks,key=lambda c:(c["component_bbox"][1],c["component_bbox"][0])):
        bounds=block["component_bbox"]
        first=next(p for p in map(available.get,block["primitive_ids"]) if p["element_type"]!="span")
        fill=first.get("fill")
        if not fill or min(fill)>0.97:
            continue
        candidates=[]
        for stage in stage_runs:
            previous, color=stage[-1]
            last=previous["component_bbox"]
            if (abs(bounds[0]-last[0])<1.2 and abs(bounds[2]-last[2])<1.2
                    and -0.4<=bounds[1]-last[3]<=1.45*(last[3]-last[1])
                    and dist(fill,color)<0.05):
                candidates.append(stage)
        if len(candidates)==1:
            candidates[0].append((block,fill))
        else:
            stage_runs.append([(block,fill)])
    for stage in stage_runs:
        if len(stage)<3:
            continue
        children=[block for block,_ in stage]
        bounds=union_bounds(c["component_bbox"] for c in children)
        arrows=[c for c in components if c["component_type"]=="Arrow" and not c["parent_id"]
                and encloses(bounds,c["component_bbox"],0.3)]
        label=children[0]["name"]
        propose("Diagram Group",[],["repeated_aligned_frames","consistent_fill","regular_vertical_gaps"],
                0.78,name=f"Stage · {label}",children=[*children,*arrows])

    for frame in sorted(closed,key=lambda p:(area(box(p)),p["primitive_id"])):
        if frame["primitive_id"] in owned or not frame.get("stroke") or frame.get("fill"):
            continue
        bounds=box(frame)
        if not 0.035*fig_area<area(bounds)<0.75*fig_area:
            continue
        children=[c for c in components if not c["parent_id"] and encloses(bounds,c["component_bbox"],0.5)]
        remaining=[p for p in available.values() if p["primitive_id"] not in owned and p is not frame
                   and encloses(bounds,box(p),0.5)]
        images=[p for p in remaining if p["element_type"]=="image"]
        if len(children)>=2 or (images and (children or len(remaining)>len(images))):
            for image in images:
                child=propose("Other",[image],["embedded_pdf_image"],0.9,name="Embedded image")
                if child:
                    children.append(child)
            remaining=[p for p in remaining if p["primitive_id"] not in owned]
            # Attach bounded contents only within the explicit outline.
            propose("Diagram Group",[frame,*remaining],["enclosing_stroked_outline","contained_diagram_objects"],
                    0.77,children=children)

    for label in labels:
        if label["primitive_id"] not in owned and label.get("text_content","").strip():
            propose("Label",[label],["visible_pdf_text_span"],0.95,name=label["text_content"].strip())

    unassigned=sorted(set(available)-owned)
    return {"schema_version":1,"figure_id":extraction["source"]["figure_id"],"components":components,
            "alternatives":alternatives,"unassigned_primitive_ids":unassigned,
            "counts":{"proposed":len(components),"uncertain_alternatives":len(alternatives),
                      "unassigned":len(unassigned),"by_type":dict(sorted(Counter(c["component_type"] for c in components).items()))}}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primitives",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    extraction=json.loads(args.primitives.read_text(encoding="utf-8"))
    with new_output(args.output) as output:
        result=group_components(extraction)
        write_json(output/"candidates.json",result)
    print(result["counts"])


if __name__=="__main__":
    main()
