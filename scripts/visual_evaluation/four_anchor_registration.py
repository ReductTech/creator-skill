"""Deterministic four-object matching/selection, independent of RGB residuals.

No truth tables, labels specific to a paper, or old anchor tables are read here.
"""
from collections import Counter
from copy import deepcopy
from hashlib import sha256
from math import dist, hypot
from pathlib import Path
import re

import numpy as np
from PIL import Image

from .automatic_registration import build_candidates, center, least_squares
from .coordinate_normalizer import affine
from .render_assets import rgba_fingerprint


def key(text):
    return re.sub(r"\s+", "", text.lower().replace("×","x").replace("−","-"))


def prepared(report):
    copy=deepcopy(report)
    for e in copy["elements"]:
        if e["element_type"] in {"text","span"}:
            e["text_content"]=key(e.get("text_content",""))
        elif e["element_type"]=="path":
            attrs=dict(e.get("attributes",[]))
            mapped=next((attrs[k] for k in ("data-text","data-original-text","data-source-label")
                         if attrs.get(k)),None)
            if mapped:
                e["element_type"]="span"
                e["text_content"]=key(mapped)
                e["explicit_path_text_mapping"]=True
    return copy


def image_candidates(source,target,folder):
    """Exact decoded image identity only; size never proves a correspondence."""
    a=[];b=[];audit=[]
    for e in source["elements"]:
        if e["element_type"]!="image" or not e["score_eligible"]:continue
        entry={"id":e["element_id"],"bbox":e["bbox"],"figure_bbox":e["figure_coordinates"]["bbox"]}
        try:
            path=Path(folder)/e["image_file"]
            with Image.open(path) as im:
                im=im.convert("RGBA")
                if e.get("mask_file"):
                    with Image.open(Path(folder)/e["mask_file"]) as mask:
                        if mask.size!=im.size:raise ValueError("mask_size_mismatch")
                        im.putalpha(mask.convert("L"))
                entry["hash"]=rgba_fingerprint(*im.size,im.tobytes())
            entry["bytes_hash"]=sha256(path.read_bytes()).hexdigest()
        except (OSError,ValueError,TypeError,KeyError) as ex:
            entry["hash"]=None
            entry["reason"]=str(ex)
        a.append(entry)
    assets=target.get("asset_readiness",{}).get("assets",[])
    for e in target["elements"]:
        if e["element_type"] not in {"img","image"} or not e["score_eligible"]:continue
        attrs=dict(e.get("attributes",[]))
        ref=attrs.get("href") or attrs.get("xlink:href") or attrs.get("src") or ""
        refhash=sha256(ref.encode()).hexdigest()
        matches=[v for v in assets if v.get("reference")==ref or v.get("reference_sha256")==refhash]
        asset=matches[0] if len(matches)==1 else {}
        b.append({"id":e["element_id"],"bbox":e["bbox"],"hash":asset.get("rgba_sha256"),
                  "bytes_hash":asset.get("embedded_bytes_sha256"),"asset_status":asset.get("status")})
    pairs=[]
    for p in a:
        options=[q for q in b if (p.get("hash") and p["hash"]==q.get("hash"))]
        for q in b:
            same=q in options
            unique=same and len(options)==1 and sum(v.get("hash")==p["hash"] for v in a)==1
            status="reliable" if unique else "uncertain" if same else "rejected"
            audit.append({"source_object_id":p["id"],"target_object_id":q["id"],
                          "candidate_status":status,"reason":"unique_decoded_rgba_identity" if unique else
                          "repeated_image_identity" if same else "image_content_not_proven",
                          "source":p,"target":q})
            if same:
                pairs.append({"pair_id":p["id"]+"__"+q["id"],"source_object_id":p["id"],
                    "target_object_id":q["id"],"source_frame_ids":[p["id"]],"target_frame_ids":[q["id"]],
                    "source_label_id":None,"target_label_id":None,"text":"[embedded image]",
                    "source_center_pt":center(p["bbox"]),"source_figure_center_pt":center(p["figure_bbox"]),
                    "target_center_css_px":center(q["bbox"]),"candidate_status":status,
                    "confidence":1.0 if unique else 0.0,"source_type":"image","target_type":"image",
                    "source_bbox_pt":p["figure_bbox"],"target_bbox_css_px":q["bbox"],
                    "evidence":{"decoded_rgba_sha256":p["hash"],"unique_image_identity":unique},
                    "reasons":[audit[-1]["reason"]]})
    return pairs,audit


