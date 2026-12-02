"""PDF transparency state and dependency graph, preserving original primitives.

Main paint remains in the existing exporter. Native vector SVG is used solely
for Form soft-mask dependencies, validated against the original device log.
"""
from copy import deepcopy
from hashlib import sha256
from io import BytesIO
from pathlib import Path
from xml.etree import ElementTree as ET
import json,re,math
import numpy as np
import pymupdf
from PIL import Image
from pypdf import PdfReader
from pypdf.generic import IndirectObject
from .pdf_operations import inventory,PATH_PAINT,TEXT_PAINT
from .pdf_stroke_state import _resources
from .component_placement import inverse
from .pdf_clipping import tag,matrix,reference,_scene
from ..visual_evaluation.coordinate_normalizer import compose

I=[1,0,0,1,0,0];XLINK='{http://www.w3.org/1999/xlink}href'
BLENDS={'Normal':'normal','Compatible':'normal','Multiply':'multiply','Screen':'screen','Overlay':'overlay','Darken':'darken','Lighten':'lighten','ColorDodge':'color-dodge','ColorBurn':'color-burn','HardLight':'hard-light','SoftLight':'soft-light','Difference':'difference','Exclusion':'exclusion','Hue':'hue','Saturation':'saturation','Color':'color','Luminosity':'luminosity'}
class CompositingError(ValueError):pass

def flag(v):return bool(getattr(v,'value',v))

def number(v):return f'{v:.12g}'
def numbers(v):return ' '.join(number(x) for x in v)
def blend(value):
    names=value if isinstance(value,list) else [value]
    for name in names:
        key=str(name).lstrip('/')
        if key in BLENDS:return BLENDS[key]
    raise CompositingError('COMPOSITING_BLEND_UNSUPPORTED: '+str(value))
def obj(reader,xref):return IndirectObject(int(xref),0,reader).get_object()
def group_info(form):
    g=form.get('/Group',{});g=g.get_object() if hasattr(g,'get_object') else g
    return {'transparent':str(g.get('/S'))=='/Transparency','isolated':flag(g.get('/I',False)),'knockout':flag(g.get('/K',False)),'color_space':str(g.get('/CS','/DeviceRGB'))}

def recover_missing_stencils(report,operations,document,page,output):
    """Append omitted ImageMask instances using source Do/CTM plus device proof.

    MuPDF's image-info collector omits some stencils when constant alpha is
    active. Existing elements and IDs remain untouched. No rendered screenshot
    supplies either geometry or image data.
    """
    from ..visual_evaluation.common import box_fields,intersection
    from ..visual_evaluation.coordinate_normalizer import normalize_report,affine
    reader=PdfReader(document.name)
    rows=[r for r in operations['operations'] if r.get('resource',{}).get('subtype')=='/Image'
          and flag(obj(reader,r['resource']['xref']).get('/ImageMask',False))]
    if not rows:return False
    existing=[e for e in report['elements'] if e['element_type']=='image'];used=set();missing=[]
    p=report['coordinate_space']['pdf_to_unrotated_matrix']
    for ordinal,row in enumerate(rows):
        xref=row['resource']['xref'];m=compose(p,compose(row['native_ctm'],[1,0,0,-1,0,1]))
        found=next((i for i,e in enumerate(existing) if i not in used and e.get('xref')==xref
                    and isinstance(e.get('transform'),list) and max(abs(a-b) for a,b in zip(e['transform'],m))<.002),None)
        if found is not None:used.add(found);continue
        points=[affine(v,m) for v in [[0,0],[1,0],[0,1],[1,1]]]
        bounds=[min(v[0] for v in points),min(v[1] for v in points),max(v[0] for v in points),max(v[1] for v in points)]
        visible=intersection(bounds,report['figure']['bbox'])
        if visible is not None:missing.append((ordinal,row,m,bounds,visible))
    if not missing:return False
    log=[(i,list(r[1])) for i,r in enumerate(page.get_bboxlog()) if r[0]=='fill-imgmask']
    if len(log)!=len(rows):raise CompositingError('STENCIL_MISSING_INSTANCE_SEQUENCE_UNVERIFIED')
    for ordinal,row,m,bounds,visible in missing:
        order,device=log[ordinal]
        if max(abs(a-b) for a,b in zip(bounds,device))>.002:raise CompositingError('STENCIL_MISSING_INSTANCE_BOUNDS_UNVERIFIED')
        xref=row['resource']['xref'];image=obj(reader,xref);data=document.extract_image(xref)
        if not data or not data.get('image') or not data.get('ext'):raise CompositingError('STENCIL_SOURCE_BITMAP_UNAVAILABLE')
        name='pdf_images/xref-'+str(xref)+'.'+data['ext'];path=Path(output)/name
        if path.exists() and path.read_bytes()!=data['image']:raise CompositingError('STENCIL_SOURCE_BITMAP_CONFLICT')
        path.write_bytes(data['image'])
        report['elements'].append({'element_id':f"pdf-{len(report['elements'])+1:06d}",'element_type':'image',**box_fields(bounds),
            'visible_bbox':visible,'visible':True,'score_eligible':True,'parent_id':None,'depth':0,'status':'partial',
            'source':{'kind':'pdf_objects','file':str(document.name),'page':page.number+1,'api':'original_ImageMask_Do',
                      'xref':xref,'stencil_operation_id':row['operation_id'],'device_paint_order':order},
            'xref':xref,'image_format':data['ext'],'paint_order':order,'image_file':name,'mask_xref':0,'mask_file':None,
            'image_width':int(image['/Width']),'image_height':int(image['/Height']),'transform':m,'image_digest':None,
            'image_clip_bbox':None,'figure_intersection_bbox':visible})
    normalize_report(report)
    return True
