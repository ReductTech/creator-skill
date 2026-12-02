"""Source PDF text frames; keep original character origins and font identities."""
from pathlib import Path
from hashlib import sha256
from copy import deepcopy
import math
from .pdf_operations import inventory,TEXT_PAINT
from .pdf_stroke_state import _resources,paint_states,stroke_space,conformal_scale
from .component_placement import inverse
from .pdf_font_linkage import resolved_runs
from ..visual_evaluation.coordinate_normalizer import compose,affine

I=[1,0,0,1,0,0]
class TextRenderingError(ValueError):pass

def text_states(report,pdf):
    from pypdf import PdfReader
    reader=PdfReader(pdf);frames={None:{'state':{'scale':1.,'mode':0,'ca':1.,'CA':1.,'text_knockout':True},'tm':I,'bt':None,'stack':[]}};result={}
    for row in report['operations']:
        frame=frames.setdefault(row.get('form_instance_id'),{'state':{'scale':1.,'mode':0,'ca':1.,'CA':1.,'text_knockout':True},'tm':I,'bt':None,'stack':[]})
        op=row['operator'];args=row['operands'];state=frame['state']
        if op=='q':frame['stack'].append(deepcopy(state))
        elif op=='Q' and frame['stack']:frame['state']=frame['stack'].pop();state=frame['state']
        elif op=='BT':frame['tm']=I;frame['bt']=row['operation_id']
        elif op=='Tm':frame['tm']=list(map(float,args))
        elif op=='Tz':state['scale']=float(args[0])/100
        elif op=='Tr':state['mode']=int(args[0])
        elif op=='gs':
            res=_resources(reader,row['resource_scope']);gs=res.get('/ExtGState',{});gs=gs.get_object() if hasattr(gs,'get_object') else gs
            gs=gs.get(args[0],{});gs=gs.get_object() if hasattr(gs,'get_object') else gs
            for key in ['ca','CA']:
                if '/'+key in gs:state[key]=float(gs['/'+key])
            if '/TK' in gs:state['text_knockout']=bool(getattr(gs['/TK'],'value',gs['/TK']))
        if row.get('form_child_id'):frames[row['form_child_id']]={'state':deepcopy(state),'tm':I,'bt':None,'stack':[]}
        if op in TEXT_PAINT:
            binding=row.get('font_binding')
            if not binding:continue  # Unselected/unresolved text is rejected only if used.
            result[row['operation_id']]={**deepcopy(state),'text_matrix_linear':list(frame['tm'][:4]),
                'font_size':binding['font_size'],'font_xref':binding['font_xref'],'native_ctm':row['native_ctm'],
                'operation_id':row['operation_id'],'resource_scope':row['resource_scope'],'text_object_id':frame.get('bt'),
                'font_subtype':str(reader.get_object(binding['font_xref']).get('/Subtype')) if binding.get('font_xref') else None}
    return result

