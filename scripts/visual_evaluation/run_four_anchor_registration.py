"""Four dispersed object correspondences, fixed selection, one equal-weight fit."""
import argparse
from hashlib import sha256
import json
from math import ceil,floor
from pathlib import Path

import numpy as np
import pymupdf
from PIL import Image,ImageDraw
from playwright.sync_api import Error as PlaywrightError

if not __package__:
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    __package__="scripts.visual_evaluation"

from .common import new_output,pdf_arguments,write_json
from .coordinate_normalizer import affine,normalize_pair
from .element_matcher import match_elements
from .four_anchor_registration import discover,register
from .html_extractor import extract_html,html_arguments
from .pdf_extractor import extract_pdf
from .registration_visuals import (correspondence_image,font,pixel_products,target_raster,
                                    visible_bounds,write_point_table)
from .run_auto_registration import file_hash
from .direct_svg_renderer import render_registered_svg

DEFAULT_CONFIG=Path(__file__).with_name("four_anchor_config.json")


def verify_freeze(path):
    if path is None:return
    doc=json.loads(Path(path).read_text(encoding="utf-8"))
    for file,digest in doc["files"].items():
        if file_hash(file)!=digest:raise ValueError("Frozen implementation changed: "+file)


def content_bounds(source,target,folder,config):
    px=config["render"]["pixels_per_pt"]
    with Image.open(folder/"pdf-rendered.png") as im:a=visible_bounds(im.convert("RGB"))
    im,origin,dpr=target_raster(target,folder/"rendered.png")
    b=visible_bounds(im)
    if not a or not b:raise ValueError("Empty visible content")
    return [v/px for v in a],[(b[i]+origin[i%2])/dpr for i in range(4)]


def audit_capture(target,folder):
    audit=target["capture_audit"]
    requested=audit["requested_bbox_css_px"]
    dpr=target["coordinate_space"]["device_pixel_ratio"]
    with Image.open(folder/"rendered.png") as im:w,h=im.size
    capture_origin=target["artifacts"].get("render_origin_document_css_px",[0,0])
    doc=[capture_origin[0],capture_origin[1],capture_origin[0]+w/dpr,capture_origin[1]+h/dpr]
    effective=[max(doc[0],requested[0]),max(doc[1],requested[1]),
               min(doc[2],requested[2]),min(doc[3],requested[3])]
    audit.update(capture_bbox_css_px=doc,effective_bbox_css_px=effective)
    # Negative geometry cannot appear in a full-document screenshot. Padding alone is harmless.
    lost=[]
    for e in target["elements"]:
        if not e["score_eligible"]:continue
        b=e.get("visible_bbox") or e["bbox"]
        if any(b[i]<doc[i]-.05 or b[i+2]>doc[i+2]+.05 for i in (0,1)):
            lost.append(e["element_id"])
    audit["uncaptured_geometry_ids"]=lost
    return (["uncaptured_visible_geometry"] if lost else [])+audit["risks"]