def _mask_spec(state,row):
    mode=str(state.get('/S',''));g=state['/G'];info=group_info(g)
    if mode not in ['/Alpha','/Luminosity']:raise CompositingError('SMASK_MODE_UNSUPPORTED: '+mode)
    if not info['transparent']:raise CompositingError('SMASK_TRANSPARENCY_GROUP_REQUIRED')
    if info['knockout']:raise CompositingError('COMPOSITING_KNOCKOUT_UNSUPPORTED')
    if str(state.get('/TR','/Identity'))!='/Identity':raise CompositingError('SMASK_TRANSFER_FUNCTION_UNSUPPORTED')
    if mode=='/Luminosity' and info['color_space'] not in ['/DeviceGray','/DeviceRGB']:raise CompositingError('SMASK_LUMINOSITY_COLORSPACE_UNSUPPORTED: '+info['color_space'])
    # Native SVG may rasterize Shading/Pattern or Type3 content. Reject rather
    # than importing a screenshot to stand in for original vector semantics.
    from pypdf.generic import ContentStream
    def validate(form,seen):
        identity=id(form)
        if identity in seen:raise CompositingError('SMASK_RECURSION_UNSUPPORTED')
        meta=group_info(form)
        if meta['knockout']:raise CompositingError('COMPOSITING_KNOCKOUT_UNSUPPORTED')
        res=form.get('/Resources',{});res=res.get_object() if hasattr(res,'get_object') else res
        for key in ['/Shading','/Pattern']:
            if res.get(key):raise CompositingError('SMASK_VECTOR_RESOURCE_UNSUPPORTED: '+key)
        for key,font in res.get('/Font',{}).items():
            if str(font.get_object().get('/Subtype'))=='/Type3':raise CompositingError('SMASK_TYPE3_UNSUPPORTED')
        for name,gs in res.get('/ExtGState',{}).items():
            gs=gs.get_object()
            if isinstance(gs.get('/SMask'),dict):raise CompositingError('SMASK_NESTING_UNSUPPORTED')
            if mode=='/Luminosity' and blend(gs.get('/BM','/Normal'))!='normal':raise CompositingError('SMASK_LUMINOSITY_BLEND_UNSUPPORTED')
        for name,x in res.get('/XObject',{}).items():
            child=x.get_object()
            if str(child.get('/Subtype'))=='/Form':validate(child,seen|{identity})
            elif flag(child.get('/ImageMask',False)):raise CompositingError('SMASK_STENCIL_CONTENT_UNSUPPORTED')
        for args,op in ContentStream(form,form.pdf if hasattr(form,'pdf') else None).operations:
            if op in [b'BT',b'Tj',b'TJ']:raise CompositingError('SMASK_TEXT_CONTENT_UNSUPPORTED')
            if op in [b'sh',b'BI',b'INLINE IMAGE']:raise CompositingError('SMASK_VECTOR_CONTENT_UNSUPPORTED')
    validate(g,set())
    bc=list(map(float,state.get('/BC',[0] if info['color_space']=='/DeviceGray' else [0,0,0])))
    if mode=='/Luminosity' and (len(bc)!=(1 if info['color_space']=='/DeviceGray' else 3) or len(set(bc))!=1 or not 0<=bc[0]<=1):raise CompositingError('SMASK_BACKDROP_UNSUPPORTED')
    ref=state.raw_get('/G')
    return {'token':row['operation_id'],'mode':mode[1:],'group_reference':[getattr(ref,'idnum',None),getattr(ref,'generation',0)],'group':info,'bbox':list(map(float,g['/BBox'])),'matrix':list(map(float,g.get('/Matrix',I))),'native_ctm':row['native_ctm'],'backdrop':bc,'transfer':'Identity'}