def text_index(extraction,source_root,source_pdf=None,span_ids=None):
    spans=[p for p in extraction.get('primitives',[]) if p['element_type']=='span' and p.get('score_eligible') and (span_ids is None or p['primitive_id'] in span_ids)]
    empty={'status':'not_required','primitives':{}}
    if not spans:return empty
    file=source_pdf or extraction.get('source',{}).get('file')
    if not file or not Path(file).is_file():return {**empty,'status':'source_unavailable'}
    pdf=Path(file)
    if sha256(pdf.read_bytes()).hexdigest()!=extraction['source']['sha256']:raise TextRenderingError('TEXT_SOURCE_HASH_MISMATCH')
    report=inventory(pdf,extraction['source']['page'],extraction['coordinate_space']['pdf_to_unrotated_matrix'],extraction['figure']['normalization']['raw_to_figure_matrix'])
    import pymupdf
    with pymupdf.open(pdf) as doc:
        page=doc[extraction['source']['page']-1]
        actual_matrix=list(page.transformation_matrix)
        trace_objects=page.get_texttrace();paint_log=page.get_bboxlog()
        traces={}
        for t in trace_objects:traces.setdefault(t['seqno'],[]).extend(t['chars'])
    states=text_states(report,pdf);p_to_page=extraction['coordinate_space']['pdf_to_unrotated_matrix'];children={}
    pens=paint_states({**report,'operations':[{**row,'operator':'S'} if row['operator'] in TEXT_PAINT else row for row in report['operations']]},pdf)
    if max(abs(a-b) for a,b in zip(actual_matrix,p_to_page))>1e-6:raise TextRenderingError('TEXT_PAGE_MATRIX_UNVERIFIED')
    for p in extraction['primitives']:
        if p['element_type']=='character':children.setdefault(p['parent_id'],[]).append(p)
    result={};prior_glyphs=[]
    for span in spans:
        pid=span['primitive_id'];size=span['font_size'];records={};needed=False;stroke_boxes=[]
        if span.get('source',{}).get('font_linkage_status')!='resolved':continue
        for char in children.get(pid,[]):
            binding=char.get('source',{}).get('font_linkage')
            if not binding:continue  # Proven nonpainting layout whitespace has no glyph frame.
            state=states.get(binding['operation_id'])
            if not state or state['font_xref']!=binding['font_xref']:raise TextRenderingError('TEXT_SOURCE_OPERATION_UNVERIFIED')
            observed=traces.get(binding['original_trace_seqno'],[])
            if not any(code==binding['unicode'] and gid==binding['glyph_id'] and
                       max(abs(a-b) for a,b in zip(origin,char['origin_point']))<=.001 for code,gid,origin,bbox in observed):
                raise TextRenderingError('TEXT_ORIGINAL_GLYPH_ORIGIN_UNVERIFIED')
            if not size or not math.isfinite(size):raise TextRenderingError('TEXT_FONT_SIZE_UNVERIFIED')
            # Glyph shape uses Tm, horizontal scaling, font size and full CTM.
            # Actual extracted character origins already include TJ/Tc/Tw/Ts;
            # do not recompute advances or infer positions from font metrics.
            t=state['text_matrix_linear'];linear=[*t,0,0];tf=state['font_size']
            m=compose(p_to_page,compose(state['native_ctm'],compose(linear,[tf*state['scale'],0,0,-tf,0,0])))
            a=[x/size for x in m[:4]];inverse([*a,0,0])
            direction=span.get('direction') or span['figure_coordinates']['direction'];legacy=[*direction,-direction[1],direction[0]]
            differs=max(abs(x-y) for x,y in zip(a,legacy))>2e-6
            needed|=differs or state['mode'] in [1,2]
            record={'page_linear_matrix':a,'glyph_id':binding['glyph_id'],'font_xref':binding['font_xref'],
                'operation_id':binding['operation_id'],'page_origin_pt':char['origin_point'],'source_state':state,'requires_affine':differs}
            if state['mode'] in [1,2]:
                if state['font_subtype']=='/Type3':raise TextRenderingError('TEXT_TYPE3_PAINT_UNSUPPORTED')
                if state['mode']==2 and (state['ca']<1 or state['CA']<1):raise TextRenderingError('TEXT_COMBINED_FILL_STROKE_ALPHA_UNSUPPORTED')
                if state['CA']<1 and state['text_knockout']:
                    a_box=char['bbox']
                    for previous in prior_glyphs:
                        b_box=previous['bbox']
                        if previous['object']==state['text_object_id'] and min(a_box[2],b_box[2])-max(a_box[0],b_box[0])>.001 and min(a_box[3],b_box[3])-max(a_box[1],b_box[1])>.001:
                            raise TextRenderingError('TEXT_KNOCKOUT_OVERLAP_UNSUPPORTED')
                seq=binding['original_trace_seqno'];kind=paint_log[seq][0]
                stroke_seq=seq if kind=='stroke-text' else seq+1
                fill_seq=seq if kind=='fill-text' else seq-1
                def trace_at(order,typ):
                    hits=[t for t in trace_objects if t['seqno']==order and t['type']==typ and any(c==ord(char['text_content']) and g==binding['glyph_id'] and max(abs(x-y) for x,y in zip(o,char['origin_point']))<=.001 for c,g,o,b in t['chars'])]
                    if not hits:raise TextRenderingError('TEXT_PAINT_TRACE_UNVERIFIED')
                    colors={tuple(t['color']) for t in hits}
                    if len(colors)!=1:raise TextRenderingError('TEXT_PAINT_COLOR_AMBIGUOUS')
                    color=list(next(iter(colors)))
                    if len(color)==1:color=color*3
                    if len(color)!=3:raise TextRenderingError('TEXT_PAINT_COLORSPACE_UNSUPPORTED')
                    return color
                stroke_color=trace_at(stroke_seq,1)
                if not 0<=stroke_seq<len(paint_log) or paint_log[stroke_seq][0]!='stroke-text':raise TextRenderingError('TEXT_STROKE_LOG_UNVERIFIED')
                pen={**pens[state['operation_id']],'paint_to_page_matrix':compose(p_to_page,state['native_ctm'])}
                record.update(stroke_state=pen,stroke_color=stroke_color,fill_color=trace_at(fill_seq,0) if state['mode']==2 else None)
                bounds=list(paint_log[stroke_seq][1])
                if bounds not in stroke_boxes:stroke_boxes.append(bounds)
            records[char['primitive_id']]=record
            prior_glyphs.append({'bbox':char['bbox'],'object':state['text_object_id']})
        if needed:result[pid]={'characters':records,'original_text':span['text_content'],'original_font_size':size,'source_pdf_sha256':extraction['source']['sha256'],'status':'verified_original_text_affine_and_paint','stroke_page_bounds':stroke_boxes}
    return {'status':'verified_original_pdf_text','source_pdf_sha256':extraction['source']['sha256'],'primitives':result}

