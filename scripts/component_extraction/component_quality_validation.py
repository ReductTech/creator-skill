"""Read-only quality audit of previously exported PDF components."""

import argparse
from base64 import b64decode, b64encode
from collections import Counter
from hashlib import sha256
from io import BytesIO
import json
from math import isclose
from pathlib import Path
import re
from xml.etree import ElementTree as ET

import pymupdf
from fontTools.cffLib import CFFFontSet
from fontTools.pens.recordingPen import RecordingPen
from fontTools.ttLib import TTFont
from PIL import Image
from playwright.sync_api import sync_playwright

if not __package__:
    import sys
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
    __package__ = "scripts.component_extraction"

from .component_exporter import VECTOR_TYPES, read_json, resource, validated_review,rgb,fmt
from .pdf_font_mapping import compare_sfnt_geometry, collect_pdf_mapping
from .pdf_image_assets import recover_image
from .component_placement import verify_placement
from .pdf_path_closure import subpaths,closure_index,attach_closure
from .pdf_clipping import clipping_index,audit_clips
from .pdf_compositing import compositing_index,clipping_scene,audit_compositing,source_binding
from .pdf_image_sampling import audit_sampling
from .pdf_text_rendering import text_index,rendering_runs,run_transform,audit_text_geometry,stroke_method,text_paint_attributes,outline_stroke_attributes
from ..media import capture_slides
from ..visual_evaluation.common import intersection, new_output, union_bounds, write_json
from ..visual_evaluation.coordinate_normalizer import affine, compose, map_box
from ..visual_evaluation.pdf_extractor import serial


SVG = "{http://www.w3.org/2000/svg}"
NUMBER = r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?"
EPS = 1e-7


def nums(text):
    return [float(v) for v in re.findall(NUMBER, text)]


def same(a, b):
    return len(a) == len(b) and all(isclose(x, y, abs_tol=EPS, rel_tol=0) for x, y in zip(a, b))


def color(value):
    if value is None or value == "none":
        return []
    if value.startswith("rgb(") and "%" in value:
        return [v/100 for v in nums(value)]
    raise ValueError(f"Unexpected SVG color syntax: {value}")


def raw_commands(drawing):
    commands=[]
    for child in subpaths(drawing):
        previous=None
        for code,*args in child['items']:
            if code=='re':
                left,top,right,bottom=args[0];corners=[(left,top),(right,top),(right,bottom),(left,bottom)]
                if args[1]>0:corners.reverse()
            elif code=='qu':
                ul,ur,ll,lr=args[0];corners=[ul,ur,lr,ll]
            else:
                first,*remaining=args
                if previous!=first:commands.append(('M',[first]))
                commands.append((code.upper(),remaining));previous=remaining[-1];continue
            commands += [('M',corners[:1]),*[('L',[p]) for p in corners[1:]]]
        if child['closed']:commands.append(('Z',[]))
    return commands


def path_agrees(data, drawing, matrix):
    actual = [(match[1], nums(match[2])) for match in re.finditer(r"([MLCZ])([^MLCZ]*)", data or "")]
    expected = [(code, [v for pt in points for v in affine(pt,matrix)])
                for code,points in raw_commands(drawing)]
    return len(actual)==len(expected) and all(
        code==cmd and same(coords,target) for (code,coords),(cmd,target) in zip(actual,expected))


def audit_status(candidates, review, library, extraction, selection=None):
    """Reconcile final review + explicit export selection, never the initial prediction.

    Without selection.json this is the legacy full-confirmed export contract.
    Original candidates are provenance/counts only, not the allowed component IDs.
    """
    _,components,children,_=validated_review(extraction,review)
    proposed = {c["component_id"] for c in candidates["components"]}
    states = {c["component_id"]:c["status"] for c in review["components"]}
    exported = {c["component_id"] for c in library["components"]}
    confirmed = {key for key,status in states.items() if status=="confirmed"}
    if len(exported)!=len(library["components"]):
        raise ValueError("Duplicate exported component ID")
    for field in ("figure_id","sha256","page"):
        if library.get("source",{}).get(field)!=extraction["source"].get(field):
            raise ValueError("Export source differs from final review extraction")

    def branch(key):
        return [key]+[desc for child in children[key] for desc in branch(child)]

    if selection is not None:
        requested=selection.get("requested")
        declared=selection.get("exported")
        if (not isinstance(requested,list) or not requested or any(not isinstance(k,str) for k in requested)
                or len(set(requested))!=len(requested) or not set(requested).issubset(components)):
            raise ValueError("Invalid export selection: unknown, rejected or duplicate requested component")
        expected={k for root in requested for k in branch(root)}
        if (not isinstance(declared,list) or any(not isinstance(k,str) for k in declared)
                or len(set(declared))!=len(declared) or set(declared)!=expected):
            raise ValueError("Export selection must include every selected descendant exactly once")
        if selection.get("original_parent_ids")!={k:components[k].get("parent_id") for k in expected}:
            raise ValueError("Export selection original parents differ from final review")
    else:
        requested=sorted(confirmed)
        expected=set(confirmed)
    for key in expected:
        if any(components[k]["status"]!="confirmed" for k in branch(key)):
            raise ValueError("Selected/exported component has an unconfirmed descendant")
    if exported!=expected:
        raise ValueError(f"Missing or unexpected exported components: missing={sorted(expected-exported)}, unexpected={sorted(exported-expected)}")
    for entry in library["components"]:
        key=entry["component_id"];family=set(branch(key))
        hierarchy=entry.get("component_hierarchy",[])
        if len(hierarchy)!=len(family) or {c.get("component_id") for c in hierarchy}!=family:
            raise ValueError(f"Export hierarchy differs from final review: {key}")
        for row in hierarchy:
            current=components[row["component_id"]]
            parent=current.get("parent_id")
            # Selective export detaches a selected root whose parent was not selected.
            expected_parent=parent if selection is None or parent in expected else None
            if (row.get("primitive_ids")!=current["primitive_ids"] or row.get("parent_id")!=expected_parent
                    or row.get("status")!="confirmed" or row.get("component_type")!=current["component_type"]):
                raise ValueError(f"Export hierarchy/member differs from final review: {row['component_id']}")
    return {key:len(values) for key,values in {
        "candidates": proposed, "review_components":states, "added_review_components":set(states)-proposed,
        "original_candidates_not_in_review":proposed-set(states),
        "confirmed":confirmed, "selected_roots":requested, "exported":exported,
        "confirmed_not_exported":confirmed-exported,
        "rejected":{k for k,v in states.items() if v=="rejected"},
        "awaiting_review":{k for k,v in states.items() if v in {"proposed","uncertain"}},
        "uncertain_alternatives":candidates.get("alternatives",[]),
    }.items()}


