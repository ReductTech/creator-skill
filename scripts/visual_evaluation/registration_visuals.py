"""Pixel products and annotated correspondence views for automatic registration."""

import csv
from math import ceil, floor
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw, ImageFont

from .coordinate_normalizer import affine


def font(size):
    for path in ("C:/Windows/Fonts/msyh.ttc","C:/Windows/Fonts/segoeui.ttf",
                 "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf"):
        if Path(path).is_file():
            return ImageFont.truetype(path,size)
    return ImageFont.load_default()


def target_raster(report, path):
    """Crop the selected Figure from a full-document capture with a known pixel origin."""
    dpr=report["coordinate_space"]["device_pixel_ratio"]
    x0,y0,x1,y1=report.get("capture_audit",{}).get("effective_bbox_css_px",report["figure"]["bbox"])
    capture_x,capture_y=report["artifacts"].get("render_origin_document_css_px",[0,0])
    lo=[floor((x0-capture_x)*dpr),floor((y0-capture_y)*dpr)]
    box=(*lo,ceil((x1-capture_x)*dpr),ceil((y1-capture_y)*dpr))
    origin=[capture_x*dpr+lo[0],capture_y*dpr+lo[1]]
    with Image.open(path) as raw:
        image=raw.convert("RGB").crop(box)
    return image,origin,dpr


def paint_on_canvas(image, origin, dpr, matrix, canvas, pixels_per_pt):
    scale=matrix[0]*pixels_per_pt/dpr
    tx,ty=matrix[4:]
    ox,oy,w,h=canvas
    inverse=(1/scale,0,(ox-pixels_per_pt*tx)/scale-origin[0],
             0,1/scale,(oy-pixels_per_pt*ty)/scale-origin[1])
    return image.transform((w,h),Image.Transform.AFFINE,inverse,Image.Resampling.BICUBIC,fillcolor="white"),inverse


def visible_bounds(image):
    nonwhite=np.any(np.asarray(image)<255,axis=2)
    y,x=np.nonzero(nonwhite)
    return [int(x.min()),int(y.min()),int(x.max()+1),int(y.max()+1)] if len(x) else None


def pixel_products(source, target, matrix, folder, config):
    folder=Path(folder);px=config["render"]["pixels_per_pt"]
    pdf=Image.open(folder/"pdf-rendered.png").convert("RGB")
    image,origin,dpr=target_raster(target,folder/"rendered.png")
    bounds=visible_bounds(image)
    w,h=pdf.size
    if bounds:
        css=[[((bounds[0]+origin[0])/dpr),((bounds[1]+origin[1])/dpr)],
             [((bounds[2]+origin[0])/dpr),((bounds[3]+origin[1])/dpr)]]
        corners=[affine(point,matrix) for point in css]
        extent=[px*v for point in corners for v in point]
    else:
        extent=[0,0,w,h]
    ox=floor(min(0,extent[0]-2));oy=floor(min(0,extent[1]-2))
    x1=ceil(max(w,extent[2]+2));y1=ceil(max(h,extent[3]+2))
    canvas=(ox,oy,x1-ox,y1-oy)
    reference=Image.new("RGB",canvas[2:],"white")
    reference.paste(pdf,(-ox,-oy))
    aligned,inverse=paint_on_canvas(image,origin,dpr,matrix,canvas,px)
    a=np.asarray(reference).astype(np.int16);b=np.asarray(aligned).astype(np.int16)
    channels=np.abs(a-b)
    delta=channels.max(axis=2)
    threshold=config["score"]["visible_union_threshold"]
    union=np.any(a<threshold,axis=2)|np.any(b<threshold,axis=2)
    total=int(delta.sum(dtype=np.uint64));count=int(union.sum())
    value=100*(1-total/(255*count)) if count else None
    heat=np.rint(a*(1-delta[...,None]/255)+np.array([255,0,0])*delta[...,None]/255).astype(np.uint8)
    overlay=Image.blend(reference,aligned,.5)
    reference.save(folder/"pdf-score-canvas.png");aligned.save(folder/"html-aligned.png")
    overlay.save(folder/"overlay-unmarked.png");Image.fromarray(heat).save(folder/"heatmap.png")
    Image.fromarray(delta.astype(np.uint8)).save(folder/"difference.png")
    y,x=np.indices(union.shape);x=x+ox;y=y+oy
    inside=(x>=0)&(x<w)&(y>=0)&(y<h)
    regions={}
    for name,region in (("inside_pdf",inside),("outside_pdf",~inside)):
        regions[name]={"canvas_pixels":int(region.sum()),"visible_union_pixels":int(np.sum(union&region)),
                       "max_rgb_total":int(delta[region].sum(dtype=np.uint64)),
                       "three_channel_total":int(channels[region].sum(dtype=np.uint64))}
    return {"score":value,"max_rgb_total":total,"three_channel_total":int(channels.sum(dtype=np.uint64)),
            "visible_union_pixels":count,"mean_max_rgb_on_union":total/count if count else None,
            "canvas_pixels":int(delta.size),"canvas_pdf_pixel_origin":[ox,oy],"canvas_size_pixels":list(canvas[2:]),
            "original_pdf_pixel_bounds":[0,0,w,h],"figure_raster_crop_origin_pixels":origin,
            "pixels_per_pt":px,"capture_dpr":dpr,"inverse_pillow_transform":list(inverse),"regions":regions,
            "formula":config["score"]["formula"]}