def _states(reader,report):
    frames={None:{'state':{'ca':1.,'CA':1.,'blend':'normal','mask':None,'text_mode':0,'color_operator':{'operator':'g','operands':[0]}},'stack':[]}}
    states={};calls={};specs=[];forms={f['instance_id']:f for f in report['forms']};groups={k:group_info(obj(reader,f['xref'])) for k,f in forms.items()};active=False
    for row in report['operations']:
        frame=frames.setdefault(row.get('form_instance_id'),{'state':deepcopy(frames[None]['state']),'stack':[]});s=frame['state'];code=row['operator'];args=row['operands']
        if code=='q':frame['stack'].append(deepcopy(s))
        elif code=='Q' and frame['stack']:frame['state']=frame['stack'].pop();s=frame['state']
        elif code=='gs':
            resources=_resources(reader,row['resource_scope']);ext=resources.get('/ExtGState',{});ext=ext.get_object() if hasattr(ext,'get_object') else ext;g=ext.get(args[0],{});g=g.get_object() if hasattr(g,'get_object') else g
            for name in ['/ca','/CA']:
                if name in g:
                    value=float(g[name])
                    if not math.isfinite(value) or not 0<=value<=1:raise CompositingError('COMPOSITING_ALPHA_INVALID')
                    s[name[1:]]=value
            if '/BM' in g:s['blend']=blend(g['/BM']);active|=s['blend']!='normal'
            if '/SMask' in g:
                sm=g['/SMask']
                if str(sm)=='/None':s['mask']=None
                elif isinstance(sm,dict):
                    spec=_mask_spec(sm,row);specs.append(spec);s['mask']=spec['token'];active=True
                else:raise CompositingError('SMASK_REFERENCE_UNSUPPORTED')
        elif code=='Tr':s['text_mode']=int(args[0])
        elif code in ['g','rg','k','cs','scn','sc']:
            s['color_operator']={'operator':code,'operands':args,'operation_id':row['operation_id'],'resource_scope':row['resource_scope']}
        if row.get('form_child_id'):
            f=row['form_child_id'];calls[f]=deepcopy(s);child=deepcopy(s);info=groups[f]
            if info['transparent']:
                if info['knockout']:raise CompositingError('COMPOSITING_KNOCKOUT_UNSUPPORTED')
                active|=s['ca']!=1
                child.update(ca=1.,CA=1.,blend='normal',mask=None)
            frames[f]={'state':child,'stack':[]}
        states[row['operation_id']]=deepcopy(frame['state'])
    return states,calls,forms,groups,specs,active

def _native_scene(root):
    definitions={n.get('id'):n for n in root.iter() if n.get('id')};_,_,text_masks=_scene(root)
    form_masks={k:n for k,n in definitions.items() if tag(n)=='mask' and n.get('mask-type') in ['alpha','luminance'] and any(tag(c)=='use' and tag(definitions.get((c.get(XLINK) or c.get('href',''))[1:],ET.Element('x')))=='g' for c in n)}
    owners={}
    for key,n in form_masks.items():
        for child in n:
            ref=(child.get(XLINK) or child.get('href',''))[1:]
            if ref in definitions:owners[id(definitions[ref])]=key
    events=[]
    def walk(n,parent,clips,masks,owner=None):
        typ=tag(n)
        if typ in ['clipPath','mask','filter','linearGradient','radialGradient']:return
        if typ=='defs':
            for child in n:
                if id(child) in owners:walk(child,I,[],[],owners[id(child)])
            return
        owner=owners.get(id(n),owner);world=compose(parent,matrix(n.get('transform')));current=list(clips);soft=list(masks)
        ref=reference(n.get('clip-path'))
        if ref:current.append({'id':ref,'kind':'path','matrix':world})
        ref=reference(n.get('mask'))
        if ref in text_masks:current.append({'id':ref,'kind':'text','matrix':world})
        elif ref in form_masks:soft.append({'id':ref,'matrix':world})
        if typ in ['path','image','use','rect']:
            if typ=='rect' and owner and '%' in (n.get('width','')+n.get('height','')):return
            if typ=='use':
                target=definitions.get((n.get(XLINK) or n.get('href',''))[1:]);kind='text' if n.get('data-text') is not None else ('fill-image' if target is not None and tag(target)=='image' else None)
                if not kind:raise CompositingError('COMPOSITING_NATIVE_USE_UNVERIFIED')
                kinds=[kind]
            elif typ=='image':kinds=['fill-image']
            elif typ=='rect' and reference(n.get('mask')):kinds=['fill-imgmask']
            elif typ=='path':kinds=(['fill-path'] if n.get('fill','black')!='none' else [])+(['stroke-path'] if n.get('stroke','none')!='none' else [])
            else:raise CompositingError('COMPOSITING_NATIVE_PAINT_UNVERIFIED: '+typ)
            for kind in kinds:events.append({'kind':kind,'clips':current,'masks':soft,'owner':owner,'node':n,'world':world})
        for child in n:walk(child,world,current,soft,owner)
    walk(root,I,[],[])
    # SVG devices hoist definitions. PDF executes each soft-mask buffer just
    # before its masked paint; restore that execution order before alignment.
    ordered=[];materialized=set()
    for event in [e for e in events if e['owner'] is None]:
        for mask in event['masks']:
            if mask['id'] not in materialized:
                ordered.extend(e for e in events if e['owner']==mask['id']);materialized.add(mask['id'])
        ordered.append(event)
    if any(e['owner'] and e['owner'] not in materialized for e in events):raise CompositingError('SMASK_UNREFERENCED_NATIVE_DEPENDENCY')
    return definitions,ordered,text_masks,form_masks