def discover(source,target,matches,config,folder):
    result=build_candidates(prepared(source),prepared(target),matches,config)
    left={o["object_id"]:o for o in result["source"]["objects"]}
    right={o["object_id"]:o for o in result["target"]["objects"]}
    source_elements={e["element_id"]:e for e in source["elements"]}
    target_elements={e["element_id"]:e for e in target["elements"]}
    pairs=result["pairs"]
    # Globally unique text can stand without inferred column context.
    ca=Counter(o["text_key"] for o in left.values())
    cb=Counter(o["text_key"] for o in right.values())
    existing={(p["source_object_id"],p["target_object_id"]):p for p in pairs}
    for p in left.values():
        if ca[p["text_key"]]!=1 or cb[p["text_key"]]!=1:continue
        q=next(q for q in right.values() if q["text_key"]==p["text_key"])
        shape=min(p["aspect_ratio"],q["aspect_ratio"])/max(p["aspect_ratio"],q["aspect_ratio"])
        if shape<config["pairing"]["min_shape_ratio_similarity"]:continue
        prior=existing.get((p["object_id"],q["object_id"]))
        if prior:
            prior["candidate_status"]="reliable"
            prior["evidence"]["globally_unique_text_and_contained_frame"]=True
        else:
            pairs.append({"pair_id":p["object_id"]+"__"+q["object_id"],
                "source_object_id":p["object_id"],"target_object_id":q["object_id"],
                "source_frame_ids":p["frame_element_ids"],"target_frame_ids":q["frame_element_ids"],
                "source_label_id":p["label_element_id"],"target_label_id":q["label_element_id"],
                "text":p["text"],"source_center_pt":p["raw_center"],"source_figure_center_pt":p["figure_center"],
                "target_center_css_px":q["raw_center"],"candidate_status":"reliable","confidence":shape,
                "evidence":{"globally_unique_text_and_contained_frame":True,"shape_ratio_similarity":shape}})
    for pair in pairs:
        p=left[pair["source_object_id"]];q=right[pair["target_object_id"]]
        pair.update(source_type="labeled_frame",target_type="labeled_frame",
            text=source_elements[p["label_element_id"]].get("text_content",p["text"]),
            target_text=target_elements[q["label_element_id"]].get("text_content",q["text"]),
            source_bbox_pt=p["figure_bbox"],source_page_bbox_pt=p["raw_bbox"],target_bbox_css_px=q["raw_bbox"])
        ev=pair["evidence"];reasons=[]
        unique=ev.get("globally_unique_text_and_contained_frame",False)
        if not unique:
            if not ev["column_context"]["reliable"]:reasons.append("ambiguous_column_context")
            if not ev["occurrence_order_used"]:reasons.append("unequal_repeated_label_counts")
            if ev["neighbor_similarity"]<config["pairing"]["min_neighbor_context_similarity"]:reasons.append("insufficient_neighbor_context")
            if ev["relative_order_difference"]>config["pairing"]["max_relative_order_difference"]:reasons.append("relative_order_conflict")
        if ev["shape_ratio_similarity"]<config["pairing"]["min_shape_ratio_similarity"]:reasons.append("shape_ratio_conflict")
        if reasons:pair["candidate_status"]="uncertain"
        pair["reasons"]=reasons or ["unique_text_and_containment" if unique else "text_containment_sequence_neighbors_and_shape"]
    imgs,image_audit=image_candidates(source,target,folder)
    pairs.extend(imgs)
    for side in ("source_object_id","target_object_id"):
        counts=Counter(p[side] for p in pairs if p["candidate_status"]=="reliable")
        for p in pairs:
            if counts[p[side]]>1:
                p["candidate_status"]="uncertain";p["reasons"].append("competing_one_to_one_pair")
    result["pairs"]=sorted(pairs,key=lambda p:p["pair_id"])
    result["image_candidate_audit"]=image_audit
    result["unmatched_objects"]=[]
    for label,objects,side in (("pdf",left,"source_object_id"),("html",right,"target_object_id")):
        used={p[side] for p in pairs}
        for ident,obj in sorted(objects.items()):
            if ident not in used:
                result["unmatched_objects"].append({"side":label,"object":obj,"status":"rejected",
                                                    "reason":"no_supported_text_context_pair"})
    result["bbox_definition"]="Axis-aligned geometric path rectangle, excluding stroke width. PDF get_drawings rect; HTML SVG getBoundingClientRect (geometric box), both after actual transforms. Images use placement rectangles."
    return result


