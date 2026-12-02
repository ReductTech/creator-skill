"""Export reviewed PDF components as editable standalone SVG."""

if __name__=='__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from scripts.component_extraction.component_cli import main as _checked_main
    raise SystemExit(_checked_main(['export-all',*sys.argv[1:]]))


import argparse
from base64 import b64encode
from collections import defaultdict
from collections.abc import Mapping
import json
from pathlib import Path
import re
from xml.etree import ElementTree as ET

import pymupdf

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.component_extraction"

from .component_grouper import TYPES, VECTOR_TYPES, box
from .font_assets import wrap_cff
from .pdf_font_linkage import link_fonts, resolved_runs, needs_text_linkage
from .pdf_font_mapping import prepare_browser_fonts, digest
from .pdf_image_assets import recover_image
from .pdf_image_sampling import sampling_index,sampling_attributes,sampling_manifest
from .component_placement import make_placement, relocate_placement, build_assembly_plan, PROTOCOL
from .pdf_text_rendering import text_index,rendering_runs,run_transform,character_positions,stroke_method,text_paint_attributes,outline_stroke_attributes,expand_text_viewbox
from .vector_viewport import expand_vector_viewbox
from .pdf_stroke_state import stroke_space,device_matrix
from .pdf_compositing import compositing_index,clipping_scene,install_resources,compositing_parent,render_stencil,public_proof,source_binding
from .pdf_clipping import clipping_index,primitive_clips,apply_clips
from .pdf_path_closure import subpaths,closure_index,attach_closure
from ..visual_evaluation.common import new_output, union_bounds, write_json
from ..visual_evaluation.coordinate_normalizer import affine, compose, map_box

SVG = "http://www.w3.org/2000/svg"
ID_PATTERN = re.compile(r"component-[a-z0-9-]{8,80}\Z")


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def fmt(value):
    return f"{value:.12g}"


def numbers(values):
    return " ".join(map(fmt, values))


def encode_path(drawing, matrix):
    """Preserve each subpath's explicit closure; equal endpoints stay open."""
    output=[]
    def emit(code, points):
        output.append(code + " " + " ".join(numbers(affine(point, matrix)) for point in points))
    for subpath in subpaths(drawing):
        end=None
        for code,*args in subpath['items']:
            if code in {'re','qu'}:
                if code=='re':
                    x0,y0,x1,y1=args[0]
                    points=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]]
                    # D01: retain the verified rectangle winding conversion.
                    if args[1]>0:points.reverse()
                else:
                    ul,ur,ll,lr=args[0];points=[ul,ur,lr,ll]
                emit('M',points[:1])
                for point in points[1:]:emit('L',[point])
            elif code in {'l','c'}:
                begin,*points=args
                if end!=begin:emit('M',[begin])
                emit(code.upper(),points);end=points[-1]
            else:raise ValueError(f"Unsupported vector path record {code!r}")
        if subpath['closed']:output.append('Z')
    return ' '.join(output)


def rgb(values):
    if not values:
        return "none"
    return "rgb(" + ",".join(fmt(v*100)+"%" for v in values[:3]) + ")"


def data_uri(mime, data):
    return "data:"+mime+";base64,"+b64encode(data).decode("ascii")


def resource(root, name):
    path=(root/name).resolve()
    if not path.is_relative_to(root.resolve()):
        raise ValueError(f"Asset leaves extraction directory: {name!r}")
    return path