def check_export_files(library_root, catalog, review):
    """Require real in-library artifacts and original members, not just catalog claims."""
    components={c["component_id"]:c for c in review["components"] if c["status"]!="rejected"}
    def parts(key):
        return components[key]["primitive_ids"]+[p for c in components.values()
            if c.get("parent_id")==key for p in parts(c["component_id"])]
    for entry in catalog["components"]:
        for field in ("svg","geometry","manifest"):
            name=entry.get(field)
            if not isinstance(name,str) or not resource(library_root,name).is_file():
                raise ValueError(f"Missing export file {field}: {entry['component_id']}")
        if entry.get("font_recovery") and not resource(library_root,entry["font_recovery"]).is_file():
            raise ValueError(f"Missing export font recovery provenance: {entry['component_id']}")
        geometry=read_json(resource(library_root,entry["geometry"]))
        ids=[p["primitive_id"] for p in geometry["primitives"]]
        if len(ids)!=len(set(ids)) or set(ids)!=set(parts(entry["component_id"])):
            raise ValueError(f"Export geometry members differ from final review: {entry['component_id']}")
        manifest=read_json(resource(library_root,entry["manifest"]))
        for field in ("component_id","component_type","source","figure_bbox","component_hierarchy","assets","limitations","font_bindings"):
            if manifest.get(field)!=entry.get(field):
                raise ValueError(f"Export manifest differs from catalog: {entry['component_id']} {field}")
        for asset in entry.get("assets",[]):
            if not resource(resource(library_root,entry["manifest"]).parent,asset).is_file():
                raise ValueError(f"Missing export asset: {entry['component_id']} {asset}")


def sha256_file(path):
    return sha256(path.read_bytes()).hexdigest()


def paint_errors(node, primitive, pen=None):
    wrong = []
    for role in ("fill","stroke"):
        if role=="stroke" and primitive["element_type"]=="span":
            continue
        if not same(color(node.get(role)), primitive.get(role) or []):
            wrong.append(role)
    if not isclose(float(node.get("opacity",1)),primitive.get("opacity",1),abs_tol=EPS):
        wrong.append("opacity")
    if primitive["element_type"]=="span":
        return wrong
    for key in ("stroke_width","stroke_opacity","fill_opacity"):
        expected = pen["width"] if key=="stroke_width" and pen else primitive.get(key)
        if expected is not None and not isclose(float(node.get(key.replace("_","-"), 1)),expected,abs_tol=EPS):
            wrong.append(key)
    raw = primitive["raw_drawing"]
    if pen:
        raw={**raw,'lineCap':[pen['cap']]*3,'lineJoin':pen['join'],
            'dashes':'['+' '.join(map(str,pen['dash']))+'] '+str(pen['dash_phase'])}
        if not isclose(float(node.get('stroke-miterlimit',4)),pen['miter_limit'],abs_tol=EPS):wrong.append('stroke-miterlimit')

    caps = raw.get("lineCap")
    if caps and node.get("stroke-linecap","butt") != ("butt","round","square")[int(caps[0])]:
        wrong.append("stroke-linecap")
    join=raw.get("lineJoin")
    if join is not None and node.get("stroke-linejoin","miter") != ("miter","round","bevel")[min(2,int(join))]:
        wrong.append("stroke-linejoin")
    dash=re.fullmatch(r"\[([^\]]*)\]\s*(.*)",raw.get("dashes") or "")
    if dash and dash[1].strip() and (
            not same(nums(node.get("stroke-dasharray","")),nums(dash[1])) or
            not same(nums(node.get("stroke-dashoffset","0")),nums(dash[2] or "0"))):
        wrong.append("stroke-dasharray or stroke-dashoffset")
    if node.get("fill-rule","nonzero") != ("evenodd" if raw.get("even_odd") else "nonzero"):
        wrong.append("fill-rule")
    return wrong


def clip_checks(root, node, primitive, lookup, matrix, parent):
    applied = set()
    cursor = node
    while cursor in parent:
        cursor = parent[cursor]
        ref = re.fullmatch(r"url\(#(.+)\)",cursor.get("clip-path",""))
        if ref:
            applied.add(ref[1])
    missing = []
    while primitive.get("parent_id"):
        primitive=lookup[primitive["parent_id"]]
        if primitive["element_type"] != "clip":
            continue
        matching = [clip for clip in root.iter(SVG+"clipPath")
                    if clip.get("id","").endswith("-"+primitive["primitive_id"]) and clip.get("id") in applied]
        path = matching[0].find(SVG+"path") if matching else None
        if path is None or not path_agrees(path.get("d"),primitive["raw_drawing"],matrix) or (
                path.get("clip-rule","nonzero") != ("evenodd" if primitive["raw_drawing"].get("even_odd") else "nonzero")):
            missing.append(primitive["primitive_id"])
    return missing


