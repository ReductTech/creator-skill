"""Discover labeled frame pairs and fit one robust isotropic transform."""

from collections import defaultdict
from difflib import SequenceMatcher
from itertools import combinations
from math import dist, exp, hypot, log

import numpy as np
from scipy.optimize import linear_sum_assignment

from .coordinate_normalizer import affine
from .element_matcher import comparable_text, pair_candidate


def center(box):
    return [(box[0]+box[2])/2, (box[1]+box[3])/2]


def area(box):
    return max(0,box[2]-box[0])*max(0,box[3]-box[1])


def is_frame(element):
    if element["element_type"] == "rect":
        return True
    if element["element_type"] not in {"path","polygon"}:
        return False
    paths=element.get("local_paths") or element.get("paths") or []
    if len(paths)!=1 or len(paths[0])<4 or dist(paths[0][0],paths[0][-1])>1e-4:
        return False
    points=paths[0]
    x0=min(p[0] for p in points); y0=min(p[1] for p in points)
    x1=max(p[0] for p in points); y1=max(p[1] for p in points)
    tolerance=max(x1-x0,y1-y0)*.001+1e-6
    return all(min(abs(x-x0),abs(x-x1),abs(y-y0),abs(y-y1))<=tolerance for x,y in points)


def frame_objects(report, config):
    frame=report["figure"]["normalization"]
    width,height,diagonal=frame["width"],frame["height"],frame["diagonal"]
    settings=config["objects"]
    tolerance=diagonal*settings["containment_tolerance_fraction_diag"]
    coincident=diagonal*settings["coincident_box_tolerance_fraction_diag"]
    labels=[e for e in report["elements"] if e["score_eligible"] and
            e["element_type"] in {"text","span"} and comparable_text(e.get("text_content",""))]
    shapes=[e for e in report["elements"] if e["score_eligible"] and is_frame(e) and
            0<area(e["figure_coordinates"]["bbox"])<width*height*settings["max_frame_area_fraction"] and
            min(e["figure_coordinates"]["width"],e["figure_coordinates"]["height"])>
            diagonal*settings["min_frame_side_fraction_diag"]]
    groups=[]
    for shape in sorted(shapes,key=lambda e:e["element_id"]):
        box=shape["figure_coordinates"]["bbox"]
        matching=[g for g in groups if max(abs(a-b) for a,b in zip(g[0]["figure_coordinates"]["bbox"],box))<=coincident]
        if len(matching)==1:
            matching[0].append(shape)
        else:
            groups.append([shape])
    objects=[]; discarded=[]
    for group in groups:
        if not any(e.get("stroke") not in (None,"none") for e in group):
            continue
        # Coextensive fill/stroke records represent one frame, keeping every ID.
        shape=next(e for e in group if e.get("stroke") not in (None,"none"))
        b=shape["figure_coordinates"]["bbox"]
        contained=[e for e in labels if all(b[i]-tolerance<=e["figure_coordinates"]["bbox"][i] and
                  e["figure_coordinates"]["bbox"][i+2]<=b[i+2]+tolerance for i in (0,1))]
        if len(contained)!=1:
            discarded.append({"frame_element_ids":[e["element_id"] for e in group],
                              "reason":"frame_label_count","contained_labels":[e["element_id"] for e in contained]})
            continue
        label=contained[0]
        objects.append({
            "object_id":"box-"+min(e["element_id"] for e in group),
            "frame_element_ids":sorted(e["element_id"] for e in group),"label_element_id":label["element_id"],
            "text":label["text_content"],"text_key":comparable_text(label["text_content"]),
            "raw_bbox":shape["bbox"],"raw_center":center(shape["bbox"]),
            "figure_bbox":b,"figure_center":center(b),
            "aspect_ratio":(b[2]-b[0])/(b[3]-b[1]),
        })
    # One text span inside multiple nested frames does not make the outer frame reliable.
    by_label=defaultdict(list)
    for obj in objects:
        by_label[obj["label_element_id"]].append(obj)
    for group in by_label.values():
        if len(group)>1:
            group.sort(key=lambda e:area(e["figure_bbox"]))
            for obj in group[1:]:
                discarded.append({"object_id":obj["object_id"],"reason":"label_has_nested_frames"})
                objects.remove(obj)
    if not objects:
        return {"objects":[],"columns":[],"discarded":discarded}
    median_width=float(np.median([o["figure_bbox"][2]-o["figure_bbox"][0] for o in objects]))
    clusters=[]
    for obj in sorted(objects,key=lambda o:(o["figure_center"][0],o["object_id"])):
        nearest=[c for c in clusters if abs(obj["figure_center"][0]-np.median([o["figure_center"][0] for o in c]))
                 <=settings["column_cluster_width_fraction"]*median_width]
        if len(nearest)==1:
            nearest[0].append(obj)
        else:
            clusters.append([obj])
    clusters.sort(key=lambda c:np.median([o["figure_center"][0] for o in c]))
    used_labels={o["label_element_id"] for o in objects}
    columns=[]
    for index,cluster in enumerate(clusters):
        cluster.sort(key=lambda o:(o["figure_center"][1],o["object_id"]))
        x=float(np.median([o["figure_center"][0] for o in cluster]))
        top=min(o["figure_bbox"][1] for o in cluster)
        possible=[e for e in labels if e["element_id"] not in used_labels and
                  abs(e["figure_coordinates"]["center"][0]-x)<=settings["header_x_distance_in_box_widths"]*median_width and
                  0<top-e["figure_coordinates"]["center"][1]<settings["header_lookback_height_fraction"]*height]
        possible.sort(key=lambda e:(e["figure_coordinates"]["center"][1],e["element_id"]))
        heading=possible[0] if possible else None
        column={"column_id":f"column-{index+1:03d}","rank":index,"center_x":x,
                "heading_text":heading["text_content"] if heading else None,
                "heading_key":comparable_text(heading["text_content"]) if heading else None,
                "heading_element_id":heading["element_id"] if heading else None,
                "object_ids":[o["object_id"] for o in cluster],"sequence":[o["text_key"] for o in cluster]}
        columns.append(column)
        for order,obj in enumerate(cluster):
            obj.update(column_id=column["column_id"],column_rank=index,order_in_column=order,
                       relative_order=order/max(1,len(cluster)-1),
                       neighbor_keys=[o["text_key"] for o in cluster[max(0,order-2):order]+cluster[order+1:order+3]])
    return {"objects":sorted(objects,key=lambda o:o["object_id"]),"columns":columns,"discarded":discarded}