def correspondence_image(source, target, candidates, registration, folder, config, pending=False):
    folder=Path(folder);px=config["render"]["pixels_per_pt"]
    if pending:
        pdf=Image.open(folder/"pdf-rendered.png").convert("RGB")
        w,h=pdf.size
        image,origin,dpr=target_raster(target,folder/"rendered.png")
        matrix=target["figure"]["normalization"]["raw_to_figure_matrix"]
        aligned,_=paint_on_canvas(image,origin,dpr,matrix,(0,0,w,h),px)
        base=Image.blend(pdf,aligned,.5)
        canvas_origin=[0,0]
        pairs=candidates["pairs"][:36]
    else:
        base=Image.open(folder/"overlay-unmarked.png").convert("RGB")
        info=registration["pixel_evaluation"]
        canvas_origin=info["canvas_pdf_pixel_origin"]
        matrix=registration["matrix"]
        pairs=[p for p in candidates["pairs"] if p["selected"]]
    caption=84
    canvas=Image.new("RGB",(base.width,base.height+caption),"#edf2f7")
    canvas.paste(base,(0,caption));draw=ImageDraw.Draw(canvas)
    title="Registration pending verification" if pending else "Global automatic registration"
    draw.text((14,8),title,fill="#152b43",font=font(24))
    draw.text((14,43),"Blue: PDF   Orange: HTML   # / dx,dy in PDF pt",fill="#415b74",font=font(16))
    for index,p in enumerate(pairs,1):
        first=p["source_figure_center_pt"]
        second=affine(p["target_center_css_px"],matrix)
        a=(px*first[0]-canvas_origin[0],px*first[1]-canvas_origin[1]+caption)
        b=(px*second[0]-canvas_origin[0],px*second[1]-canvas_origin[1]+caption)
        color="#9a5b10" if p.get("use_status")=="ransac_outlier" or p["candidate_status"]=="uncertain" else "#70849a"
        draw.line((*a,*b),fill=color,width=2)
        draw.line((a[0]-5,a[1],a[0]+5,a[1]),fill="#1465c0",width=2)
        draw.line((a[0],a[1]-5,a[0],a[1]+5),fill="#1465c0",width=2)
        draw.line((b[0]-4,b[1]-4,b[0]+4,b[1]+4),fill="#e57918",width=2)
        draw.line((b[0]-4,b[1]+4,b[0]+4,b[1]-4),fill="#e57918",width=2)
        label=f"#{index} {second[0]-first[0]:+.1f},{second[1]-first[1]:+.1f}"
        x=max(0,min(canvas.width-145,a[0]+8));y=max(caption,min(canvas.height-24,a[1]-23))
        draw.text((x,y),label,fill="#273d56",font=font(14),stroke_width=1,stroke_fill="white")
        p["annotation_number"]=index
    name="candidate-pairs.png" if pending else "overlay-points.png"
    canvas.save(folder/name)


def write_point_table(path,candidates):
    rows=[]
    for p in candidates["pairs"]:
        offset=p.get("offset_pt")
        rows.append({
            "pair_id":p["pair_id"],"text":p["text"],"candidate_status":p["candidate_status"],
            "use_status":p.get("use_status"),"source_frame_ids":" ".join(p["source_frame_ids"]),
            "target_frame_ids":" ".join(p["target_frame_ids"]),
            "source_label_id":p["source_label_id"],"target_label_id":p["target_label_id"],
            "pdf_center_x_pt":p["source_figure_center_pt"][0],"pdf_center_y_pt":p["source_figure_center_pt"][1],
            "html_center_x_css_px":p["target_center_css_px"][0],"html_center_y_css_px":p["target_center_css_px"][1],
            "offset_x_pt":offset[0] if offset else None,"offset_y_pt":offset[1] if offset else None,
            "annotation_number":p.get("annotation_number"),"confidence":p["confidence"],
        })
    with Path(path).open("w",encoding="utf-8-sig",newline="") as stream:
        names=list(rows[0]) if rows else ["pair_id","text","candidate_status","use_status"]
        writer=csv.DictWriter(stream,fieldnames=names);writer.writeheader();writer.writerows(rows)