def font_cmaps(root):
    fonts={}
    for style in root.iter(SVG+"style"):
        for alias,data in re.findall(r"font-family:([^;{}]+);src:url\(data:font/[^;]+;base64,([A-Za-z0-9+/=]+)\)",style.text or ""):
            blob=b64decode(data)
            font=TTFont(BytesIO(blob))
            fonts[alias]={"cmap":set(font.getBestCmap() or []), "data":blob, "font":font}
    return fonts


def check_embedded_font(original, format_name, embedded):
    if format_name in ("ttf","otf"):
        if original==embedded["data"]:return "identical_bytes"
        return "identical_outlines_and_metrics" if all(compare_sfnt_geometry(original,embedded["data"]).values()) else "different_glyph_outlines_or_metrics"
    if format_name=="cff" and "CFF " in embedded["font"]:
        native=CFFFontSet()
        native.decompile(BytesIO(original),None)
        left=native[0].CharStrings
        right=embedded["font"]["CFF "].cff[0].CharStrings
        if list(native[0].FontMatrix)!=list(embedded["font"]["CFF "].cff[0].FontMatrix):
            return "different_font_scale"
        if set(left.keys())!=set(right.keys()):
            return "different_glyph_inventory"
        for glyph in left.keys():
            a,b=RecordingPen(),RecordingPen()
            left[glyph].draw(a)
            right[glyph].draw(b)
            if a.value!=b.value or left[glyph].width!=right[glyph].width:
                return "different_glyph_outlines_or_widths"
        return "identical_cff_outlines_and_widths"
    return "unverified_font_encoding"