def build_candidates(source, target, matching, config):
    left=frame_objects(source,config); right=frame_objects(target,config)
    a,b=left["columns"],right["columns"]
    settings=config["pairing"]
    scores=np.zeros((len(a),len(b)))
    for i,c in enumerate(a):
        for j,d in enumerate(b):
            sequence=SequenceMatcher(None,c["sequence"],d["sequence"],autojunk=False).ratio()
            heading=1 if c["heading_key"] and c["heading_key"]==d["heading_key"] else (
                .5 if c["heading_key"] is None and d["heading_key"] is None else 0)
            rank=1-abs(i/max(1,len(a)-1)-j/max(1,len(b)-1))
            scores[i,j]=(settings["column_sequence_weight"]*sequence+
                         settings["column_heading_weight"]*heading+settings["column_order_weight"]*rank)
    existing={(m["source_element_id"],m["target_element_id"]):m for m in matching["matches"]
              if m["status"]=="matched" and m["cardinality"]=="1:1"}
    source_elements={e["element_id"]:e for e in source["elements"]}
    target_elements={e["element_id"]:e for e in target["elements"]}
    column_pairs=[]
    if len(a) and len(b):
        for i,j in zip(*linear_sum_assignment(scores,maximize=True)):
            alternatives=[scores[i,k] for k in range(len(b)) if k!=j]
            alternatives.extend(scores[k,j] for k in range(len(a)) if k!=i)
            margin=float(scores[i,j]-max(alternatives,default=0))
            reliable=scores[i,j]>=settings["min_column_score"] and margin>=settings["min_column_margin"]
            column_pairs.append({"source_column":a[i]["column_id"],"target_column":b[j]["column_id"],
                                 "source_heading":a[i]["heading_text"],"target_heading":b[j]["heading_text"],
                                 "score":float(scores[i,j]),"margin":margin,"reliable":bool(reliable)})
    pairs=[]
    for cp in column_pairs:
        aa=[o for o in left["objects"] if o["column_id"]==cp["source_column"]]
        bb=[o for o in right["objects"] if o["column_id"]==cp["target_column"]]
        for text in sorted({o["text_key"] for o in aa}):
            first=sorted([o for o in aa if o["text_key"]==text],key=lambda o:o["order_in_column"])
            second=sorted([o for o in bb if o["text_key"]==text],key=lambda o:o["order_in_column"])
            for occurrence,p in enumerate(first):
                options=second[occurrence:occurrence+1] if len(first)==len(second) else second
                for q in options:
                    context=SequenceMatcher(None,p["neighbor_keys"],q["neighbor_keys"],autojunk=False).ratio()
                    shape=exp(-abs(log(p["aspect_ratio"]/q["aspect_ratio"])))
                    prior=existing.get((p["label_element_id"],q["label_element_id"]))
                    prior_score=pair_candidate(source_elements[p["label_element_id"]],target_elements[q["label_element_id"]])
                    equal_count=len(first)==len(second)
                    reliable=(cp["reliable"] and shape>=settings["min_shape_ratio_similarity"] and
                              abs(p["relative_order"]-q["relative_order"])<=settings["max_relative_order_difference"] and
                              context>=settings["min_neighbor_context_similarity"] and
                              (equal_count or prior is not None))
                    pair_id=p["object_id"]+"__"+q["object_id"]
                    pairs.append({"pair_id":pair_id,"source_object_id":p["object_id"],"target_object_id":q["object_id"],
                        "source_frame_ids":p["frame_element_ids"],"target_frame_ids":q["frame_element_ids"],
                        "source_label_id":p["label_element_id"],"target_label_id":q["label_element_id"],
                        "text":p["text"],"source_center_pt":p["raw_center"],"target_center_css_px":q["raw_center"],
                        "source_figure_center_pt":p["figure_center"],
                        "candidate_status":"reliable" if reliable else "uncertain",
                        "confidence":float(.55*cp["score"]+.2*context+.2*shape+.05*prior_score),
                        "evidence":{"text_exact":True,"labeled_rectangular_frames":True,
                                    "column_context":cp,"source_occurrence":occurrence,"same_label_count_source":len(first),
                                    "same_label_count_target":len(second),"occurrence_order_used":equal_count,
                                    "source_neighbor_labels":p["neighbor_keys"],"target_neighbor_labels":q["neighbor_keys"],
                                    "neighbor_similarity":context,"shape_ratio_similarity":shape,
                                    "relative_order_difference":abs(p["relative_order"]-q["relative_order"]),
                                    "existing_matcher_match_id":prior["match_id"] if prior else None,
                                    "existing_matcher_label_score":prior_score}})
    # Pairs must remain one-to-one after all contextual filters.
    counts_source=defaultdict(int);counts_target=defaultdict(int)
    for pair in pairs:
        if pair["candidate_status"]=="reliable":
            counts_source[pair["source_object_id"]]+=1
            counts_target[pair["target_object_id"]]+=1
    for pair in pairs:
        if counts_source[pair["source_object_id"]]>1 or counts_target[pair["target_object_id"]]>1:
            pair["candidate_status"]="uncertain"
            pair["evidence"]["competing_reliable_pair"]=True
    return {"source":left,"target":right,"column_pairs":column_pairs,
            "pairs":sorted(pairs,key=lambda p:p["pair_id"])}