def compositing_index(extraction,source_root,source_pdf=None):
    candidate=source_pdf or extraction['source'].get('file')
    if not candidate or not Path(candidate).is_file():return {'active':False,'status':'source_unavailable','primitives':{}}
    pdf=Path(candidate)
    if sha256(pdf.read_bytes()).hexdigest()!=extraction['source']['sha256']:raise CompositingError('COMPOSITING_SOURCE_HASH_MISMATCH')
    reader=PdfReader(pdf);report=inventory(pdf,extraction['source']['page'],extraction['coordinate_space']['pdf_to_unrotated_matrix'],extraction['figure']['normalization']['raw_to_figure_matrix']);states,calls,forms,groups,specs,active=_states(reader,report)
    page_obj=reader.pages[extraction['source']['page']-1]
    pg=page_obj.get('/Group',{});pg=pg.get_object() if hasattr(pg,'get_object') else pg
    if flag(pg.get('/K',False)):raise CompositingError('COMPOSITING_KNOCKOUT_UNSUPPORTED')
    stencil=[]
    for p in extraction['primitives']:
        if p['element_type']=='image' and p.get('xref') and flag(obj(reader,p['xref']).get('/ImageMask',False)):stencil.append(p)
    active|=bool(stencil)
    if not active:return {'active':False,'status':'not_required','primitives':{}}
    with pymupdf.open(pdf) as doc:
        page=doc[extraction['source']['page']-1];blob=page.get_svg_image(text_as_path=True).encode('utf-8');root=ET.fromstring(blob);definitions,events,text_masks,native_masks=_native_scene(root);log=page.get_bboxlog();text_counts={}
        for t in page.get_texttrace():
            if t['type'] in [0,1]:text_counts[t['seqno']]=text_counts.get(t['seqno'],0)+len(t['chars'])
        raw_groups=[d for d in page.get_drawings(extended=True) if d['type']=='group']
    if any(row[0]=='fill-shade' for row in log):raise CompositingError('COMPOSITING_SHADING_UNSUPPORTED')
    if any(g.get('knockout') for g in raw_groups):raise CompositingError('COMPOSITING_KNOCKOUT_UNSUPPORTED')
    mask_by_token={v['token']:{**v,'native_ids':[]} for v in specs};native_tokens={}
    by_order={};cursor=0
    for order,row in enumerate(log):
        kind=row[0]
        if kind=='ignore-text':continue
        count=text_counts.get(order,0) if kind in ['fill-text','stroke-text'] else 1
        expected='text' if kind in ['fill-text','stroke-text'] else ('fill-image' if kind=='fill-shade' else kind)
        batch=events[cursor:cursor+count];cursor+=count
        if not count or len(batch)!=count or any(e['kind']!=expected for e in batch):raise CompositingError('COMPOSITING_PAINT_SEQUENCE_UNVERIFIED: '+str(order))
        by_order[order]=batch
        for e in batch:e['paint_order']=order
    if cursor!=len(events):raise CompositingError('COMPOSITING_EXTRA_NATIVE_PAINTS')
    raw_paints=[]
    for row in report['operations']:
        code=row['operator']
        if code in ['f','F','f*','B','B*','b','b*']:raw_paints.append(('fill-path',row))
        if code in ['S','s','B','B*','b','b*']:raw_paints.append(('stroke-path',row))
        if row.get('resource',{}).get('subtype')=='/Image':raw_paints.append(('fill-imgmask' if flag(obj(reader,row['resource']['xref']).get('/ImageMask',False)) else 'fill-image',row))
        if code=='INLINE IMAGE':raw_paints.append(('fill-image',row))
    main=[e for e in events if e['owner'] is None and e['kind']!='text' and log[e['paint_order']][0]!='fill-shade']
    if [e['kind'] for e in main]!=[k for k,r in raw_paints]:raise CompositingError('COMPOSITING_OPERATOR_SEQUENCE_UNVERIFIED')
    for event,(_,row) in zip(main,raw_paints):event['operation']=row;event['state']=states[row['operation_id']]
    roles={};native_bindings={};stencil_events=[e for e in events if e['kind']=='fill-imgmask'];remaining=iter(stencil_events)
    for p in extraction['primitives']:
        if not p['score_eligible']:continue
        pid=p['primitive_id'];orders=p.get('paint_orders') or ([p['paint_order']] if p.get('paint_order') is not None else [])
        if p in stencil:
            event=next(remaining,None)
            if event is None:raise CompositingError('STENCIL_INSTANCE_COUNT_UNVERIFIED')
            n=event['node'];native=compose(inverse(extraction['coordinate_space']['rotation_matrix']),compose(event['world'],[float(n.get('width',1)),0,0,float(n.get('height',1)),float(n.get('x',0)),float(n.get('y',0))]))
            if max(abs(x-y) for x,y in zip(native,p['transform']))>.002:raise CompositingError('STENCIL_INSTANCE_MATRIX_UNVERIFIED')
            orders=[event['paint_order']]
        batches=[e for order in orders for e in by_order.get(order,[])]
        if not batches:continue  # Synthetic Shading images retain existing limitations.
        if p.get('raw_drawing'):
            # A matching type count is necessary but not sufficient. Verify
            # centerline geometry and source colors before assigning roles.
            from fontTools.svgLib.path import parse_path
            from fontTools.pens.boundsPen import BoundsPen
            from fontTools.pens.transformPen import TransformPen
            from .vector_viewport import vector_paint_bounds
            actual=vector_paint_bounds({**p,'stroke':None},I)
            for e in batches:
                if tag(e['node'])!='path':continue
                pen=BoundsPen(None);parse_path(e['node'].get('d',''),TransformPen(pen,compose(inverse(extraction['coordinate_space']['rotation_matrix']),e['world'])))
                if actual and pen.bounds and max(abs(a-b) for a,b in zip(actual,pen.bounds))>.002:raise CompositingError('COMPOSITING_NATIVE_GEOMETRY_UNVERIFIED: '+pid)
                key='stroke' if e['kind']=='stroke-path' else 'fill';value=e['node'].get(key,'black' if key=='fill' else 'none');color=p.get('stroke' if key=='stroke' else 'fill')
                native=[0,0,0] if value=='black' else ([int(value[i:i+2],16)/255 for i in [1,3,5]] if re.fullmatch(r'#[0-9a-fA-F]{6}',value) else None)
                if color and native and max(abs(a-b) for a,b in zip(color,native))>1/255+1e-6:raise CompositingError('COMPOSITING_NATIVE_COLOR_UNVERIFIED: '+pid)
        owners={e['owner'] for e in batches}
        if len(owners)!=1:raise CompositingError('COMPOSITING_MERGED_ROLE_UNVERIFIED')
        if next(iter(owners)) is not None:
            roles[pid]={'role':'soft_mask_dependency','native_mask':batches[0]['owner'],'paint_orders':orders}
            for i,e in enumerate(batches):native_bindings[id(e['node'])]=(pid,i==0)
            continue
        op_ids=p.get('source',{}).get('raw_operator_ids') or []
        painted=[e for e in batches if 'state' in e]
        state=painted[0]['state'] if painted else (states.get(op_ids[0]) if op_ids else None)
        if state is not None and p['element_type']=='span' and state.get('text_mode',0) in [1,2,5,6]:raise CompositingError('COMPOSITING_STROKED_TEXT_UNSUPPORTED')
        if state is None:raise CompositingError('COMPOSITING_PRIMITIVE_STATE_UNVERIFIED: '+pid)
        if any(e.get('state',state)!=state for e in batches):raise CompositingError('COMPOSITING_MERGED_STATE_UNSUPPORTED')
        row=painted[0]['operation'] if painted else next(r for r in report['operations'] if r['operation_id']==op_ids[0]);f=row.get('form_instance_id');chain=[]
        while f:
            if groups[f]['transparent']:chain.append(f)
            f=forms[f]['parent_id']
        chain.reverse()
        if p['element_type']=='image' and p not in stencil and p.get('xref'):
            image=obj(reader,p['xref'])
            # PDF 1.5 7.5.3: an Image XObject's own SMask or explicit Mask
            # overrides the current graphics-state soft mask for this paint.
            # Do not multiply independently recovered image alpha a second time.
            if (str(image.get('/SMask','/None'))!='/None' or '/Mask' in image) and state['mask']:
                state={**state,'mask':None,'graphics_state_mask_overridden_by_image':state['mask']}
        if len(orders)>1 and p['element_type'] not in ['image','span'] and (state['blend']!='normal' or state['mask']):raise CompositingError('COMPOSITING_COMBINED_PAINT_UNSUPPORTED')
        role={'role':'stencil' if p in stencil else 'paint','state':deepcopy(state),'groups':chain,'paint_orders':orders,'operation_ids':list(dict.fromkeys(e['operation']['operation_id'] for e in painted)) or op_ids}
        if p in stencil:role['stencil_fill']=batches[0]['node'].get('fill','black')
        role['mask_frames']={m['id']:m['matrix'] for e in batches for m in e['masks']};roles[pid]=role
        tokens=[calls[f]['mask'] for f in chain if calls[f]['mask']]+([state['mask']] if state['mask'] else [])
        references=batches[0]['masks']
        if len(tokens)!=len(references):raise CompositingError('SMASK_SCOPE_MAPPING_UNVERIFIED')
        for token,ref in zip(tokens,references):
            key=ref['id'];spec=mask_by_token[token]
            if key in native_tokens and native_tokens[key]!=token:raise CompositingError('SMASK_NATIVE_REUSE_UNVERIFIED')
            native_tokens[key]=token
            if key not in spec['native_ids']:spec['native_ids'].append(key)
    if set(native_tokens)!=set(native_masks):raise CompositingError('SMASK_DEPENDENCY_COUNT_UNVERIFIED')
    for spec in mask_by_token.values():
        for key in spec['native_ids']:
            node=native_masks[key]
            if node.get('mask-type')!=('alpha' if spec['mode']=='Alpha' else 'luminance'):raise CompositingError('SMASK_MODE_MAPPING_UNVERIFIED')
            if spec['mode']=='Luminosity':
                def gray_check(n,seen):
                    if id(n) in seen:return
                    seen=seen|{id(n)}
                    for attr in ['fill','stroke']:
                        col=n.get(attr)
                        if col and col.startswith('#'):
                            value=col[1:]
                            if len(value)!=6 or not value[:2]==value[2:4]==value[4:]:raise CompositingError('SMASK_LUMINOSITY_COLORED_CONTENT_UNSUPPORTED')
                    if tag(n)=='image':raise CompositingError('SMASK_LUMINOSITY_IMAGE_UNVERIFIED')
                    if tag(n)=='use':
                        ref=(n.get(XLINK) or n.get('href',''))[1:]
                        if ref in definitions:gray_check(definitions[ref],seen)
                    for c in n:gray_check(c,seen)
                gray_check(node,set())

    for f,info in groups.items():
        if not info['transparent']:continue
        nested=[r for r in roles.values() if f in r.get('groups',[])]
        if not info['isolated'] and any(r['state']['blend']!='normal' for r in nested):raise CompositingError('COMPOSITING_NONISOLATED_BACKDROP_UNSUPPORTED')
        if info['color_space'] not in ['/DeviceRGB','/DeviceGray'] and any(r['state']['blend']!='normal' for r in nested):raise CompositingError('COMPOSITING_GROUP_COLORSPACE_UNSUPPORTED')
    return {'active':True,'status':'verified_original_pdf_compositing','pdf_sha256':extraction['source']['sha256'],'page':extraction['source']['page'],'native_svg_sha256':sha256(blob).hexdigest(),'primitives':roles,'groups':groups,'forms':forms,'calls':calls,'masks':mask_by_token,
        '_definitions':definitions,'_events':events,'_text_masks':text_masks,'_root':root,'_bindings':native_bindings,'_reader':reader,'_by_order':by_order,'_display_to_page':inverse(extraction['coordinate_space']['rotation_matrix'])}

