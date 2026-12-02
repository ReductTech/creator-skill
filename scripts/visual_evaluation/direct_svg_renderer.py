"""Direct registered SVG scoring; explicit legacy root-CSS mode for reproduction."""
from math import ceil,floor
from pathlib import Path
from hashlib import sha256

import numpy as np
from PIL import Image
from playwright.sync_api import sync_playwright

from scripts.media import capture_slides
from .coordinate_normalizer import map_box,affine
from .render_assets import wait_for_assets
from .svg_grid_conversion import svg_final_grid


def file_hash(path):
    return sha256(Path(path).read_bytes()).hexdigest()


def render_registered_svg(target,matrix,folder,config,selector,mode="svg_final_grid"):
    folder=Path(folder);source=Path(target["source"]["file_or_url"]).resolve(strict=True)
    render=config["render"];px=render["pixels_per_pt"];dpr=render["device_scale_factor"]
    reference=Image.open(folder/"pdf-rendered.png").convert("RGB");w,h=reference.size
    failures=[];capture_slides.load_dependencies()
    with sync_playwright() as playwright,capture_slides.launch_browser(playwright) as browser:
        context=browser.new_context(viewport=dict(zip(("width","height"),render["viewport"])),
            device_scale_factor=dpr,reduced_motion="reduce")
        page=context.new_page();page.set_default_timeout(render["timeout_ms"])
        page.on("pageerror",lambda error:failures.append(str(error)))
        page.on("requestfailed",lambda request:failures.append(request.failure))
        page.on("response",lambda response:failures.append("HTTP "+str(response.status)) if response.status>=400 else None)
        page.goto(source.as_uri(),wait_until="load",timeout=render["timeout_ms"])
        ready=wait_for_assets(page,render["timeout_ms"],render.get("max_image_pixels",4000000))
        if ready["status"]!="ready" or failures:raise ValueError("资源加载失败，不评分："+str(failures or ready))
        page.evaluate("()=>window.scrollTo(0,0)")
        root=page.locator(selector)
        if root.count()!=1:raise ValueError("需要唯一Figure容器")
        meta=root.evaluate("""node=>{
          if(node.namespaceURI!=='http://www.w3.org/2000/svg'||node.localName!=='svg')throw Error('新默认模式仅支持HTML中的SVG Figure，HTML容器内容尚未支持');
          const m=node.getScreenCTM(),b=node.getBoundingClientRect();
          return {ctm:[m.a,m.b,m.c,m.d,m.e,m.f],bbox:[b.x,b.y,b.right,b.bottom],overflow:getComputedStyle(node).overflow};
        }""")
        expected=target["figure"].get("svg",{}).get("screen_ctm")
        scroll=target["coordinate_space"].get("scroll",[0,0])
        if expected:
            expected=list(expected);expected[4]+=scroll[0];expected[5]+=scroll[1]
            if max(abs(x-y) for x,y in zip(expected,meta["ctm"]))>.001:
                raise ValueError("提取与评分的SVG实际矩阵不一致，不评分")
        bounds=map_box(meta["bbox"],lambda p:affine(p,matrix))
        # The accepted root is clipped to its original viewport. Include that
        # entire transformed viewport plus AA padding, not only matched objects.
        ox=floor(min(-16,bounds[0]*px-2));oy=floor(min(-16,bounds[1]*px-2))
        x1=ceil(max(w+16,bounds[2]*px+2));y1=ceil(max(h+16,bounds[3]*px+2))
        canvas=(ox,oy,x1-ox,y1-oy)
        cw,ch=ceil(canvas[2]/dpr),ceil(canvas[3]/dpr)
        if cw>render["viewport"][0] or ch>render["viewport"][1]:
            raise ValueError("最终评估框超出当前已验证的CSS视口；请在固定比较配置中扩大视口后重新评估全部输入")
        conversion=None
        if mode=="svg_final_grid":
            conversion=svg_final_grid(page,matrix,meta["ctm"],selector=selector,pixels_per_pt=px,dpr=dpr,canvas=canvas)
        elif mode=="legacy_root_css":
            css=[v*px/dpr for v in matrix];css[4]-=ox/dpr;css[5]-=oy/dpr
            page.evaluate("m=>{document.documentElement.style.transformOrigin='0 0';document.documentElement.style.transform='matrix('+m.join(',')+')'}",css)
            page.evaluate("()=>new Promise(r=>requestAnimationFrame(()=>requestAnimationFrame(r)))")
        else:raise ValueError("Unknown direct rendering mode")
        page.screenshot(path=folder/"direct-render-capture.png",clip={"x":0,"y":0,"width":cw,"height":ch},scale="device")
        with Image.open(folder/"direct-render-capture.png") as im:
            if im.size!=(round(cw*dpr),round(ch*dpr)):raise ValueError("实际设备像素捕获尺寸不符")
            aligned=im.convert("RGB").crop((0,0,canvas[2],canvas[3]))
        version=browser.version;context.close()
    pdf=Image.new("RGB",canvas[2:],"white");pdf.paste(reference,(-ox,-oy))
    a=np.asarray(pdf).astype(np.int16);b=np.asarray(aligned).astype(np.int16)
    channels=np.abs(a-b);delta=channels.max(axis=2)
    union=np.any(a<255,axis=2)|np.any(b<255,axis=2)
    total=int(delta.sum(dtype=np.uint64));count=int(union.sum())
    score=100*(1-total/(255*count)) if count else None
    heat=np.rint(a*(1-delta[...,None]/255)+np.array([255,0,0])*delta[...,None]/255).astype(np.uint8)
    pdf.save(folder/"pdf-score-canvas.png");aligned.save(folder/"html-aligned.png")
    Image.fromarray(heat).save(folder/"heatmap.png")
    Image.fromarray(delta.astype(np.uint8)).save(folder/"difference.png")
    Image.blend(pdf,aligned,.5).save(folder/"overlay-unmarked.png")
    yy,xx=np.indices(union.shape);xx=xx+ox;yy=yy+oy
    inside=(xx>=0)&(xx<w)&(yy>=0)&(yy<h);regions={}
    for name,region in (("inside_pdf",inside),("outside_pdf",~inside)):
        regions[name]={"canvas_pixels":int(region.sum()),"visible_union_pixels":int((union&region).sum()),
            "max_rgb_total":int(delta[region].sum(dtype=np.uint64)),
            "three_channel_total":int(channels[region].sum(dtype=np.uint64))}
    return {"score":score,"max_rgb_total":total,"three_channel_total":int(channels.sum(dtype=np.uint64)),
        "visible_union_pixels":count,"mean_max_rgb_on_union":total/count if count else None,
        "canvas_pixels":int(delta.size),"canvas_pdf_pixel_origin":[ox,oy],"canvas_size_pixels":list(canvas[2:]),
        "original_pdf_pixel_bounds":[0,0,w,h],"pixels_per_pt":px,"capture_dpr":dpr,
        "regions":regions,"formula":config["score"]["formula"],"render_mode":mode,
        "render_scope":"selected SVG only; overlapping external HTML rejected in default mode",
        "assets":ready,"browser":{"engine":"chromium","version":version},"source_ctm":meta["ctm"],
        "svg_conversion":conversion,"post_screenshot_interpolation":False,
        "raw_css_capture":[cw,ch],"raw_device_capture":[round(cw*dpr),round(ch*dpr)],
        "whole_device_pixel_crop":[0,0,canvas[2],canvas[3]],
        "artifacts_sha256":{name:file_hash(folder/name) for name in ("pdf-score-canvas.png","html-aligned.png","heatmap.png")}}