def select_points(pairs, width, height, config):
    settings=config["selection"];nx,ny=settings["grid"]
    buckets=defaultdict(list)
    for p in pairs:
        if p["candidate_status"]!="reliable":
            continue
        x,y=p["source_figure_center_pt"]
        cell=(min(nx-1,max(0,int(nx*x/width))),min(ny-1,max(0,int(ny*y/height))))
        buckets[cell].append(p)
    selected=[]
    for cell,items in sorted(buckets.items()):
        cx,cy=(cell[0]+.5)*width/nx,(cell[1]+.5)*height/ny
        first=min(items,key=lambda p:(dist(p["source_figure_center_pt"],[cx,cy]),-p["confidence"],p["pair_id"]))
        chosen=[first]
        while len(chosen)<min(settings["max_per_cell"],len(items)):
            remaining=[p for p in items if p not in chosen]
            chosen.append(max(remaining,key=lambda p:(min(dist(p["source_figure_center_pt"],q["source_figure_center_pt"])
                                                           for q in chosen),p["confidence"],p["pair_id"])))
        selected.extend(chosen)
    return sorted(selected[:settings["max_points"]],key=lambda p:p["pair_id"])


def least_squares(pairs):
    H=np.array([p["target_center_css_px"] for p in pairs],dtype=float)
    P=np.array([p["source_figure_center_pt"] for p in pairs],dtype=float)
    a,b=H-H.mean(axis=0),P-P.mean(axis=0)
    energy=float(np.sum(a*a))
    if energy<=1e-12:
        raise ValueError("Selected target centers are coincident")
    scale=float(np.sum(a*b)/energy)
    if scale<=0 or not np.isfinite(scale):
        raise ValueError("The fitted scale is not positive")
    tx,ty=P.mean(axis=0)-scale*H.mean(axis=0)
    return [scale,0.,0.,scale,float(tx),float(ty)]