def clipping_scene(plan):
    if not plan['active']:return None
    return plan['_definitions'],plan['_events'],plan['_text_masks']

def install_resources(defs,key,plan,page_to_component,figure_clip,owners,selected):
    if not plan['active']:return {'cache':{},'copied':set(),'mask_cache':{}}
    runtime={'cache':{},'copied':set(),'mask_cache':{},'defs':defs,'key':key,'plan':plan,'matrix':page_to_component,'clip':figure_clip,'owners':owners,'selected':set(selected),'queue':[]}
    # Keep dependency identities even when the selected component consists
    # solely of mask members. Definitions remain nonpainting SVG resources.
    for native in sorted({plan['primitives'][pid]['native_mask'] for pid in selected if plan['primitives'].get(pid,{}).get('role')=='soft_mask_dependency'}):
        spec=next(v for v in plan['masks'].values() if native in v['native_ids'])
        for child in plan['_definitions'][native]:
            ref=(child.get(XLINK) or child.get('href',''))[1:]
            if ref:runtime['queue'].append(ref)
        _copy_pending(runtime,spec)
    return runtime

def _clone(node,rt,mask_spec=None):
    attrs={};key=rt['key'];plan=rt['plan'];prefix=key+'-comp-resource-'
    for name,value in node.attrib.items():
        if name=='id':value=prefix+value
        elif name in [XLINK,'href'] and value.startswith('#'):
            rt['queue'].append(value[1:]);value='#'+prefix+value[1:];name='href'
        else:
            refs=re.findall(r'url\(#([^()]+)\)',value)
            rt['queue'].extend(refs)
            for ref in refs:value=value.replace('url(#'+ref+')','url(#'+prefix+ref+')')
        attrs[name]=value
    if tag(node)=='rect' and '%' in (attrs.get('width','')+attrs.get('height','')):
        vb=list(map(float,plan['_root'].get('viewBox').split()));attrs.update(x=number(vb[0]),y=number(vb[1]),width=number(vb[2]),height=number(vb[3]))
        if mask_spec and mask_spec['mode']=='Luminosity':attrs['fill']='rgb('+number(mask_spec['backdrop'][0]*100)+'%,'+number(mask_spec['backdrop'][0]*100)+'%,'+number(mask_spec['backdrop'][0]*100)+'%)'
    bound=plan['_bindings'].get(id(node))
    result=ET.Element(tag(node),attrs);result.text=node.text
    for c in node:result.append(_clone(c,rt,mask_spec))
    if bound and bound[0] in rt['selected']:
        pid,primary=bound
        if primary:
            marker=ET.Element('g',{'id':key+'-'+pid,'data-primitive-id':pid,'data-component-id':rt['owners'][pid],'data-compositing-role':'soft-mask-dependency'})
            marker.append(result);return marker
        result.set('data-primitive-part',pid)
    return result