def visuals(source,target,candidates,result,folder,config):
    pending=result["pixel_evaluation"] is None
    correspondence_image(source,target,candidates,result,folder,config,pending=pending)
    if pending:return
    px=config["render"]["pixels_per_pt"];info=result["pixel_evaluation"];ox,oy=info["canvas_pdf_pixel_origin"]
    a=Image.open(folder/"pdf-score-canvas.png").convert("RGB")
    b=Image.open(folder/"html-aligned.png").convert("RGB")
    heat=Image.open(folder/"heatmap.png").convert("RGB")
    w,h=a.size
    trip=Image.new("RGB",(w*3,h+60),"white");d=ImageDraw.Draw(trip)
    for i,(name,im) in enumerate((("Original PDF",a),("HTML aligned",b),("RGB difference",heat))):
        trip.paste(im,(i*w,60));d.text((i*w+12,10),name,fill="black",font=font(26))
    trip.save(folder/"comparison.png")
    annotated=[]
    for im,label,color,field in ((a,"PDF","#1465c0","source_figure_center_pt"),
            (b,"HTML","#e57918","transformed_target_center_pt")):
        copy=im.copy();draw=ImageDraw.Draw(copy)
        for n,p in enumerate([p for p in candidates["pairs"] if p["selected"]],1):
            x,y=p[field];x=x*px-ox;y=y*px-oy
            draw.line((x-10,y,x+10,y),fill=color,width=3);draw.line((x,y-10,x,y+10),fill=color,width=3)
            draw.text((x+12,y-28),str(n),fill=color,font=font(24),stroke_width=1,stroke_fill="white")
        annotated.append(copy);copy.save(folder/(label.lower()+"-four-points.png"))
    paired=Image.new("RGB",(w*2,h),"white");paired.paste(annotated[0],(0,0));paired.paste(annotated[1],(w,0))
    paired.save(folder/"numbered-pairs.png")
    for n,p in enumerate([p for p in candidates["pairs"] if p["selected"]],1):
        sa=p["source_bbox_pt"];tb=p["target_bbox_css_px"]
        x0,y0=affine(tb[:2],result["matrix"]);x1,y1=affine(tb[2:],result["matrix"])
        box=[floor(px*min(sa[0],x0)-ox-20),floor(px*min(sa[1],y0)-oy-20),
             ceil(px*max(sa[2],x1)-ox+20),ceil(px*max(sa[3],y1)-oy+20)]
        cropa=annotated[0].crop(box);cropb=annotated[1].crop(box)
        local=Image.new("RGB",(cropa.width*2,cropa.height+45),"white")
        local.paste(cropa,(0,45));local.paste(cropb,(cropa.width,45))
        draw=ImageDraw.Draw(local);draw.text((5,5),f"#{n} PDF / HTML",fill="black",font=font(20))
        local.resize((local.width*2,local.height*2)).save(folder/f"pair-{n}-detail.png")
    write_json(folder/"visuals-manifest.json",{"same_unmarked_pair":["pdf-score-canvas.png","html-aligned.png"],
        "png_sha256":{p.name:file_hash(p) for p in folder.glob("*.png")},
        "canvas_origin_pdf_px":[ox,oy],"annotation_excluded_from_score":True})