def audit_component(entry, library, extraction, lookup, children, native, svg_path, geometry_path, pdf_fonts=None, font_cache=None, closure_records=None, clipping_records=None, compositing_records=None, text_records=None):
    geometry=read_json(geometry_path)
    root=ET.parse(svg_path).getroot()
    elements={node.get("data-primitive-id"):node for node in root.iter() if node.get("data-primitive-id")}
    part_ids=[part["primitive_id"] for part in geometry["primitives"]]
    result={k:[] for k in ("coordinate_errors","path_errors","style_errors","text_errors","clip_errors","image_errors","image_mask_errors","placement_errors")}
    if closure_records is None:closure_records=closure_index(extraction,library)
    if compositing_records is None:compositing_records=compositing_index(extraction,library)
    if clipping_records is None:clipping_records=clipping_index(extraction,source_root=library,native_scene=clipping_scene(compositing_records))
    if text_records is None:text_records=text_index(extraction,library,span_ids={p['primitive_id'] for p in geometry['primitives'] if p['element_type']=='span'})
    result['image_errors'].extend(audit_sampling(entry,extraction,geometry,root,library))
    composite_errors=audit_compositing(root,entry,extraction,geometry,compositing_records)
    if composite_errors:result['image_mask_errors'].extend(composite_errors)
    placement_status='not_available_in_legacy_export'
    if entry.get('placement'):
        try:
            verify_placement(entry['placement'],svg_path.read_bytes(),geometry)
            placement_status='verified_actual_svg_and_geometry'
        except (ValueError,KeyError,OSError) as error:
            placement_status='failed';result['placement_errors'].append(str(error))
    mask_checks={}
    source_bbox=entry["figure_bbox"]
    figure_matrix=extraction["figure"]["normalization"]["raw_to_figure_matrix"]
    component_matrix=[1,0,0,1,-source_bbox[0],-source_bbox[1]]
    composed=compose(component_matrix,figure_matrix)
    bbox=union_bounds(lookup[key]["figure_coordinates"]["bbox"] for key in part_ids)
    for field,expect in (("figure_to_component_matrix",component_matrix),("page_to_figure_matrix",figure_matrix),
                         ("page_to_component_matrix",composed),("figure_bbox",bbox)):
        if not same(geometry[field],expect):
            result["coordinate_errors"].append(field)
    native_matrix=compose(composed,extraction["coordinate_space"]["pdf_to_unrotated_matrix"])
    if not same(geometry["pdf_user_to_component_matrix"],native_matrix):
        result["coordinate_errors"].append("pdf_user_to_component_matrix")
    if set(part_ids)!=set(elements) or len(part_ids)!=len(elements):
        result["path_errors"].append("SVG primitive IDs do not match geometry entries")
    fonts=font_cmaps(root)
    parent={node:group for group in root.iter() for node in group}
    manifest_errors=[]
    for asset in entry["assets"]:
        component_root=svg_path.parent
        if not (component_root/asset).is_file():
            manifest_errors.append(asset)
    counts=Counter()
    missing_glyphs=set()
    source_fonts={}
    font_audit={}
    font_cache={} if font_cache is None else font_cache
    recovery_path=svg_path.parent/"font-recovery.json"
    recovery=read_json(recovery_path).get("fonts",{}) if recovery_path.is_file() else {}
    for part in geometry["primitives"]:
        key=part["primitive_id"]
        primitive=lookup[key]
        node=elements.get(key)
        kind=primitive["element_type"]
        counts[kind if kind in ("span","image") else "vector"]+=1
        if node is None:
            continue
        page_box=primitive["bbox"]
        expected_figure=map_box(page_box,lambda point:affine(point,figure_matrix))
        expected_local=map_box(page_box,lambda point:affine(point,composed))
        if any(not same(part[field],target) for field,target in (
                ("page_bbox",page_box),("figure_bbox",expected_figure),("component_bbox",expected_local))):
            result["coordinate_errors"].append(key)
        if node.get("data-component-id")!=part["owner_component_id"]:
            result["path_errors"].append(key+" ownership")
        composite_role=compositing_records['primitives'].get(key)
        if composite_role and composite_role['role'] in ['soft_mask_dependency','stencil']:
            continue  # Independently recomputed mask/stencil resources checked above.
        if composite_role:
            state=composite_role['state'];primitive={**primitive,'opacity':state['ca'] if kind in ['image','span'] else 1,'fill_opacity':state['ca'],'stroke_opacity':state['CA']}
        extra_clips=audit_clips(root,node,primitive,clipping_records,composed,entry['component_id'],parent)
        if extra_clips:result['clip_errors'].append([key,extra_clips])
        if kind in VECTOR_TYPES:
            drawn=primitive["raw_drawing"]
            native_drawing=attach_closure(native.get(primitive.get("paint_order"),drawn),source_binding(primitive,compositing_records),closure_records)
            from .pdf_stroke_state import stroke_space
            context=(part.get('stroke_rendering') or {}).get('figure_to_device_matrix')
            pen=stroke_space(native_drawing,composed,figure_matrix,context) if primitive.get('stroke') else None
            path_matrix=pen['path_matrix'] if pen else composed
            if not path_agrees(part.get('component_svg_path'),native_drawing,composed):
                result['path_errors'].append(key+' component-coordinate metadata')
            if not path_agrees(node.get("d"),native_drawing,path_matrix):
                result["path_errors"].append(key)
            if pen:
                if not same(nums(node.get('transform','')),pen['transform']):result['path_errors'].append(key+' pen transform')
                if pen['figure_to_device_matrix'] is not None and not same(nums(node.get('data-figure-to-device-matrix','')),pen['figure_to_device_matrix']):result['path_errors'].append(key+' hairline grid')
            elif node.get('transform'):result['path_errors'].append(key+' unexpected transform')
            wrong=paint_errors(node,primitive,pen)
            if wrong:
                result["style_errors"].append([key,wrong])
            clipping=clip_checks(root,node,primitive,lookup,composed,parent)
            if clipping:
                result["clip_errors"].append([key,clipping])
        elif kind=="span":
            text_record=text_records['primitives'].get(key)
            if text_record and node.tag==SVG+'g':
                glyphs=children.get(key,[]);errors,pairs=audit_text_geometry(node,primitive,glyphs,text_records,composed)
                result['text_errors'].extend(key+' '+v for v in errors)
                expected_strokes=[];expected_order=[]
                for run,text_node in pairs:
                    expected_order.append(('text',str(run['start'])))
                    alias=text_node.get('font-family','').split(',')[0].strip();embedded=fonts.get(alias);font_id=run['font_xref'];record=extraction['fonts'].get(str(font_id),{})
                    asset=record.get('asset');source=svg_path.parent/'assets'/asset if asset else None
                    blob=source.read_bytes() if source and source.is_file() else None
                    preserved=bool(blob is not None and pdf_fonts is not None and pdf_fonts.get(font_id)==blob)
                    fidelity=check_embedded_font(blob,record.get('format'),embedded) if blob and embedded else 'source_font_unavailable'
                    checks=compare_sfnt_geometry(blob,embedded['data']) if blob and embedded and record.get('format') in ['ttf','otf'] else {}
                    mapping=False
                    if embedded:
                        cmap=embedded['font'].getBestCmap() or {};mapping=True
                        for char in glyphs[run['start']:run['end']]:
                            cp=ord(char['text_content']);binding=char['source'].get('font_linkage',{})
                            if cp not in cmap or embedded['font'].getGlyphID(cmap[cp])!=binding.get('glyph_id'):mapping=False
                    binding=entry.get('font_bindings',{}).get(alias);saved=True
                    expected_aliases={name for name,value in entry.get('font_bindings',{}).items() if value['font_xref']==font_id}
                    if expected_aliases and (alias not in expected_aliases or not embedded):result['text_errors'].append(key+' source font binding was replaced')
                    if binding:
                        saved=bool(embedded and resource(svg_path.parent,binding['browser_asset']).read_bytes()==embedded['data'] and binding['font_xref']==font_id and binding['source_font_sha256']==sha256(blob or b'').hexdigest())
                    if embedded and not mapping:result['text_errors'].append(key+' actual font GIDs differ from original trace')
                    font_audit[alias]={'source_font_preserved':preserved,'mapping_source_verified':mapping,'observed_pdf_glyph_ids_verified':mapping,'saved_browser_font_matches_embedded':saved,'glyph_and_metric_checks':checks,'unicode_coverage_complete':mapping,'browser_actual_font':'not_yet_checked','recovery_status':'original_source_affine_text','embedded_asset_fidelity':fidelity}
                    source_fonts[alias]=fidelity
                    paint=text_paint_attributes(run,rgb,fmt)
                    wrong=[k+' differs from source text paint' for k,value in paint.items() if text_node.get(k)!=value] if paint else paint_errors(text_node,{**primitive,'opacity':1})
                    if wrong:result['style_errors'].append([key,wrong])
                    if stroke_method(run)=='original_glyph_outline_stroke':
                        context=(geometry.get('text_stroke_device_matrix') or [4/3,0,0,4/3,0,0])
                        data=blob if record.get('format') in ['ttf','otf'] else (embedded['data'] if embedded else None)
                        paths=outline_stroke_attributes(primitive,run,glyphs[run['start']:run['end']],data,composed,figure_matrix,context,rgb,fmt)
                        expected_strokes.extend(paths);expected_order.extend(('path',p['data-text-stroke-char']) for p in paths)
                actual_strokes=[n.attrib for n in node if n.get('data-text-stroke-char')]
                if actual_strokes!=expected_strokes:result['text_errors'].append(key+' original glyph stroke geometry/style differs')
                actual_order=[('text',n.get('data-font-run')) if n.tag==SVG+'text' else ('path',n.get('data-text-stroke-char')) for n in node]
                if actual_order!=expected_order:result['text_errors'].append(key+' glyph fill/stroke order differs')
                continue
            if (node.text or "") != primitive.get("text_content") or not isclose(
                    float(node.get("font-size")),primitive["font_size"],abs_tol=EPS):
                result["text_errors"].append(key+" content or font size")
            line=primitive["figure_coordinates"]["direction"]
            expected=[*line,-line[1],line[0],*affine(primitive["origin_point"],composed)]
            if text_record:
                run=rendering_runs(primitive,children.get(key,[]),text_records)[0];expected=run_transform(primitive,run,composed)
            if not same(nums(node.get("transform","")),expected):
                result["text_errors"].append(key+" baseline transform")
            glyphs=children.get(key,[])
            xs,ys=nums(node.get("x","")),nums(node.get("y",""))
            if len(xs)==len(ys)==len(glyphs) and glyphs:
                if any(not same(affine([x,y],expected),affine(glyph["origin_point"],composed))
                       for x,y,glyph in zip(xs,ys,glyphs)):
                    result["text_errors"].append(key+" character origins")
            else:
                result["text_errors"].append(key+" character origins unavailable")
            font=node.get("font-family","").split(",")[0].strip()
            if text_record:
                expected_aliases={name for name,value in entry.get('font_bindings',{}).items() if value['font_xref']==run['font_xref']}
                if expected_aliases and font not in expected_aliases:result['text_errors'].append(key+' source font binding was replaced')
            embedded=fonts.get(font)
            missing_glyphs.update(c for c in node.text or "" if not c.isspace() and ord(c) not in
                                  (embedded["cmap"] if embedded else ()))
            if font not in source_fonts:
                refs=primitive["source"]["font_xrefs"]
                font_record=extraction["fonts"].get(str(refs[0]),{}) if refs else {}
                asset=font_record.get("asset")
                path=svg_path.parent/"assets"/asset if asset else None
                source_fonts[font]=check_embedded_font(path.read_bytes(),font_record["format"],embedded) \
                    if embedded and path and path.is_file() else "source_font_unavailable"
                source_bytes=path.read_bytes() if path and path.is_file() else None
                source_preserved=bool(source_bytes is not None and pdf_fonts is not None and refs and pdf_fonts.get(refs[0])==source_bytes)
                proof=recovery.get(str(refs[0]),{}) if refs else {}
                binding=entry.get("font_bindings",{}).get(font,{})
                browser_asset_matches=True
                if binding:
                    try:
                        browser_file=resource(svg_path.parent,binding['browser_asset'])
                        browser_asset_matches=bool(embedded and browser_file.is_file() and browser_file.read_bytes()==embedded['data']
                            and binding.get('source_asset')=='assets/'+font_record['asset']
                            and binding.get('source_font_sha256')==sha256(source_bytes or b'').hexdigest())
                    except (ValueError,KeyError):browser_asset_matches=False
                checks=compare_sfnt_geometry(source_bytes,embedded["data"]) if source_bytes and embedded and font_record.get("format") in ("ttf","otf") else {}
                map_verified=False
                proof_error=None
                observed_gid_verified=False
                if source_bytes and embedded and refs:
                    try:
                        used_spans={part['primitive_id'] for part in geometry['primitives'] if part['element_type']=='span'
                                    and lookup[part['primitive_id']]['source'].get('font_xrefs')==refs}
                        observed_key=('observed_gids',extraction['source']['sha256'],refs[0],tuple(sorted(used_spans)),sha256(embedded['data']).hexdigest())
                        if observed_key not in font_cache:
                            observed,_=collect_pdf_mapping(extraction,svg_path.parent/'assets',refs[0],used_spans,source_bytes,
                                encoded_cross_check=False,glyph_container=embedded['data'])
                            actual=embedded['font'].getBestCmap() or {}
                            font_cache[observed_key]=all(code in actual and embedded['font'].getGlyphID(actual[code])==gid for code,gid in observed.items())
                        observed_gid_verified=font_cache[observed_key]
                        map_verified=observed_gid_verified and source_fonts[font] in ('identical_bytes','identical_cff_outlines_and_widths')
                    except (ValueError,KeyError,RuntimeError) as e:proof_error=str(e)
                if proof.get("status")=="unicode_mapping_recovered" and source_bytes and embedded:
                    try:
                        cache_key=(extraction["source"]["sha256"],refs[0],sha256(source_bytes).hexdigest(),
                                   sha256(embedded["data"]).hexdigest(),json.dumps(proof,sort_keys=True))
                        if cache_key not in font_cache:
                            used_spans={e["span_primitive_id"] for e in proof["verified_mapping"]["evidence"]}
                            mapping,verified=collect_pdf_mapping(extraction,svg_path.parent/"assets",refs[0],used_spans,source_bytes)
                            reopened=embedded["font"];actual=reopened.getBestCmap() or {}
                            font_cache[cache_key]=(json.dumps(verified,sort_keys=True)==json.dumps(proof["verified_mapping"],sort_keys=True) and
                                all(code in actual and reopened.getGlyphID(actual[code])==gid for code,gid in mapping.items()) and
                                proof["source_font_sha256"]==sha256(source_bytes).hexdigest() and
                                proof["browser_font_sha256"]==sha256(embedded["data"]).hexdigest() and
                                binding.get("browser_font_sha256")==sha256(embedded["data"]).hexdigest())
                        map_verified=font_cache[cache_key] and observed_gid_verified
                    except (ValueError,KeyError,RuntimeError) as e:
                        map_verified=False;proof_error=str(e)
                font_audit[font]={"source_font_preserved":source_preserved,
                    "recovery_status":proof.get("status","legacy_export_without_recovery_record"),
                    "mapping_source_verified":map_verified,"mapping_error":proof_error,
                    "observed_pdf_glyph_ids_verified":observed_gid_verified,
                    "saved_browser_font_matches_embedded":browser_asset_matches,
                    "glyph_and_metric_checks":checks,"embedded_asset_fidelity":source_fonts[font],
                    "unicode_coverage_complete":True,"browser_actual_font":"not_yet_checked"}
            if embedded is None or any(ord(c) not in embedded["cmap"] for c in node.text or ""):
                font_audit[font]["unicode_coverage_complete"]=False
            paint=text_paint_attributes(run,rgb,fmt) if text_record else {}
            wrong=[k+' differs from source text paint' for k,value in paint.items() if node.get(k)!=value] if paint else paint_errors(node,primitive)
            if wrong:
                result["style_errors"].append([key,wrong])
        elif kind=="image":
            href=node.get("href","")
            if not href.startswith("data:image/") or not same(nums(node.get("transform","")),compose(composed,primitive["transform"])):
                result["image_errors"].append(key+" data or image placement")
            expected_asset=svg_path.parent/"assets"/primitive["image_file"]
            masked=bool(primitive.get('mask_xref') or primitive.get('mask_file'))
            errors=result['image_mask_errors'] if masked else result['image_errors']
            try:
                if not href.startswith('data:image/'):
                    raise ValueError('missing embedded image data URI')
                expected_bytes,_,proof=recover_image(primitive,extraction['source'],svg_path.parent/'assets')
                expected=Image.open(BytesIO(expected_bytes)).convert('RGBA')
                embedded=Image.open(BytesIO(b64decode(href.split(',',1)[1],validate=True))).convert('RGBA')
                if expected.size!=embedded.size:
                    errors.append(key+' image/mask dimensions differ')
                elif expected.tobytes()!=embedded.tobytes():
                    if expected.getchannel('A').tobytes()!=embedded.getchannel('A').tobytes():
                        errors.append(key+' SMask missing or Alpha inconsistent with original PDF')
                    if expected.convert('RGB').tobytes()!=embedded.convert('RGB').tobytes():
                        errors.append(key+' RGB channels differ from expected PDF RGBA')
                if masked:
                    mask_checks[key]={**proof,'export_alpha_extrema':list(embedded.getchannel('A').getextrema()),
                        'export_rgba_sha256':sha256(embedded.tobytes()).hexdigest(),
                        'rgba_matches_pdf':expected.size==embedded.size and expected.tobytes()==embedded.tobytes()}
            except (OSError,ValueError,KeyError,RuntimeError) as error:
                errors.append(key+' image/mask recovery failed: '+str(error))
    return {
        **result,'placement_verification':placement_status,"image_mask_checks":mask_checks,"missing_asset_files":manifest_errors,"unmapped_original_glyphs":sorted(missing_glyphs),
        "font_asset_fidelity":source_fonts,"font_audit":font_audit,
        "geometry_fidelity":"mismatch" if result["coordinate_errors"] or result["path_errors"] or result['placement_errors'] else "retained",
        "style_fidelity":"mismatch" if result["style_errors"] or result["clip_errors"] or result["image_errors"] or result['image_mask_errors']
                         else "limited" if entry["limitations"] else "retained",
        "text_fidelity":"not_applicable" if not counts["span"] else
                        "limited" if result["text_errors"] or missing_glyphs or any(
                            not row["source_font_preserved"] or not row["mapping_source_verified"] or not row["unicode_coverage_complete"]
                            or not row["saved_browser_font_matches_embedded"]
                            or not all(row["glyph_and_metric_checks"].values()) for row in font_audit.values())
                        else "static_verified_browser_font_pending",
        "component_id":entry["component_id"],"component_type":entry["component_type"],"name":entry["name"],
        "primitive_count":len(part_ids),"primitive_type_counts":dict(counts),
        "source_pdf":entry["source"]["file"],"source_bbox":source_bbox,
        "export_status":"exported","known_limitations":list(entry["limitations"]),
        "nested_component_count":len(entry["component_hierarchy"])-1,
        "svg_path":str(svg_path),"source_figure":library.name,
    }


