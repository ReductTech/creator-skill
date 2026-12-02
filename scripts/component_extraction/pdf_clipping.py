"""Restore missing PDF clipping dependencies, never replace painted content.

MuPDF's native SVG device supplies vector clip/glyph outlines. Every painted
path/image and text glyph is aligned against the original PDF bbox/trace stream
before accepting a scope. Only clip geometry is imported; painted SVG, bitmaps,
fonts, identities and coordinates still come from the existing exporter.
"""
from hashlib import sha256
from pathlib import Path
import re,json
from xml.etree import ElementTree as ET
import pymupdf
from .pdf_operations import inventory
from .component_placement import inverse
from ..visual_evaluation.coordinate_normalizer import compose

SVG='http://www.w3.org/2000/svg';XLINK='{http://www.w3.org/1999/xlink}href';I=[1,0,0,1,0,0]
class ClippingError(ValueError):pass

def tag(node):return node.tag.rsplit('}',1)[-1]
def matrix(text):
    if not text:return I
    m=re.fullmatch(r'\s*matrix\s*\(([^)]+)\)\s*',text)
    if not m:raise ClippingError('CLIP_TRANSFORM_UNSUPPORTED: '+text)
    values=[float(x) for x in re.split(r'[\s,]+',m[1].strip())]
    if len(values)!=6:raise ClippingError('CLIP_TRANSFORM_INVALID')
    return values

def reference(value):
    m=re.fullmatch(r'url\(#([^()]+)\)',value or '')
    return m[1] if m else None

def _scene(root):
    definitions={n.get('id'):n for n in root.iter() if n.get('id')};events=[]
    def text_mask(node):
        leaves=[]
        def walk(n):
            if tag(n)=='defs':return
            if tag(n) in ['path','image','use']:leaves.append(n)
            for c in n:walk(c)
        walk(node)
        return bool(leaves) and all(tag(n)=='use' and n.get('data-text') is not None for n in leaves)
    masks={key for key,n in definitions.items() if tag(n)=='mask' and text_mask(n)}
    def walk(n,parent,clips):
        if tag(n)=='defs':return
        world=compose(parent,matrix(n.get('transform')));active=list(clips)
        for attr,kind in [('clip-path','path'),('mask','text')]:
            ref=reference(n.get(attr))
            if ref and (kind=='path' or ref in masks):active.append({'id':ref,'kind':kind,'matrix':world})
        kind=tag(n)
        if kind in ['path','image','use']:
            if kind=='use':
                target=definitions.get((n.get(XLINK) or n.get('href',''))[1:])
                paint='text' if n.get('data-text') is not None else ('fill-image' if target is not None and tag(target)=='image' else None)
                if paint is None:raise ClippingError('CLIP_PAINT_USE_UNSUPPORTED')
                events.append({'kind':paint,'clips':active})
            elif kind=='image':events.append({'kind':'fill-image','clips':active})
            else:
                if n.get('fill','black')!='none':events.append({'kind':'fill-path','clips':active})
                if n.get('stroke','none')!='none':events.append({'kind':'stroke-path','clips':active})
        for c in n:walk(c,world,active)
    walk(root,I,[])
    return definitions,events,masks

def _shape(definitions,key,base,kind):
    result=[];text=[];glyphs=[]
    def walk(n,parent,ancestors,rule="nonzero"):
        if tag(n)=='defs':return
        if n.get('clip-path') or n.get('mask'):raise ClippingError('CLIP_NESTED_DEFINITION_UNSUPPORTED')
        world=compose(parent,matrix(n.get('transform')));typ=tag(n);rule=n.get('clip-rule',n.get('fill-rule',rule))
        if typ=='use':
            ref=(n.get(XLINK) or n.get('href',''))[1:]
            if ref in ancestors or ref not in definitions:raise ClippingError('CLIP_GLYPH_REFERENCE_INVALID')
            world=compose(world,[1,0,0,1,float(n.get('x',0)),float(n.get('y',0))]);walk(definitions[ref],world,ancestors|{ref},rule)
            if n.get('data-text') is not None:
                text.append(n.get('data-text'));glyphs.append({'native_glyph_reference':ref,'source_text':n.get('data-text'),'page_matrix':world})
        elif typ=='path':result.append({'d':n.get('d',''),'transform':world,'clip_rule':rule})
        elif typ not in ['clipPath','mask','g']:raise ClippingError('CLIP_NONVECTOR_DEPENDENCY_UNSUPPORTED: '+typ)
        else:
            for child in n:walk(child,world,ancestors,rule)
    node=definitions[key]
    if kind=='path' and node.get('clipPathUnits','userSpaceOnUse')!='userSpaceOnUse':raise ClippingError('CLIP_OBJECT_BOUNDING_BOX_UNSUPPORTED')
    if kind=='text' and node.get('maskUnits')!='userSpaceOnUse':raise ClippingError('CLIP_TEXT_MASK_UNITS_UNSUPPORTED')
    walk(node,base,{key});return {'kind':kind,'paths':result,'source_text':''.join(text),'native_id':key,'source_glyph_uses':glyphs}