def _copy_pending(rt,spec):
    while rt['queue']:
        ref=rt['queue'].pop(0)
        if ref in rt['copied']:continue
        original=rt['plan']['_definitions'].get(ref)
        if original is None:raise CompositingError('COMPOSITING_RESOURCE_REFERENCE_MISSING')
        rt['copied'].update(n.get('id') for n in original.iter() if n.get('id'));rt['defs'].append(_clone(original,rt,spec))

def mask_reference(rt,token,frames):
    spec=rt['plan']['masks'][token];references=[r for r in frames if r in spec['native_ids']]
    if len(references)!=1:raise CompositingError('SMASK_INSTANCE_FRAME_UNVERIFIED')
    ref=references[0];world=frames[ref];cache=(token,ref,tuple(world))
    if cache in rt['mask_cache']:return rt['mask_cache'][cache]
    name=rt['key']+'-comp-mask-'+sha256(str(cache).encode()).hexdigest()[:18];x,y,w,h=rt['clip'];m=ET.SubElement(rt['defs'],'mask',{'id':name,'maskUnits':'userSpaceOnUse','maskContentUnits':'userSpaceOnUse','x':number(x),'y':number(y),'width':number(w),'height':number(h),'mask-type':'alpha' if spec['mode']=='Alpha' else 'luminance','color-interpolation':'sRGB'})
    g=ET.SubElement(m,'g',{'transform':'matrix('+numbers(compose(rt['matrix'],compose(rt['plan']['_display_to_page'],world)))+')'})
    for child in rt['plan']['_definitions'][ref]:g.append(_clone(child,rt,spec))
    _copy_pending(rt,spec);rt['mask_cache'][cache]=name;return name