BROWSER_PROBE = r"""
async ({original, modified, changedColor, changedText, width, height}) => {
  async function render(xml, w, h) {
    const url=URL.createObjectURL(new Blob([xml],{type:"image/svg+xml"}));
    const image=document.createElement("img");
    image.style.width=w+"px";
    image.style.height=h+"px";
    image.src=url;
    try {
      await image.decode();
      document.querySelector("main").replaceChildren(image);
      const bbox=image.getBoundingClientRect();
      const canvas=document.createElement("canvas");
      canvas.width=Math.ceil(w); canvas.height=Math.ceil(h);
      const ctx=canvas.getContext("2d",{willReadFrequently:true});
      ctx.drawImage(image,0,0,w,h);
      const rgba=ctx.getImageData(0,0,canvas.width,canvas.height).data;
      const visible=[...rgba].some((value,i)=>i%4===3&&value>0);
      return {natural_width:image.naturalWidth,visible,bbox:[bbox.width,bbox.height],
        bytes:rgba,png:canvas.toDataURL("image/png"),width:canvas.width,height:canvas.height};
    } finally {
      URL.revokeObjectURL(url);
    }
  }
  const first=await render(original,width,height);
  const large=await render(original,1.5*width,1.5*height);
  const delta=(a,b)=> {
    let count=0;
    for(let i=0;i<a.length;i+=4) if(a[i]!==b[i]||a[i+1]!==b[i+1]||a[i+2]!==b[i+2]||a[i+3]!==b[i+3]) count++;
    return count;
  };
  const paint=changedColor?await render(modified.color,width,height):null;
  const text=changedText?await render(modified.text,width,height):null;
  const enlarged=large.bbox.every((x,i)=>Math.abs(x-1.5*first.bbox[i])<0.05) && large.visible;
  return {loaded:first.natural_width>0,visible:first.visible,resize:enlarged,
    color_pixels_changed:paint?delta(first.bytes,paint.bytes):null,
    text_pixels_changed:text?delta(first.bytes,text.bytes):null,
    png:first.png,raster_size:[first.width,first.height]};
}
"""