def clipping_index(extraction,source_pdf=None,source_root=None,include_path_clips=True,native_scene=None):
    """Returns an index only for documents with explicit path/text clipping."""
    path=Path(source_pdf or extraction['source']['file'])
    if not path.is_file():
        archived=Path(source_root or '.')/extraction.get('artifacts',{}).get('operations','pdf_operations.json')
        if archived.is_file():
            ops=json.loads(archived.read_bytes().decode('utf-8'))['operations']
            if any(r['operator'] in ['W','W*'] or (r['operator']=='Tr' and int(r['operands'][0])>=4) for r in ops):raise ClippingError('CLIP_SOURCE_PDF_REQUIRED')
        # No inference from bounding boxes; archived vectors retain legacy clips.
        return {'status':'source_unavailable','paints':{},'clips':{}}
    if sha256(path.read_bytes()).hexdigest()!=extraction['source']['sha256']:raise ClippingError('CLIP_SOURCE_HASH_MISMATCH')
    report=inventory(path,extraction['source']['page'],extraction['coordinate_space']['pdf_to_unrotated_matrix'],extraction['figure']['normalization']['raw_to_figure_matrix'])
    ops=report['operations'];explicit=any(r['operator'] in ['W','W*'] for r in ops);text=any(r['operator']=='Tr' and int(r['operands'][0])>=4 for r in ops)
    if native_scene is None and not (explicit and include_path_clips) and not text:return {'status':'not_required','paints':{},'clips':{}}
    with pymupdf.open(path) as doc:
        page=doc[extraction['source']['page']-1];blob=page.get_svg_image(text_as_path=True).encode('utf-8');root=ET.fromstring(blob)
        definitions,events,masks=native_scene if native_scene is not None else _scene(root);log=page.get_bboxlog();counts={}
        for t in page.get_texttrace():
            if t['type'] in [0,1]:counts[t['seqno']]=counts.get(t['seqno'],0)+len(t['chars'])
    modes={};text_clip_objects=0;frames={None:{'mode':0,'stack':[]}}
    for row in ops:
        frame=frames.setdefault(row.get('form_instance_id'),{'mode':0,'stack':[]});code=row['operator']
        if code=='q':frame['stack'].append(frame['mode'])
        elif code=='Q' and frame['stack']:frame['mode']=frame['stack'].pop()
        elif code=='Tr':frame['mode']=int(row['operands'][0])
        if row.get('form_child_id'):frames[row['form_child_id']]={'mode':frame['mode'],'stack':[]}
        if code=='BT':frame['clip_accumulator']=False
        if code in ['Tj','TJ',"'",'"']:
            modes[row['operation_id']]=frame['mode']
            if frame['mode']>=4 and row['operands']:frame['clip_accumulator']=True
        if code=='ET' and frame.pop('clip_accumulator',False):text_clip_objects+=1
    if text_clip_objects!=len(masks):
        raise ClippingError('CLIP_TEXT_OUTLINE_UNVERIFIED: original clipping text objects do not match native vector glyph masks')
    from ..visual_evaluation.common import intersection
    relevant=[i for i,row in enumerate(log) if intersection(row[1],extraction['figure']['bbox']) is not None]
    last=max(relevant,default=-1)
    # A cropped figure does not depend on later paints proved disjoint from it.
    # Still align the entire prefix, including clips/paints before the figure;
    # never skip a mismatching event that can affect the requested figure.
    cursor=0;paints={};clips={};display_to_page=inverse(extraction['coordinate_space']['rotation_matrix'])
    for order,row in enumerate(log):
        if order>last:break
        code=row[0]
        if code=='ignore-text':continue
        number=counts.get(order,0) if code in ['fill-text','stroke-text'] else 1
        if code in ['fill-text','stroke-text'] and number==0:raise ClippingError('CLIP_TEXT_TRACE_UNVERIFIED')
        batch=events[cursor:cursor+number];cursor+=number;expected='text' if code in ['fill-text','stroke-text'] else ('fill-image' if code=='fill-shade' else code)
        if len(batch)!=number or any(e['kind']!=expected for e in batch):raise ClippingError('CLIP_PAINT_SEQUENCE_UNVERIFIED: '+str(order)+' '+code)
        scopes=[]
        for e in batch:
            ids=[]
            for c in e['clips']:
                shape=_shape(definitions,c['id'],compose(display_to_page,c['matrix']),c['kind'])
                signature=sha256(str(shape).encode('utf-8')).hexdigest()[:20];clips[signature]=shape;ids.append(signature)
            scopes.append(ids)
        if any(s!=scopes[0] for s in scopes):raise ClippingError('CLIP_TEXT_SHOW_SCOPE_AMBIGUOUS')
        # Native SVG uses a raster for shading; consume its event solely to
        # keep alignment. Never import that image or attach it to synthetic
        # extraction images lacking original paint provenance (D09-D16).
        if code!='fill-shade':paints[order]=scopes[0]
    if last==len(log)-1 and cursor!=len(events):raise ClippingError('CLIP_PAINT_SEQUENCE_UNVERIFIED: extra native SVG paints')
    return {'status':'verified_original_pdf_scope','basis':'native SVG vector clip dependencies aligned to original bboxlog and original texttrace glyph counts',
        'source_pdf_sha256':extraction['source']['sha256'],'page':extraction['source']['page'],'native_svg_sha256':sha256(blob).hexdigest(),
        'paint_count':len(log),'verified_prefix_last_order':last,'trailing_paints_proved_outside_figure':len(log)-last-1,
        'clipping_text_objects':text_clip_objects,'text_render_modes':modes,'paints':paints,'clips':clips,'source_clip_operator_ids':[r['operation_id'] for r in ops if r['operator'] in ['W','W*','Tr','ET']],
        'clip_font_xrefs':sorted({r['font_binding']['font_xref'] for r in ops if r.get('font_binding')}) if masks else []}