def compositing_parent(root,rt,role):
    if not rt.get('plan'):return root
    p=rt['plan'];parent=root
    for f in role['groups']:
        if f not in rt['cache']:
            call=p['calls'][f];info=p['groups'][f];attrs={'data-pdf-transparency-group':f,'data-pdf-isolated':str(info['isolated']).lower(),'opacity':number(call['ca'])};styles=[]
            if info['isolated']:styles.append('isolation:isolate')
            if call['blend']!='normal':styles.append('mix-blend-mode:'+call['blend'])
            if styles:attrs['style']=';'.join(styles)
            if call['mask']:attrs['mask']='url(#'+mask_reference(rt,call['mask'],role['mask_frames'])+')'
            group=ET.SubElement(parent,'g',attrs)
            # A Form's own BBox clips its composited result, including images.
            form=p['forms'][f];box=form['native_bbox'];cpid=rt['key']+'-comp-formclip-'+f;cp=ET.SubElement(rt['defs'],'clipPath',{'id':cpid});ET.SubElement(cp,'rect',{'x':number(box[0]),'y':number(box[1]),'width':number(box[2]-box[0]),'height':number(box[3]-box[1]),'transform':'matrix('+numbers(compose(rt['matrix'],form['form_to_page_matrix']))+')'});group=ET.SubElement(group,'g',{'clip-path':'url(#'+cpid+')'});rt['cache'][f]=group
        parent=rt['cache'][f]
    state=role['state'];attrs={}
    if state['blend']!='normal':attrs['style']='mix-blend-mode:'+state['blend']
    if state['mask']:attrs['mask']='url(#'+mask_reference(rt,state['mask'],role['mask_frames'])+')'
    return ET.SubElement(parent,'g',attrs) if attrs else parent

def stencil_data(primitive,plan):
    image=obj(plan['_reader'],primitive['xref'])
    if not flag(image.get('/ImageMask',False)) or int(image.get('/BitsPerComponent',1))!=1:raise CompositingError('STENCIL_BITS_UNSUPPORTED')
    decode=list(map(float,image.get('/Decode',[0,1])))
    if decode not in [[0,1],[1,0]]:raise CompositingError('STENCIL_DECODE_UNSUPPORTED')
    w,h=int(image['/Width']),int(image['/Height']);data=image.get_data();stride=(w+7)//8
    if min(w,h)<=0 or len(data)!=stride*h:raise CompositingError('STENCIL_STREAM_SIZE_UNVERIFIED')
    bits=np.unpackbits(np.frombuffer(data,dtype=np.uint8).reshape(h,stride),axis=1)[:,:w];on=(bits==0) if decode==[0,1] else (bits==1)
    rgba=np.full((h,w,4),255,np.uint8);rgba[:,:,3]=on.astype(np.uint8)*255;buf=BytesIO();Image.fromarray(rgba,'RGBA').save(buf,format='PNG')
    role=plan['primitives'][primitive['primitive_id']];fill=role['stencil_fill']
    if not (re.fullmatch(r'#[0-9a-fA-F]{6}',fill) or fill=='black'):raise CompositingError('STENCIL_PAINT_COLOR_UNSUPPORTED')
    return buf.getvalue(),{'status':'verified_original_stencil_bits_decode_and_paint','image_reference':primitive['xref'],'size':[w,h],'decode':decode,'paint_color':fill,'source_color_operator':role['state']['color_operator'],'painted_pixels':int(on.sum()),'transparent_pixels':int((~on).sum()),'alpha_sha256':sha256(rgba[:,:,3].tobytes()).hexdigest(),'interpolate':flag(image.get('/Interpolate',False))}

def render_stencil(parent,defs,key,p,style,plan,page_to_component,data_uri):
    data,proof=stencil_data(p,plan);name=key+'-'+p['primitive_id']+'-stencil';m=ET.SubElement(defs,'mask',{'id':name,'maskUnits':'userSpaceOnUse','maskContentUnits':'userSpaceOnUse','x':'0','y':'0','width':'1','height':'1','mask-type':'alpha'});ET.SubElement(m,'image',{'width':'1','height':'1','preserveAspectRatio':'none','href':data_uri('image/png',data),'style':'image-rendering:'+('auto' if proof['interpolate'] else 'pixelated')});node=ET.SubElement(parent,'g',{**style,'data-compositing-role':'stencil'});ET.SubElement(node,'rect',{'x':'0','y':'0','width':'1','height':'1','fill':proof['paint_color'],'transform':'matrix('+numbers(compose(page_to_component,p['transform']))+')','mask':'url(#'+name+')'});return proof

def source_binding(primitive,plan):
    role=plan['primitives'].get(primitive['primitive_id'])
    if role and role.get('operation_ids') and not primitive.get('source',{}).get('raw_operator_ids'):
        return {**primitive,'source':{**primitive['source'],'raw_operator_ids':role['operation_ids']}}
    return primitive