def browser_probe(page, svg_path):
    original=svg_path.read_bytes().decode('utf-8')
    root=ET.fromstring(original)
    _,_,width,height=nums(root.attrib["viewBox"])
    scale=min(4.0,680/max(width,height))
    paint=None
    for node in root.iter():
        if not node.get("data-primitive-id"):
            continue
        if node.tag in (SVG+"path",SVG+"text"):
            for channel in ("stroke","fill"):
                if node.get(channel) not in (None,"none"):
                    paint=(node,channel)
                    break
        if paint:
            break
    modified={}
    if paint:
        node,channel=paint
        value=node.get(channel)
        node.set(channel,"#E32174")
        modified["color"]=ET.tostring(root,encoding="unicode")
        node.set(channel,value)
    text=next((n for n in root.iter(SVG+"text") if n.text and n.text.strip()),None)
    if text is not None:
        value=text.text
        # Replace one glyph at an existing origin to test on-canvas text editing.
        index=next(i for i,c in enumerate(value) if not c.isspace())
        text.text=value[:index]+("X" if value[index]!="X" else "O")+value[index+1:]
        modified["text"]=ET.tostring(root,encoding="unicode")
        alias=text.get("font-family","").split(",")[0]
        coverage=font_cmaps(root).get(alias,{}).get("cmap",set())
        edit_font_covered=ord(text.text[index]) in coverage
    page.set_content("<!doctype html><html><head><title>Component isolation</title></head><body><main></main></body></html>")
    result=page.evaluate(BROWSER_PROBE,{"original":original,"modified":modified,"changedColor":paint is not None,
                                      "changedText":text is not None,"width":width*scale,"height":height*scale})
    png=b64decode(result.pop("png").split(",",1)[1])
    result["color"] = "not_applicable" if paint is None else "passed" if result["color_pixels_changed"] else "no_visible_change"
    result["text"] = "not_applicable" if text is None else "passed" if result["text_pixels_changed"] else "no_visible_change"
    result.update(raster_scale_px_per_pt=scale)
    result["edited_character_covered_by_embedded_font"]=edit_font_covered if text is not None else None
    return result,png