def validated_review(extraction, review):
    if review.get("schema_version") != 1 or review.get("figure_id") != extraction["source"]["figure_id"]:
        raise ValueError("Review belongs to a different PDF Figure or format")
    primitives={p["primitive_id"]:p for p in extraction["primitives"]}
    entries=review.get("components")
    if not isinstance(entries,list) or any(not isinstance(c,Mapping) for c in entries):
        raise ValueError("Review components must be an array of objects")
    components={}
    owners={}
    for item in entries:
        key=item.get("component_id")
        if not isinstance(key,str) or not ID_PATTERN.fullmatch(key) or key in components:
            raise ValueError(f"Invalid or duplicate component ID: {key!r}")
        if item.get("component_type") not in TYPES or item.get("status") not in {"confirmed","proposed","rejected","uncertain"}:
            raise ValueError(f"Invalid component type or status: {key}")
        if not isinstance(item.get("name"),str) or not isinstance(item.get("primitive_ids"),list):
            raise ValueError(f"Invalid component name or primitive list: {key}")
        if item["status"] == "rejected":
            continue
        ids=item["primitive_ids"]
        for primitive_id in ids:
            if (not isinstance(primitive_id,str) or primitive_id not in primitives
                    or not primitives[primitive_id]["score_eligible"]
                    or review.get("primitive_fingerprints",{}).get(primitive_id) != primitives[primitive_id]["fingerprint"]
                    or primitive_id in owners):
                raise ValueError(f"Unknown, changed, or multiply assigned primitive: {primitive_id!r}")
            owners[primitive_id]=key
        components[key]=item
    children=defaultdict(list)
    for key,item in components.items():
        parent=item.get("parent_id")
        if parent is not None:
            if parent not in components:
                raise ValueError(f"Unknown parent for {key}: {parent}")
            children[parent].append(key)
        lineage={key}
        while parent is not None:
            if parent in lineage:
                raise ValueError(f"Component hierarchy contains a cycle: {key}")
            lineage.add(parent)
            if parent not in components:
                raise ValueError(f"Unknown ancestor for {key}: {parent}")
            parent=components[parent].get("parent_id")
    return primitives,components,children,owners