def public_proof(plan,ids):
    selected=set(ids)
    incomplete={f:sorted(pid for pid,role in plan['primitives'].items() if f in role.get('groups',[]) and pid not in selected) for f,info in plan['groups'].items() if info['transparent']}
    return {'dependency_only':bool(ids) and all(plan['primitives'].get(pid,{}).get('role')=='soft_mask_dependency' for pid in ids),'partial_transparency_group_projection':{f:v for f,v in incomplete.items() if v},'status':plan['status'],'source_pdf_sha256':plan['pdf_sha256'],'page':plan['page'],'native_svg_sha256':plan['native_svg_sha256'],'primitives':{k:plan['primitives'][k] for k in ids if k in plan['primitives']},'transparency_groups':{k:{**v,'caller':plan['calls'][k]} for k,v in plan['groups'].items() if v['transparent']},'form_soft_masks':plan['masks'],'assembly_requires_shared_group_boundaries':any(plan['groups'][k]['transparent'] for k in plan['groups']),'backdrop_dependent_blends':any(v.get('state',{}).get('blend','normal')!='normal' for k,v in plan['primitives'].items() if k in ids)}


def canonical(node):
    return (tag(node),tuple(sorted(node.attrib.items())),(node.text or '').strip(),tuple(canonical(c) for c in node))

def audit_compositing(root,entry,extraction,geometry,plan):
    """Verify actual scopes/resources against source PDF; metadata is not truth."""
    if not plan['active']:return []
    errors=[];ids=[p['primitive_id'] for p in geometry['primitives']];owners={p['primitive_id']:p['owner_component_id'] for p in geometry['primitives']};lookup={p['primitive_id']:p for p in extraction['primitives']};key=entry['component_id'];m=geometry['page_to_component_matrix'];x,y=entry['figure_bbox'][:2];canvas=extraction['figure']['normalization']['reference_bbox_pt'];expected=ET.Element('g');defs=ET.Element('defs');rt=install_resources(defs,key,plan,m,[-x,-y,canvas[2],canvas[3]],owners,ids)
    for pid in sorted(ids,key=lambda k:(min(plan['primitives'].get(k,{}).get('paint_orders',[10**20])),k)):
        role=plan['primitives'].get(pid)
        if role and role['role']!='soft_mask_dependency':
            parent=compositing_parent(expected,rt,role)
            if role['role']=='stencil':
                from base64 import b64encode
                style={'id':key+'-'+pid,'data-primitive-id':pid,'data-component-id':owners[pid],'opacity':number(role['state']['ca'])}
                render_stencil(parent,defs,key,lookup[pid],style,plan,m,lambda mime,data:'data:'+mime+';base64,'+b64encode(data).decode())
    actual_ids={n.get('id'):n for n in root.iter() if n.get('id')}
    for n in defs:
        name=n.get('id');a=actual_ids.get(name)
        if a is None or canonical(a)!=canonical(n):errors.append((name or '?')+' source compositing resource mismatch')
    actual_groups=[n for n in root.iter() if n.get('data-pdf-transparency-group')]
    for n in expected.iter():
        f=n.get('data-pdf-transparency-group')
        if not f:continue
        matching=[a for a in actual_groups if a.get('data-pdf-transparency-group')==f]
        if len(matching)!=1 or matching[0].attrib!=n.attrib:errors.append(f+' group alpha/blend/isolation mismatch')
    parents={n:g for g in root.iter() for n in g};nodes={n.get('data-primitive-id'):n for n in root.iter() if n.get('data-primitive-id')}
    for pid in ids:
        role=plan['primitives'].get(pid);node=nodes.get(pid)
        if role is None or node is None:continue
        if role['role']=='soft_mask_dependency':
            cursor=node;inside=False
            while cursor in parents:
                cursor=parents[cursor];inside|=tag(cursor)=='defs'
            if not inside or node.get('data-compositing-role')!='soft-mask-dependency':errors.append(pid+' mask dependency painted as content')
            continue
        chain=[];masks=[];blends=[];cursor=node
        while cursor in parents:
            cursor=parents[cursor]
            if cursor.get('data-pdf-transparency-group'):chain.append(cursor.get('data-pdf-transparency-group'));continue
            mask=reference(cursor.get('mask'))
            if mask and mask.startswith(key+'-comp-mask-'):masks.append(mask)
            bm=re.search(r'(?:^|;)mix-blend-mode:([^;]+)',cursor.get('style',''))
            if bm:blends.append(bm[1])
        if list(reversed(chain))!=role['groups']:errors.append(pid+' transparency ancestry mismatch')
        want=[mask_reference(rt,role['state']['mask'],role['mask_frames'])] if role['state']['mask'] else []
        if masks!=want:errors.append(pid+' per-object soft mask mismatch')
        if blends!=([role['state']['blend']] if role['state']['blend']!='normal' else []):errors.append(pid+' per-object BM mismatch')
        if role['role']=='stencil':
            wantnode=next(n for n in expected.iter() if n.get('data-primitive-id')==pid)
            if canonical(wantnode)!=canonical(node):errors.append(pid+' stencil bits/Decode/color/alpha/transform mismatch')
    return errors