def residuals(pairs,matrix):
    return np.array([dist(affine(p["target_center_css_px"],matrix),p["source_figure_center_pt"]) for p in pairs])


def estimate_registration(candidates,width,height,config,confirmed_ids=None):
    selected=select_points(candidates["pairs"],width,height,config)
    manual=confirmed_ids is not None
    if manual:
        lookup={p["pair_id"]:p for p in candidates["pairs"]}
        if not isinstance(confirmed_ids,list) or len(confirmed_ids)!=len(set(confirmed_ids)) or any(k not in lookup for k in confirmed_ids):
            raise ValueError("Confirmed pair IDs must be unique known candidates")
        selected=[lookup[k] for k in sorted(confirmed_ids)]
        if len({p["source_object_id"] for p in selected})!=len(selected) or len({p["target_object_id"] for p in selected})!=len(selected):
            raise ValueError("Confirmed pairs must be one-to-one")
    settings=config["ransac"];diagonal=hypot(width,height)
    tolerance=settings["residual_tolerance_fraction_diagonal"]*diagonal
    reasons=[];models=[]
    if len(selected)>=2:
        samples=list(combinations(range(len(selected)),2))
        rng=np.random.default_rng(config["seed"])
        if len(samples)>settings["iterations"]:
            samples=[samples[i] for i in rng.choice(len(samples),settings["iterations"],replace=False)]
        seen=set()
        for indexes in samples:
            try:
                matrix=least_squares([selected[i] for i in indexes])
                inliers=tuple(np.nonzero(residuals(selected,matrix)<=tolerance)[0].tolist())
                for _ in range(4):
                    if len(inliers)<2:break
                    matrix=least_squares([selected[i] for i in inliers])
                    new=tuple(np.nonzero(residuals(selected,matrix)<=tolerance)[0].tolist())
                    if new==inliers:break
                    inliers=new
                if len(inliers)<2 or inliers in seen:continue
                matrix=least_squares([selected[i] for i in inliers])
                if tuple(np.nonzero(residuals(selected,matrix)<=tolerance)[0].tolist())!=inliers:
                    continue
                error=residuals([selected[i] for i in inliers],matrix)
                models.append({"matrix":matrix,"inlier_indexes":list(inliers),"rms_pt":float(np.sqrt(np.mean(error**2)))})
                seen.add(inliers)
            except ValueError:
                continue
    models.sort(key=lambda m:(-len(m["inlier_indexes"]),m["rms_pt"],m["inlier_indexes"]))
    best=models[0] if models else None
    if manual:
        if len(selected)<2:raise ValueError("Manual confirmation needs at least two distinct pairs")
        matrix=least_squares(selected)
        best={"matrix":matrix,"inlier_indexes":list(range(len(selected))),
              "rms_pt":float(np.sqrt(np.mean(residuals(selected,matrix)**2)))}
    if best is None:
        reasons.append("fewer_than_two_usable_pairs")
    support=[selected[i] for i in best["inlier_indexes"]] if best else []
    nx,ny=config["selection"]["grid"]
    cells={(min(nx-1,max(0,int(p["source_figure_center_pt"][0]*nx/width))),
            min(ny-1,max(0,int(p["source_figure_center_pt"][1]*ny/height)))) for p in support}
    xs=[p["source_figure_center_pt"][0] for p in support];ys=[p["source_figure_center_pt"][1] for p in support]
    spread={"x_span_fraction":(max(xs)-min(xs))/width if xs else 0,
            "y_span_fraction":(max(ys)-min(ys))/height if ys else 0,
            "occupied_cells":len(cells),"inlier_fraction":len(support)/len(selected) if selected else 0}
    if not manual:
        if len(support)<settings["min_points"]:reasons.append("insufficient_reliable_inliers")
        if spread["inlier_fraction"]<settings["min_inlier_fraction"]:reasons.append("low_consensus")
        if spread["x_span_fraction"]<settings["min_x_span_fraction"]:reasons.append("narrow_horizontal_support")
        if spread["y_span_fraction"]<settings["min_y_span_fraction"]:reasons.append("narrow_vertical_support")
        if len(cells)<settings["min_occupied_cells"]:reasons.append("poor_spatial_distribution")
    competing=[]
    if best and not manual:
        probes=[[0,0],[width,0],[0,height],[width,height]]
        # Compare in PDF coordinates by inverting the best model at reference corners.
        raw=[[(x-best["matrix"][4])/best["matrix"][0],(y-best["matrix"][5])/best["matrix"][3]] for x,y in probes]
        for other in models[1:]:
            if len(other["inlier_indexes"])<settings["alternative_support_ratio"]*len(support):continue
            displacement=max(dist(affine(p,best["matrix"]),affine(p,other["matrix"])) for p in raw)
            if displacement>settings["distinct_transform_fraction_diagonal"]*diagonal:
                competing.append({**other,"max_displacement_from_best_pt":displacement})
        if competing:reasons.append("multiple_plausible_transforms")
    selected_ids={p["pair_id"] for p in selected}
    adopted={p["pair_id"] for p in support}
    for p in candidates["pairs"]:
        p["selected"]=p["pair_id"] in selected_ids
        p["adopted"]=p["pair_id"] in adopted
        p["use_status"]="adopted" if p["adopted"] else ("ransac_outlier" if p["selected"] else
                       "not_selected" if p["candidate_status"]=="reliable" else "uncertain")
        if best:
            transformed=affine(p["target_center_css_px"],best["matrix"])
            p["transformed_target_center_pt"]=transformed
            p["offset_pt"]=[b-a for a,b in zip(p["source_figure_center_pt"],transformed)]
            p["center_distance_pt"]=dist(p["source_figure_center_pt"],transformed)
    return {"status":"manually_confirmed" if manual else "registration_pending_verification" if reasons else "reliable",
            "matrix":best["matrix"] if best else None,"reasons":reasons,
            "residual_tolerance_pt":tolerance,"selected_pair_ids":sorted(selected_ids),
            "adopted_pair_ids":sorted(adopted),"spread":spread,
            "rms_inlier_distance_pt":best["rms_pt"] if best else None,
            "competing_models":competing,"seed":config["seed"],
            "method":"positive isotropic scale and translation; seeded two-point consensus and least-squares refinement"}