def normalized(point,bbox):
    return [(point[i]-bbox[i])/(bbox[i+2]-bbox[i]) for i in (0,1)]


def choose_four(candidates,pdf_content_bbox,html_content_bbox,config):
    settings=config["four_selection"];selected=[];reasons=[];choices={}
    reliable=[p for p in candidates["pairs"] if p["candidate_status"]=="reliable"]
    for name,corner in (("TL",(0,0)),("TR",(1,0)),("BL",(0,1)),("BR",(1,1))):
        options=[]
        for p in reliable:
            a=normalized(p["source_figure_center_pt"],pdf_content_bbox)
            b=normalized(p["target_center_css_px"],html_content_bbox)
            # Both images must place the proposed same object in this content quadrant.
            if any(int(v[i]>=.5)!=corner[i] for v in (a,b) for i in (0,1)):continue
            cost=dist(a,corner)+dist(b,corner)
            # Content-proven images have lower priority than a text-confirmed geometric frame.
            rank=(0 if p["source_type"]=="labeled_frame" else 1,round(cost,12),
                  -round(p["confidence"],12),p["pair_id"])
            options.append((rank,p))
        options.sort(key=lambda x:x[0])
        choices[name]=[{"pair_id":p["pair_id"],"rank":list(rank)} for rank,p in options]
        if not options:
            reasons.append("no_reliable_pair_in_"+name);continue
        p=options[0][1];p["selection_quadrant"]=name;p["selection_rank"]=list(options[0][0]);selected.append(p)
    if len(selected)!=4:reasons.append("four_distinct_quadrants_required")
    spread={}
    if len(selected)==4:
        for name,point_field,bbox in (("pdf","source_figure_center_pt",pdf_content_bbox),
                                       ("html","target_center_css_px",html_content_bbox)):
            pts=[normalized(p[point_field],bbox) for p in selected]
            span=[max(p[i] for p in pts)-min(p[i] for p in pts) for i in (0,1)]
            minimum=min(dist(p,q) for i,p in enumerate(pts) for q in pts[i+1:])
            spread[name]={"x_span_fraction":span[0],"y_span_fraction":span[1],"min_normalized_pair_distance":minimum}
            if span[0]<settings["min_x_span_fraction"] or span[1]<settings["min_y_span_fraction"] or minimum<settings["min_pair_distance"]:
                reasons.append("insufficient_"+name+"_spread")
    return selected,reasons,{"ranked_quadrant_choices":choices,"spread":spread,
                             "pdf_content_bbox_pt":pdf_content_bbox,"html_content_bbox_css_px":html_content_bbox}


def register(candidates,pdf_content_bbox,html_content_bbox,config):
    selected,reasons,selection=choose_four(candidates,pdf_content_bbox,html_content_bbox,config)
    matrix=None
    if not reasons:
        try:matrix=least_squares(selected)
        except ValueError as ex:reasons.append(str(ex))
    ids=[p["pair_id"] for p in selected]
    for p in candidates["pairs"]:
        p["selected"]=p["pair_id"] in ids
        p["use_status"]="four_equal_weight_fit" if p["selected"] and matrix else "selected_but_insufficient" if p["selected"] else "reliable_not_selected" if p["candidate_status"]=="reliable" else "not_reliable"
        if matrix:
            mapped=affine(p["target_center_css_px"],matrix)
            p["transformed_target_center_pt"]=mapped
            p["offset_pt"]=[b-a for a,b in zip(p["source_figure_center_pt"],mapped)]
            p["center_distance_pt"]=dist(p["source_figure_center_pt"],mapped)
    errors=[p["center_distance_pt"] for p in selected] if matrix else []
    return {"status":"insufficient_registration_evidence" if reasons else "reliable",
        "status_label":"配准依据不足" if reasons else "四点已配准",
        "matrix":matrix,"scale_pt_per_css_px":matrix[0] if matrix else None,
        "translation_pt":matrix[4:] if matrix else None,"reasons":reasons,
        "selected_pair_ids":ids,"adopted_pair_ids":ids if matrix else [],
        "selection":selection,"four_point_rms_pt":float(np.sqrt(np.mean(np.square(errors)))) if errors else None,
        "four_point_max_residual_pt":max(errors) if errors else None,
        "method":"Exactly four equally weighted geometric centers; positive uniform scale and x/y translation; no outlier removal",
        "pixel_evaluation":None}