def run(pdf,page,bbox,html,output,selector="svg",config_path=DEFAULT_CONFIG,freeze=None,render_mode="svg_final_grid"):
    verify_freeze(freeze)
    config=json.loads(Path(config_path).read_text(encoding="utf-8"))
    if config["score"]["visible_union_threshold"]!=255 or config["score"]["heatmap_display_threshold"]!=0:
        raise ValueError("Fixed scoring/display threshold required")
    pdf=Path(pdf).resolve(strict=True);html=Path(html).resolve(strict=True)
    hashes={str(p):file_hash(p) for p in (pdf,html)};render=config["render"]
    with new_output(output) as folder:
        source=extract_pdf(pdf,page,bbox,folder,require_figure_bbox=True)
        target=extract_html(html,folder,selector=selector,viewport=tuple(render["viewport"]),
            device_scale_factor=render["device_scale_factor"],timeout_ms=render["timeout_ms"],
            full_document_screenshot=True,verify_assets=True,preserve_local_resource_paths=True,
            max_image_pixels=render["max_image_pixels"],audit_figure_capture=True)
        normalize_pair(source,target)
        matches=match_elements(source,target)
        candidates=discover(source,target,matches,config,folder)
        with pymupdf.open(pdf) as doc:
            p=doc[page-1]
            p.get_pixmap(matrix=pymupdf.Matrix(render["pixels_per_pt"],render["pixels_per_pt"]),
                clip=pymupdf.Rect(source["figure"]["display_bbox"]),alpha=False).save(folder/"pdf-rendered.png")
            pdf_meta={"pages":len(doc),"page":page,"rect":list(p.rect),"cropbox":list(p.cropbox),
                      "mediabox":list(p.mediabox),"rotation":p.rotation,"figure":source["figure"]["display_bbox"]}
        capture_reasons=audit_capture(target,folder)
        try:
            a,b=content_bounds(source,target,folder,config)
            result=register(candidates,a,b,config)
        except ValueError as ex:
            result={"status":"insufficient_registration_evidence","status_label":"配准依据不足",
                "matrix":None,"reasons":[str(ex)],"selected_pair_ids":[],"adopted_pair_ids":[],"pixel_evaluation":None}
            for p in candidates["pairs"]:p.update(selected=False,use_status="not_selected")
        result["render_issues"]=target["issues"]
        failures=capture_reasons+["renderer_"+str(i.get("feature")) for i in target["issues"]]
        if target["asset_readiness"]["status"]!="ready":failures.append("assets_not_ready")
        if failures:
            result["status"]="invalid_render";result["status_label"]="渲染无效，未评分";result["reasons"].extend(failures)
        result.update(input_hashes=hashes,input_pdf=pdf_meta,input_html={"path":str(html),"selector":selector,
            "figure":target["figure"],"browser":target["browser"],"assets":target["asset_readiness"],
            "capture":target["capture_audit"]},config=config,config_sha256=file_hash(config_path),
            freeze_manifest=str(freeze) if freeze else None,render_mode=render_mode,
            candidate_count=len(candidates["pairs"]),
            reliable_candidate_count=sum(p["candidate_status"]=="reliable" for p in candidates["pairs"]))
        if result["status"]=="reliable":
            try:
                if render_mode=="legacy_snapshot":
                    result["pixel_evaluation"]=pixel_products(source,target,result["matrix"],folder,config)
                    result["pixel_evaluation"]["render_mode"]=render_mode
                else:
                    result["pixel_evaluation"]=render_registered_svg(target,result["matrix"],folder,config,selector,render_mode)
            except (ValueError,RuntimeError,PlaywrightError) as error:
                result["status"]="invalid_render";result["status_label"]="当前渲染模式不支持该内容，未评分"
                result["reasons"].append(str(error));result["pixel_evaluation"]=None
        visuals(source,target,candidates,result,folder,config)
        write_point_table(folder/"correspondence-points.csv",candidates)
        for name,doc in (("pdf_elements",source),("html_elements",target),("matches",matches),
                         ("registration_candidates",candidates),("registration",result)):
            write_json(folder/(name+".json"),doc)
        selected=[p for p in candidates["pairs"] if p["selected"]]
        write_json(folder/"four-points.json",{"bbox_definition":candidates["bbox_definition"],"points":selected})
        lines=["# Four dispersed anchors","",result["status_label"],"",
               "Selection and equal-weight fit do not consume RGB score or external truth tables.","",
               "See four-points.json, registration_candidates.json, registration.json and correspondence-points.csv.",""]
        (folder/"run-report.md").write_text("\n".join(lines),encoding="utf-8")
        for path,digest in hashes.items():
            if file_hash(path)!=digest:raise ValueError("Source changed during run: "+path)
        verify_freeze(freeze)
    return result


def main():
    p=argparse.ArgumentParser(description=__doc__)
    pdf_arguments(p)
    p.add_argument("--html",required=True,help="Local HTML/SVG; resources retain their original paths")
    p.add_argument("--selector",default="svg",help="Unique actual Figure container")
    p.add_argument("--output",type=Path,required=True);p.add_argument("--config",type=Path,default=DEFAULT_CONFIG)
    p.add_argument("--freeze",type=Path)
    p.add_argument("--render-mode",choices=("svg_final_grid","legacy_root_css","legacy_snapshot"),default="svg_final_grid",
        help="默认SVG最终网格转换；旧HTML根CSS与截图后缩放模式仅用于复现历史记录")
    a=p.parse_args()
    try:r=run(a.pdf,a.page,a.bbox,a.html,a.output,a.selector or "svg",a.config,a.freeze,a.render_mode)
    except (OSError,ValueError,RuntimeError,PlaywrightError) as ex:p.exit(2,str(ex)+"\n")
    print(json.dumps({"output":str(a.output.resolve()),"status":r["status"],"reasons":r["reasons"],
        "matrix":r["matrix"],"selected":r["selected_pair_ids"],"rms":r.get("four_point_rms_pt"),
        "score":r["pixel_evaluation"]["score"] if r["pixel_evaluation"] else None},ensure_ascii=True))


if __name__=="__main__":main()