def rendering_runs(span,characters,index):
    runs=resolved_runs(span);record=index['primitives'].get(span['primitive_id'])
    if not record:return runs
    output=[]
    for run in runs:
        for position in range(run['start'],run['end']):
            char=characters[position];frame=record['characters'].get(char['primitive_id'])
            if frame is None:raise TextRenderingError('TEXT_PAINTED_CHARACTER_FRAME_UNVERIFIED')
            # Tr=2 paints each glyph fill then stroke, including overlaps. Keep
            # internal glyph fragments without changing the original span ID.
            separate=frame['source_state']['mode'] in [1,2]
            if (separate or not output or output[-1]['font_xref']!=run['font_xref'] or
                    output[-1]['end']!=position or output[-1]['render_frame']!=frame['page_linear_matrix']):
                output.append({**run,'start':position,'end':position,'text':'','render_frame':frame['page_linear_matrix'],'render_meta':frame})
            output[-1]['end']=position+1;output[-1]['text']+=char['text_content']
    return output

def run_transform(span,run,page_to_component):
    origin=affine(span['origin_point'],page_to_component)
    if 'render_frame' in run:
        linear=compose(page_to_component,[*run['render_frame'],0,0])[:4]
    else:
        ux,uy=span['figure_coordinates']['direction'];linear=[ux,uy,-uy,ux]
    return [*linear,*origin]

def character_positions(characters,transform,page_to_component):
    back=inverse(transform)
    return [affine(affine(c['origin_point'],page_to_component),back) for c in characters]

def stroke_method(run):
    meta=run.get('render_meta',{});state=meta.get('source_state',{})
    if state.get('mode') not in [1,2]:return None
    pen=meta['stroke_state'];a=[*meta['page_linear_matrix'],0,0]
    factor=conformal_scale(compose(inverse(a),pen['paint_to_page_matrix']))
    return 'editable_text_stroke' if factor is not None and pen['width']>0 else 'original_glyph_outline_stroke'

def text_paint_attributes(run,color,number):
    meta=run.get('render_meta',{});state=meta.get('source_state',{});mode=state.get('mode')
    if mode not in [1,2]:return {}
    attrs={'fill':color(meta['fill_color']) if mode==2 else 'none','opacity':'1','fill-opacity':number(state['ca']),'stroke-opacity':number(state['CA'])}
    if stroke_method(run)=='original_glyph_outline_stroke':return {**attrs,'stroke':'none','data-text-role':'outline-stroke-source' if mode==1 else 'editable-fill-with-outline-stroke'}
    pen=meta['stroke_state'];factor=conformal_scale(compose(inverse([*meta['page_linear_matrix'],0,0]),pen['paint_to_page_matrix']))
    attrs.update(stroke=color(meta['stroke_color']),**{'stroke-width':number(pen['width']*factor),'stroke-linecap':('butt','round','square')[int(pen['cap'])],'stroke-linejoin':('miter','round','bevel')[int(pen['join'])],'stroke-miterlimit':number(pen['miter_limit'])})
    if pen['dash']:attrs.update({'stroke-dasharray':' '.join(number(x*factor) for x in pen['dash']),'stroke-dashoffset':number(pen['dash_phase']*factor)})
    return attrs