def export_components(extraction, review, source_root, target, source_pdf=None, *, stroke_device_matrix=None):
    from .runtime_contract import require_environment,require_record
    require_environment();require_record(extraction,source_root)
    if needs_text_linkage(extraction):
        extraction,_,_=link_fonts(extraction,source_pdf)
    stroke_device_matrix=device_matrix(stroke_device_matrix)
    primitives, components, children, owners = validated_review(extraction, review)
    source_root, target=Path(source_root), Path(target)
    composite=compositing_index(extraction,source_root,source_pdf)
    confirmed = [c for c in components.values() if c["status"]=="confirmed"]
    span_ids={pid for c in components.values() if c["status"]=="confirmed" for pid in c["primitive_ids"]}
    browser_fonts,font_recovery=prepare_browser_fonts(extraction,source_root,
        [primitives[pid] for pid in sorted(span_ids) if primitives[pid]["element_type"]=="span" and composite["primitives"].get(pid,{}).get("role")!="soft_mask_dependency"],source_pdf)
    if font_recovery:
        write_json(target/"font-recovery.json",{"schema_version":1,"source":extraction["source"],"fonts":font_recovery})
    target_components=target/"components"
    target_components.mkdir()
    clip_index=clipping_index(extraction,source_pdf,source_root,any(primitives[pid]["element_type"] in ["image","span"] for pid in span_ids),native_scene=clipping_scene(composite))
    text_records=text_index(extraction,source_root,source_pdf,span_ids=span_ids)
    sampling_records=sampling_index(extraction,source_root,source_pdf,primitive_ids=span_ids,figure_to_device=stroke_device_matrix)
    closure_records=closure_index(extraction,source_root,source_pdf)
    drawings={pid:attach_closure(p["raw_drawing"],source_binding(p,composite),closure_records) for pid,p in primitives.items() if p.get("raw_drawing") and p["element_type"] in VECTOR_TYPES}
    page_to_figure=extraction["figure"]["normalization"]["raw_to_figure_matrix"]
    figure_bounds=extraction["figure"]["normalization"]["reference_bbox_pt"]
    glyphs=defaultdict(list)
    for p in primitives.values():
        if p["element_type"]=="character":
            glyphs[p["parent_id"]].append(p)

    def branch(key):
        yield key
        for child in children[key]:
            yield from branch(child)

    library=[]
    wrapped_fonts={}
    type3_glyphs=None
    for component in confirmed:
        key=component["component_id"]
        family=list(branch(key))
        if any(components[k]["status"]!="confirmed" for k in family):
            raise ValueError(f"Confirm or detach every descendant of {key} before export")
        parts=[primitives[p] for k in family for p in components[k]["primitive_ids"]]
        if not parts:
            raise ValueError(f"Component has no drawable primitives: {key}")
        bounds=union_bounds(box(p) for p in parts)
        x,y,x1,y1=bounds
        to_component=[1,0,0,1,-x,-y]
        page_to_component=compose(to_component,page_to_figure)
        native_to_component=compose(page_to_component,extraction["coordinate_space"]["pdf_to_unrotated_matrix"])
        padding=max(0.5,max((p.get("stroke_width") or 0) for p in parts)*1.5)
        size=[x1-x,y1-y]
        viewport=[-padding,-padding,size[0]+2*padding,size[1]+2*padding]
        viewport=expand_vector_viewbox(viewport,[{**p,"raw_drawing":drawings[p["primitive_id"]]} if p["primitive_id"] in drawings else p for p in parts],page_to_component,
            [-x,-y,figure_bounds[2],figure_bounds[3]],page_to_figure=page_to_figure,figure_to_device=stroke_device_matrix)
        viewport=expand_text_viewbox(viewport,parts,text_records,page_to_component,[-x,-y,figure_bounds[2]-x,figure_bounds[3]-y])
        node=ET.Element("svg",{"xmlns":SVG,"viewBox":numbers(viewport),
                               "width":fmt(viewport[2])+"pt","height":fmt(viewport[3])+"pt",
                               "data-component-id":key})
        ET.SubElement(node,"title").text=component["name"]
        ET.SubElement(node,"metadata").text=json.dumps({
            "source":extraction["source"], "components":[components[k] for k in family],
        },ensure_ascii=False)
        defs=ET.SubElement(node,"defs")
        clip=ET.SubElement(defs,"clipPath",id=key+"-figure-clip")
        ET.SubElement(clip,"rect",x=fmt(-x),y=fmt(-y),width=fmt(figure_bounds[2]),height=fmt(figure_bounds[3]))
        group=ET.SubElement(node,"g",{"clip-path":f"url(#{key}-figure-clip)"})
        scope_ids=set()
        notes=set()
        assets={}
        geometry=[]
        font_styles={}
        font_bindings={}
        image_masks={}
        stencil_proofs={}
        composite_runtime=install_resources(defs,key,composite,page_to_component,[-x,-y,figure_bounds[2],figure_bounds[3]],owners,[p["primitive_id"] for p in parts])
        component_clips={}
        def geometry_part(p,converted_path,pen):
            pid=p['primitive_id'];kind=p['element_type'];drawing=drawings.get(pid)
            result={"primitive_id":pid,"element_type":kind,"owner_component_id":owners[pid],
                             "paint_order":p.get('paint_order'),
                             "page_bbox":p["bbox"],"figure_bbox":box(p),
                             "component_bbox":map_box(box(p),lambda point:affine(point,to_component)),
                             "page_drawing":p.get("raw_drawing"),"component_svg_path":encode_path(drawing,page_to_component) if pen else converted_path,
                             "subpath_closure":drawings.get(pid,{}).get("closure_proof"),
                             "stroke_rendering":pen,
                             "figure_geometry":p["figure_coordinates"],"source":p["source"],
                             "restorability":p["restorability"]}
            if pid in composite['primitives']:result['compositing']=composite['primitives'][pid]
            if pid in text_records['primitives']:result['text_rendering']=text_records['primitives'][pid]
            if pid in sampling_records['primitives']:result['image_sampling']=sampling_records['primitives'][pid]
            return result
        def paint_sort(p):
            orders=composite['primitives'].get(p['primitive_id'],{}).get('paint_orders')
            order=min(orders) if orders else p.get('paint_order')
            return (order is None,order or 0,p['primitive_id'])
        for p in sorted(parts,key=paint_sort):
            pid=p["primitive_id"]
            kind=p["element_type"]
            role=composite['primitives'].get(pid)
            if role and role['role']=='soft_mask_dependency':
                converted=encode_path(drawings[pid],page_to_component) if pid in drawings else None
                for name in [p.get('image_file'),p.get('mask_file')]:
                    if name:assets[name]=resource(source_root,name)
                geometry.append(geometry_part(p,converted,None))
                continue
            parent=compositing_parent(group,composite_runtime,role) if role else group
            scopes=[]
            ancestor=p.get("parent_id")
            while ancestor:
                scope=primitives[ancestor]
                if scope["element_type"] in {"clip","group"}:
                    scopes.append(scope)
                ancestor=scope.get("parent_id")
            for scope in reversed(scopes):
                if scope["element_type"]=="group":
                    if not composite["active"]:notes.add("PDF transparency groups and blending are approximated.")
                    continue
                scope_name=key+"-"+scope["primitive_id"]
                if scope_name not in scope_ids:
                    try:
                        d=encode_path(scope["raw_drawing"],page_to_component)
                    except ValueError:
                        notes.add("An unsupported clip path was omitted.")
                        continue
                    cp=ET.SubElement(defs,"clipPath",id=scope_name)
                    ET.SubElement(cp,"path",{"d":d,"clip-rule":"evenodd" if scope["raw_drawing"].get("even_odd") else "nonzero"})
                    scope_ids.add(scope_name)
                parent=ET.SubElement(parent,"g",{"clip-path":f"url(#{scope_name})"})
            clip_ids=primitive_clips(p,clip_index)
            if clip_ids:
                parent=apply_clips(parent,defs,key,clip_ids,clip_index,page_to_component,scope_ids)
                component_clips[pid]=clip_ids
                for font_id in clip_index.get('clip_font_xrefs',[]):
                    font=extraction['fonts'].get(str(font_id),{})
                    if font.get('asset'):assets[font['asset']]=resource(source_root,font['asset'])
            if p["restorability"]=="partial" and kind in {"image","span"}:
                notes.add("PDF text/image occlusion may be incomplete; source clipping is verified." if clip_ids else "PDF text/image clipping and occlusion may be incomplete.")
            style={"id":key+"-"+pid,"data-primitive-id":pid,"data-component-id":owners[pid],
                   "opacity":fmt(p.get("opacity",1))}
            if role:
                state=role['state'];style['opacity']=fmt(state['ca'] if kind in ['image','span'] else 1)
            converted_path=None
            pen=None
            if kind in VECTOR_TYPES:
                drawing=drawings[pid]
                pen=stroke_space(drawing,page_to_component,page_to_figure,stroke_device_matrix) if p.get("stroke") else None
                try:
                    converted_path=encode_path(drawing,pen["path_matrix"] if pen else page_to_component)
                except ValueError as exc:
                    notes.add(str(exc))
                if converted_path:
                    style.update(d=converted_path,fill=rgb(p.get("fill")),stroke=rgb(p.get("stroke")))
                    style["fill-rule"]="evenodd" if drawing.get("even_odd") else "nonzero"
                    for attr in ("fill_opacity","stroke_opacity","stroke_width"):
                        if p.get(attr) is not None:
                            style[attr.replace("_","-")]=fmt(p[attr])
                    caps=drawing.get("lineCap")
                    if caps:
                        style["stroke-linecap"]=("butt","round","square")[int(caps[0])]
                        if len(set(caps))>1:
                            notes.add("Mixed linear cap styles are approximated by the initial cap.")
                    join=drawing.get("lineJoin")
                    if join is not None:
                        style["stroke-linejoin"]=("miter","round","bevel")[min(2,int(join))]
                    dash=re.fullmatch(r"\[([^\]]*)\]\s*(.*)",drawing.get("dashes") or "")
                    if dash and dash[1].strip():
                        style["stroke-dasharray"]=dash[1].strip()
                        style["stroke-dashoffset"]=dash[2].strip() or "0"
                    if role:
                        style['fill-opacity']=fmt(role['state']['ca']);style['stroke-opacity']=fmt(role['state']['CA'])
                    if pen:
                        pen['svg_path']=converted_path
                        style.update(transform="matrix("+numbers(pen['transform'])+")",**{
                            'stroke-width':fmt(pen['width']),'stroke-miterlimit':fmt(pen['miter_limit']),
                            'stroke-linecap':('butt','round','square')[pen['cap']],
                            'stroke-linejoin':('miter','round','bevel')[pen['join']]})
                        style.pop('stroke-dasharray',None);style.pop('stroke-dashoffset',None)
                        if pen['dash']:
                            style['stroke-dasharray']=numbers(pen['dash']);style['stroke-dashoffset']=fmt(pen['dash_phase'])
                        if pen['figure_to_device_matrix'] is not None:
                            style['data-pdf-hairline']='true'
                            style['data-figure-to-device-matrix']=numbers(pen['figure_to_device_matrix'])
                            notes.add('PDF hairline materialized for the declared device-pixel grid; re-export for a different grid.')
                    ET.SubElement(parent,"path",style)
            elif kind=="span":
                origin=affine(p["origin_point"],page_to_component)
                ux,uy=p["figure_coordinates"]["direction"]
                runs=rendering_runs(p,glyphs[pid],text_records)
                has_stroke=any(stroke_method(run) for run in runs)
                if has_stroke:style['opacity']='1'
                if pid in text_records['primitives']:style['data-original-text']=p['text_content']
                wrap_text=len(runs)>1 or any(stroke_method(run)=='original_glyph_outline_stroke' for run in runs)
                if p['source'].get('nonpainting_character_ids'):
                    style.update({'data-original-text':p['text_content'],
                        'data-nonpainting-character-ids':','.join(p['source']['nonpainting_character_ids'])})
                text_parent=parent
                if not runs:
                    marker=ET.SubElement(parent,'g',{**style,'data-text-role':'nonpainting-layout-whitespace'})
                    ET.SubElement(marker,'desc').text=p['text_content']
                if wrap_text:
                    text_parent=ET.SubElement(parent,"g",style)
                for run in runs:
                    text_style=style if not wrap_text else {"data-font-run":str(run['start']),"opacity":"1"}
                    font_id=run["font_xref"]
                    glyph_font_data=None
                    font=extraction["fonts"].get(str(font_id),{})
                    if font.get('format')=='Type3':
                        from .pdf_type3_glyphs import Type3Glyphs
                        if type3_glyphs is None:type3_glyphs=Type3Glyphs(extraction,source_pdf)
                        container=ET.SubElement(text_parent,'g',text_style)
                        container.set('data-original-text',run['text'])
                        container.set('data-text-role','original-type3-charproc-vectors')
                        type3_glyphs.append(container,glyphs[pid][run['start']:run['end']],page_to_component,rgb(p.get('fill')))
                        continue
                    family_name=p["font_family"]
                    if font.get("asset"):
                        font_path=resource(source_root,font["asset"])
                        assets[font["asset"]]=font_path
                        if font["format"] in {"ttf","otf"}:
                            family_name=key+"-font-"+str(font_id)
                            browser=browser_fonts[font_id]
                            glyph_font_data=browser['data']
                            browser_asset=browser["derived_asset"] or font["asset"]
                            if browser["derived_asset"]:assets[browser_asset]=browser["data"]
                            uri=data_uri("font/"+browser["format"],browser["data"])
                            font_styles[family_name]=f"@font-face{{font-family:{family_name};src:url({uri})}}"
                            font_bindings[family_name]={"font_xref":font_id,"source_asset":"assets/"+font["asset"],
                                "browser_asset":"assets/"+browser_asset,"source_font_sha256":digest(font_path.read_bytes()),
                                "browser_font_sha256":digest(browser["data"]),"recovery_status":font_recovery[str(font_id)]["status"]}
                        elif font["format"]=="cff":
                            if font_id not in wrapped_fonts:
                                try:
                                    wrapped_fonts[font_id]=wrap_cff(font_path.read_bytes(),f"PDFEmbedded{font_id}")
                                except (ValueError, TypeError, AttributeError, IndexError, KeyError, OverflowError, AssertionError):
                                    wrapped_fonts[font_id]=None
                            wrapped=wrapped_fonts[font_id]
                            if wrapped and all(ord(char) in wrapped[1] for char in run["text"]):
                                glyph_font_data=wrapped[0]
                                family_name=key+"-font-"+str(font_id)
                                uri=data_uri("font/otf",wrapped[0])
                                font_styles[family_name]=f"@font-face{{font-family:{family_name};src:url({uri})}}"
                            else:
                                notes.add(f"Original font {p['font_family']} is archived. Some glyphs need browser fallback.")
                        else:
                            notes.add(f"Original font {p['font_family']} is archived. Browser text uses a fallback for unsupported font containers.")
                    else:
                        notes.add(f"Font {p['font_family']} could not be embedded.")
                    glyph_transform=run_transform(p,run,page_to_component)
                    text=ET.SubElement(text_parent,"text",{**text_style,"fill":rgb(p.get("fill")),
                        "font-family":family_name+", sans-serif","font-size":fmt(p["font_size"]),
                        "transform":"matrix("+numbers(glyph_transform)+")",
                        "{http://www.w3.org/XML/1998/namespace}space":"preserve"})
                    positions=[]
                    for char in glyphs[pid][run["start"]:run["end"]]:
                        cx,cy=affine(char["origin_point"],page_to_component)
                        dx,dy=cx-origin[0],cy-origin[1]
                        positions.append([dx*ux+dy*uy,-dx*uy+dy*ux])
                    if 'render_frame' in run:positions=character_positions(glyphs[pid][run['start']:run['end']],glyph_transform,page_to_component)
                    if len(positions)==len(run["text"]):
                        text.set("x",numbers(pos[0] for pos in positions))
                        text.set("y",numbers(pos[1] for pos in positions))
                    text.text=run["text"]
                    text.attrib.update(text_paint_attributes(run,rgb,fmt))
                    if stroke_method(run)=='original_glyph_outline_stroke':
                        for attrs in outline_stroke_attributes(p,run,glyphs[pid][run['start']:run['end']],glyph_font_data,page_to_component,page_to_figure,stroke_device_matrix,rgb,fmt):ET.SubElement(text_parent,'path',attrs)
                        notes.add('Nonconformal or hairline text stroke uses original glyph outlines and the original user-space pen; editable text/font sources remain. Regenerate strokes after editing text.')
            elif kind=="image" and role and role['role']=='stencil':
                stencil_proofs[pid]=render_stencil(parent,defs,key,p,style,composite,page_to_component,data_uri)
                if p.get('image_file'):assets[p['image_file']]=resource(source_root,p['image_file'])
            elif kind=="image" and p.get("image_file"):
                asset=resource(source_root,p["image_file"])
                assets[p["image_file"]]=asset
                image_bytes=asset.read_bytes()
                extension=p["image_format"]
                if p.get("mask_file"):
                    mask=resource(source_root,p["mask_file"])
                    assets[p["mask_file"]]=mask
                if p.get('mask_file') or p.get('mask_xref'):
                    image_bytes,extension,proof=recover_image(p,extraction['source'],source_root,source_pdf)
                    image_masks[pid]=proof
                if extension not in {"png","jpeg","jpg","gif","webp"}:
                    try:
                        image_bytes=pymupdf.Pixmap(image_bytes).tobytes("png")
                        extension="png"
                    except (RuntimeError,ValueError,pymupdf.mupdf.FzErrorBase):
                        notes.add(f"Embedded image encoding is not supported by SVG browsers: {extension}")
                image_matrix=compose(page_to_component,p["transform"]) if p.get("transform") else None
                if image_matrix:
                    ET.SubElement(parent,"image",{**style,**sampling_attributes(sampling_records['primitives'].get(pid)),"width":"1","height":"1","preserveAspectRatio":"none",
                        "href":data_uri("image/"+("jpeg" if extension=="jpg" else extension),image_bytes),
                        "transform":"matrix("+numbers(image_matrix)+")"})
                else:
                    notes.add("An embedded image has no recoverable placement matrix.")
            else:
                notes.add(f"Primitive {pid} could not be rendered.")
            geometry.append(geometry_part(p,converted_path,pen))
        if font_styles:
            ET.SubElement(defs,"style").text="\n".join(font_styles.values())
        folder=target_components/key
        folder.mkdir()
        ET.ElementTree(node).write(folder/"component.svg",encoding="utf-8",xml_declaration=True)
        for name, asset in assets.items():
            copied=folder/"assets"/name
            copied.parent.mkdir(parents=True,exist_ok=True)
            copied.write_bytes(asset if isinstance(asset,bytes) else asset.read_bytes())
        if font_bindings:
            used_fonts={str(v["font_xref"]) for v in font_bindings.values()}
            write_json(folder/"font-recovery.json",{"schema_version":1,"source":extraction["source"],
                "fonts":{k:font_recovery[k] for k in sorted(used_fonts)}})
        geometry_record={
            "unit":"pt","figure_bbox":bounds,"component_bbox":[0,0,*size],
            "page_to_figure_matrix":page_to_figure,"figure_to_component_matrix":to_component,
            "page_to_component_matrix":page_to_component,"pdf_user_to_component_matrix":native_to_component,
            "primitives":geometry}
        selected_sampling={p['primitive_id']:sampling_records['primitives'][p['primitive_id']] for p in parts if p['primitive_id'] in sampling_records['primitives']}
        if selected_sampling:geometry_record['image_sampling_device_matrix']=stroke_device_matrix
        if any(text_records['primitives'].get(p['primitive_id'],{}).get('stroke_page_bounds') for p in parts):geometry_record['text_stroke_device_matrix']=stroke_device_matrix
        placement=make_placement(key,geometry_record,(folder/'component.svg').read_bytes(),
            extraction['source'],figure_bounds,component['primitive_ids'])
        geometry_record['placement']=placement
        write_json(folder/'geometry.json',geometry_record)
        manifest={"component_id":key,"name":component["name"],"component_type":component["component_type"],
                  "source":extraction["source"],"figure_bbox":bounds,"component_hierarchy":[components[k] for k in family],
                  "geometry":"geometry.json","svg":"component.svg","assets":sorted("assets/"+p for p in assets),
                  "limitations":sorted(notes),'placement':placement}
        if selected_sampling:
            manifest['image_sampling']=sampling_manifest(sampling_records,set(selected_sampling))
            for pid,record in selected_sampling.items():
                if record['status']=='limited':manifest['limitations'].append('Image sampling limited: '+pid+': '+record['limitation'])
        if composite['active']:
            manifest['compositing']=public_proof(composite,[p['primitive_id'] for p in parts])
            if stencil_proofs:manifest['compositing']['stencils']=stencil_proofs
        selected_text={p['primitive_id']:text_records['primitives'][p['primitive_id']] for p in parts if p['primitive_id'] in text_records['primitives']}
        if selected_text:manifest['text_rendering']={'status':text_records['status'],'source_pdf_sha256':text_records['source_pdf_sha256'],'primitives':selected_text}
        if component_clips:
            manifest['clipping']={k:v for k,v in clip_index.items() if k not in ['paints','clips']}
            manifest['clipping']['primitive_clips']=component_clips
            manifest['clipping']['definitions']={k:clip_index['clips'][k] for ids in component_clips.values() for k in ids}
        if font_bindings:
            manifest.update(font_bindings=font_bindings,font_recovery="font-recovery.json")
        if image_masks:
            manifest['image_masks']=image_masks
        write_json(folder/"manifest.json",manifest)
        library.append({**manifest,'placement':relocate_placement(placement,f'components/{key}/component.svg',f'components/{key}/geometry.json'),**({"font_recovery":f"components/{key}/font-recovery.json"} if font_bindings else {}),"svg":f"components/{key}/component.svg",
                        "manifest":f"components/{key}/manifest.json","geometry":f"components/{key}/geometry.json"})
    plan=build_assembly_plan(extraction,library)
    write_json(target/'assembly-plan.json',plan)
    result={"schema_version":1,"source":extraction["source"],"components":library,
        'placement_protocol':PROTOCOL,'assembly_plan':'assembly-plan.json'}
    if font_recovery:result["font_recovery_report"]="font-recovery.json"
    write_json(target/"library.json",result)
    return result


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--primitives",type=Path,required=True)
    parser.add_argument("--review",type=Path,required=True)
    parser.add_argument("--pdf",type=Path,help="Original PDF if it moved; its SHA-256 must match primitives.json")
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    try:
        with new_output(args.output) as target:
            result=export_components(read_json(args.primitives),read_json(args.review),args.primitives.parent,target,args.pdf)
        print(f"Exported {len(result['components'])} confirmed SVG components")
    except (OSError,RuntimeError,ValueError) as exc:
        parser.exit(2,f"{exc}\n")


if __name__ == "__main__":
    main()