def browser_font_probe(page,svg_path):
    """Inspect actual Chromium font usage; computed font-family alone is not proof."""
    xml=re.sub(r'^\s*<\?xml[^>]*\?>','',svg_path.read_bytes().decode('utf-8'))
    page.set_content('<!doctype html><meta charset="utf-8"><style>body{margin:0;background:white}</style>'+xml)
    page.evaluate('async()=>{document.querySelector("svg").getBoundingClientRect();await document.fonts.ready;}')
    session=page.context.new_cdp_session(page)
    try:
        session.send('DOM.enable');session.send('CSS.enable')
        document=session.send('DOM.getDocument',{'depth':-1})
        nodes=session.send('DOM.querySelectorAll',{'nodeId':document['root']['nodeId'],'selector':'svg text'})['nodeIds']
        descriptions=page.locator('svg text').evaluate_all("nodes=>nodes.map(n=>({primitive_id:n.closest('[data-primitive-id]')?.getAttribute('data-primitive-id'),text:n.textContent||''}))")
        result=[]
        for ordinal,node in enumerate(nodes):
            pairs=session.send('DOM.getAttributes',{'nodeId':node})['attributes'];attrs=dict(zip(pairs[::2],pairs[1::2]))
            owner=descriptions[ordinal]['primitive_id']
            if not owner:continue
            fonts=session.send('CSS.getPlatformFontsForNode',{'nodeId':node})['fonts']
            text=descriptions[ordinal]['text']
            painted=[f for f in fonts if f.get('glyphCount',0)>0]
            result.append({'primitive_id':owner,'font_alias':attrs.get('font-family','').split(',')[0],
                'text':text,'platform_fonts':fonts,'custom_font_used_without_system_fallback':
                (bool(painted) and all(f.get('isCustomFont') for f in painted)) if text.strip() else True})
        return {'status':'verified' if all(x['custom_font_used_without_system_fallback'] for x in result) else 'fallback_detected',
                'evidence_api':'Chromium CSS.getPlatformFontsForNode','text_nodes':result}
    finally:session.detach()