def outline_stroke_attributes(span,run,characters,font_data,page_to_component,page_to_figure,figure_to_device,color,number):
    from io import BytesIO
    from fontTools.ttLib import TTFont
    from fontTools.pens.svgPathPen import SVGPathPen
    from fontTools.pens.transformPen import TransformPen
    if not font_data:raise TextRenderingError('TEXT_AFFINE_STROKE_ORIGINAL_FONT_REQUIRED')
    font=TTFont(BytesIO(font_data));upm=font['head'].unitsPerEm;glyphset=font.getGlyphSet();order=font.getGlyphOrder()
    if 'CFF ' in font:
        fm=list(font['CFF '].cff[0].FontMatrix)
        if max(abs(x-y) for x,y in zip(fm,[1/upm,0,0,1/upm,0,0]))>1e-10:raise TextRenderingError('TEXT_NONSTANDARD_CFF_MATRIX_STROKE_UNSUPPORTED')
    meta=run['render_meta'];pen=stroke_space({'pdf_stroke_state':meta['stroke_state']},page_to_component,page_to_figure,figure_to_device)
    rows=[]
    for char in characters:
        gid=char['source']['font_linkage']['glyph_id']
        if not 0<gid<len(order):raise TextRenderingError('TEXT_STROKE_GID_UNVERIFIED')
        a=meta['page_linear_matrix'];scale=span['font_size']/upm
        glyph_to_page=[a[0]*scale,a[1]*scale,-a[2]*scale,-a[3]*scale,*char['origin_point']]
        output=SVGPathPen(glyphset);glyphset[order[gid]].draw(TransformPen(output,compose(pen['path_matrix'],glyph_to_page)));d=output.getCommands()
        if not d:continue
        attrs={'d':d,'transform':'matrix('+' '.join(number(x) for x in pen['transform'])+')','fill':'none','stroke':color(meta['stroke_color']),'stroke-opacity':number(meta['source_state']['CA']),'stroke-width':number(pen['width']),'stroke-linecap':('butt','round','square')[pen['cap']],'stroke-linejoin':('miter','round','bevel')[pen['join']],'stroke-miterlimit':number(pen['miter_limit']),'data-text-stroke-char':char['primitive_id'],'data-original-glyph-id':str(gid)}
        if pen['figure_to_device_matrix'] is not None:attrs.update({'data-pdf-hairline':'true','data-figure-to-device-matrix':' '.join(number(x) for x in pen['figure_to_device_matrix'])})
        if pen['dash']:attrs.update({'stroke-dasharray':' '.join(number(x) for x in pen['dash']),'stroke-dashoffset':number(pen['dash_phase'])})
        rows.append(attrs)
    return rows

def expand_text_viewbox(viewbox,parts,index,page_to_component,canvas_xyxy):
    from ..visual_evaluation.common import intersection
    from ..visual_evaluation.coordinate_normalizer import map_box
    left,top,width,height=viewbox;right,bottom=left+width,top+height
    for part in parts:
        for bounds in index['primitives'].get(part['primitive_id'],{}).get('stroke_page_bounds',[]):
            box=intersection(map_box(bounds,lambda p:affine(p,page_to_component)),canvas_xyxy)
            if box:left=min(left,box[0]);top=min(top,box[1]);right=max(right,box[2]);bottom=max(bottom,box[3])
    return [left,top,right-left,bottom-top]

def audit_text_geometry(node,span,characters,index,page_to_component):
    """Recompute frames from PDF; actual SVG attributes are the audit target."""
    tag=lambda n:n.tag.rsplit('}',1)[-1]
    runs=rendering_runs(span,characters,index);nodes=[node] if tag(node)=='text' else [n for n in node if tag(n)=='text']
    errors=[];pairs=[]
    if len(nodes)!=len(runs):return ['text fragment count differs from original characters'],[]
    def nums(value):
        import re
        return [float(v) for v in re.findall(r'[-+]?(?:\d*\.\d+|\d+\.?\d*)(?:[eE][-+]?\d+)?',value or '')]
    def same(a,b):return len(a)==len(b) and all(abs(x-y)<=.002 for x,y in zip(a,b))
    for run,n in zip(runs,nodes):
        expected=run_transform(span,run,page_to_component);positions=character_positions(characters[run['start']:run['end']],expected,page_to_component)
        try:size=float(n.get('font-size','nan'))
        except ValueError:size=float('nan')
        if n.text!=run['text'] or not math.isfinite(size) or abs(size-span['font_size'])>.002:errors.append('text content/font size differs')
        if not same(nums(n.get('transform')),expected):errors.append('text affine differs from source Tm/Tz/CTM')
        if not same(nums(n.get('x')),[p[0] for p in positions]) or not same(nums(n.get('y')),[p[1] for p in positions]):errors.append('original character origins differ')
        pairs.append((run,n))
    return errors,pairs