def primitive_clips(primitive,index):
    orders=primitive.get('paint_orders') or ([primitive['paint_order']] if primitive.get('paint_order') is not None else [])
    sets=[index['paints'].get(order,[]) for order in orders]
    if sets and any(s!=sets[0] for s in sets):raise ClippingError('CLIP_PRIMITIVE_SCOPE_AMBIGUOUS: '+primitive['primitive_id'])
    ids=sets[0] if sets else []
    if primitive['element_type']=='span' and any(index.get('text_render_modes',{}).get(op) in ([1,2,5,6] if ids else [5,6]) for op in primitive.get('source',{}).get('raw_operator_ids') or []):
        raise ClippingError('CLIP_STROKED_TEXT_PAINT_UNSUPPORTED: exact text stroke painting is outside D07/D08')
    # Existing vector parent clips remain authoritative and keep their D01-D06
    # encoding. Only missing text-shaped dependencies are added to vectors.
    if primitive['element_type'] not in ['image','span']:ids=[k for k in ids if index['clips'][k]['kind']=='text']
    return ids

def apply_clips(parent,defs,component_id,ids,index,page_to_component,created):
    def values(v):return ' '.join(f'{x:.12g}' for x in v)
    for key in ids:
        name=component_id+'-pdfclip-'+key
        if name not in created:
            shape=index['clips'][key];cp=ET.SubElement(defs,'clipPath',{'id':name,'clipPathUnits':'userSpaceOnUse','data-pdf-clip-kind':shape['kind']})
            if shape['source_text']:ET.SubElement(cp,'desc').text=shape['source_text']
            for p in shape['paths']:ET.SubElement(cp,'path',{'d':p['d'],'transform':'matrix('+values(compose(page_to_component,p['transform']))+')','clip-rule':p['clip_rule']})
            created.add(name)
        parent=ET.SubElement(parent,'g',{'clip-path':'url(#'+name+')'})
    return parent


def audit_clips(root,node,primitive,index,page_to_component,component_id,parent):
    """Recompute expected dependencies from the PDF, not from SVG metadata."""
    expected=primitive_clips(primitive,index);applied=set();cursor=node
    while cursor in parent:
        cursor=parent[cursor];ref=reference(cursor.get('clip-path'))
        if ref:applied.add(ref)
    errors=[]
    for key in expected:
        name=component_id+'-pdfclip-'+key;cp=next((n for n in root.iter() if n.get('id')==name),None)
        if name not in applied or cp is None:
            errors.append(key+' missing applied clip');continue
        actual=[n for n in cp if tag(n)=='path'];wanted=index['clips'][key]['paths']
        if cp.get('clipPathUnits')!='userSpaceOnUse' or len(actual)!=len(wanted):errors.append(key+' clip units/count');continue
        for a,b in zip(actual,wanted):
            if a.get('d','')!=b['d'] or a.get('clip-rule','nonzero')!=b['clip_rule'] or any(abs(x-y)>1e-7 for x,y in zip(matrix(a.get('transform')),compose(page_to_component,b['transform']))):errors.append(key+' clip geometry/rule/matrix')
    return errors