def pdf_reference(pdf_page, extraction, entry, svg, scale, raster_size):
    left,top,w,h=nums(svg.attrib["viewBox"])
    origin=entry["figure_bbox"][:2]
    x,y=extraction["figure"]["display_bbox"][:2]
    world=pymupdf.Rect(x+origin[0]+left,y+origin[1]+top,x+origin[0]+left+w,y+origin[1]+top+h)
    page_box=pdf_page.rect
    pix=pdf_page.get_pixmap(matrix=pymupdf.Matrix(scale,scale),clip=world & page_box,alpha=False)
    image=Image.frombytes("RGB",(pix.width,pix.height),pix.samples)
    canvas=Image.new("RGB",raster_size,"white")
    canvas.paste(image,(round(pix.x-world.x0*scale),round(pix.y-world.y0*scale)))
    return canvas


def audit_library(root, output, visual_ids):
    records, inventories=[],{}
    visual=output/"comparisons"
    visual.mkdir()
    capture_slides.load_dependencies()
    with sync_playwright() as playwright, capture_slides.launch_browser(playwright) as browser:
        page=browser.new_page(offline=True)
        for source in sorted(root.glob("*/primitives.json")):
            sample=source.parent
            extraction=read_json(source)
            candidates=read_json(sample/"candidates.json")
            review=read_json(sample/"component-review.json")
            library=sample/"component-library"
            catalog=read_json(library/"library.json")
            selection_path=library/"selection.json"
            selection=read_json(selection_path) if selection_path.is_file() else None
            if selection is not None:
                if (selection.get("source_review_sha256")!=sha256_file(sample/"component-review.json")
                        or selection.get("source_primitives_sha256")!=sha256_file(source)):
                    raise ValueError("Export selection hashes differ from final review/primitives")
            inventories[sample.name]=audit_status(candidates,review,catalog,extraction,selection)
            check_export_files(library,catalog,review)
            pdf=Path(extraction["source"]["file"])
            if sha256_file(pdf)!=extraction["source"]["sha256"]:
                raise ValueError(f"Original PDF hash changed: {pdf}")
            document=pymupdf.open(pdf)
            try:
                pdf_page=document[extraction["source"]["page"]-1]
                native={d["seqno"]:serial(d) for d in pdf_page.get_drawings(extended=True) if "seqno" in d}
                lookup={p["primitive_id"]:p for p in extraction["primitives"]}
                children={}
                source_fonts={int(k):document.extract_font(int(k))[3] for k in extraction['fonts']}
                font_cache={}
                closure_records=closure_index(extraction,sample,pdf)
                compositing_records=compositing_index(extraction,sample,pdf)
                clipping_records=clipping_index(extraction,pdf,sample,native_scene=clipping_scene(compositing_records))
                for primitive in lookup.values():
                    if primitive["element_type"]=="character":
                        children.setdefault(primitive["parent_id"],[]).append(primitive)
                for entry in catalog["components"]:
                    svg=library/entry["svg"]
                    geometry=library/entry["geometry"]
                    record=audit_component(entry,sample,extraction,lookup,children,native,svg,geometry,source_fonts,font_cache,closure_records,clipping_records,compositing_records)
                    record["svg_sha256"]=sha256_file(svg)
                    record["editability"],png=browser_probe(page,svg)
                    try:record['browser_font_usage']=browser_font_probe(page,svg)
                    except Exception as e:record['browser_font_usage']={'status':'unverified','error':str(e)}
                    usage=record['browser_font_usage']
                    for alias,detail in record['font_audit'].items():
                        relevant=[n for n in usage.get('text_nodes',[]) if n['font_alias']==alias]
                        detail['browser_actual_font']='verified' if relevant and all(n['custom_font_used_without_system_fallback'] for n in relevant) else 'unverified_or_fallback'
                    if record['text_fidelity']=='static_verified_browser_font_pending':
                        record['text_fidelity']='content_origins_glyphs_metrics_and_browser_font_verified' if usage['status']=='verified' else 'limited'
                    browser_result=record["editability"]
                    record["reuse_status"]="independent_html_verified" if all(
                        browser_result[key] for key in ("loaded","visible","resize")) else "browser_check_failed"
                    if record["component_id"] in visual_ids:
                        prefix=sample.name+"-"+record["component_id"]
                        (visual/(prefix+"-svg.png")).write_bytes(png)
                        raster=record["editability"]
                        pdf_reference(pdf_page,extraction,entry,ET.parse(svg).getroot(),
                                      raster["raster_scale_px_per_pt"],raster["raster_size"]).save(visual/(prefix+"-pdf.png"))
                    records.append(record)
            finally:
                document.close()
        browser_version=browser.version
    return {"schema_version":1,"browser":browser_version,"inventories":inventories,"components":records}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--library-root",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    parser.add_argument("--visual-ids",type=Path,help="JSON array identifying components for PDF/SVG render comparisons")
    args=parser.parse_args()
    visual_ids=set(read_json(args.visual_ids)) if args.visual_ids else set()
    with new_output(args.output) as output:
        data=audit_library(args.library_root.resolve(),output,visual_ids)
        write_json(output/"quality-data.json",data)
    print(f"Audited {len(data['components'])} existing SVG components")


if __name__=="__main__":
    main()
