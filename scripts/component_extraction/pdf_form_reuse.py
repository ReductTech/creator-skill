"""Conservative original-Form evidence for states geometric canonicalization rejects.

This path never broadens geometric equivalence. It requires the same original
PDF object, paint operation, resource graph, effective state, non-cutting clips,
and uncanonicalized geometry within the existing fixed tolerance.
"""
from copy import deepcopy
from hashlib import sha256
from pathlib import Path
import json

import pymupdf
from pypdf import PdfReader
from pypdf.generic import IndirectObject, StreamObject

from .pdf_operations import inventory, operand, PATH_PAINT
from ..visual_evaluation.pdf_extractor import serial


def stable(value):
    return json.dumps(value, sort_keys=True, separators=(',', ':'))


def dependency(value, active=()):
    if isinstance(value, IndirectObject):
        key=(value.idnum,value.generation)
        if key in active:return {'cycle':key}
        return {'reference':key,'object':dependency(value.get_object(),(*active,key))}
    if isinstance(value, dict):
        result={str(k):dependency(v,active) for k,v in value.items()
                if str(k) not in ('/Length','/Filter','/DecodeParms')}
        if isinstance(value,StreamObject):
            result['decoded_stream_sha256']=sha256(value.get_data()).hexdigest()
        return result
    if isinstance(value,(list,tuple)):return [dependency(v,active) for v in value]
    return operand(value)


class FormEvidence:
    def __init__(self, extraction):
        self.extraction=extraction
        self.error=None
        try:
            path=Path(extraction['source']['file'])
            if sha256(path.read_bytes()).hexdigest()!=extraction['source']['sha256']:
                raise ValueError('Original PDF SHA-256 mismatch')
            self.reader=PdfReader(path)
            self.page=self.reader.pages[extraction['source']['page']-1]
            trace=inventory(path,extraction['source']['page'],
                extraction['coordinate_space']['pdf_to_unrotated_matrix'],
                extraction['figure']['normalization']['raw_to_figure_matrix'])
            self.forms={f['instance_id']:f for f in trace['forms']}
            self.ops={o['operation_id']:o for o in trace['operations']}
            self.states={}
            frames={None:({},[])}
            for row in trace['operations']:
                state,stack=frames[row['form_instance_id']]
                self.states[row['operation_id']]=deepcopy(state)
                code=row['operator'];args=row['operands']
                if code=='q':stack.append(deepcopy(state))
                elif code=='Q':
                    if not stack:raise ValueError('Unbalanced graphics state')
                    state=stack.pop()
                elif code in ('g','rg','k'):state['fill']=[code,args]
                elif code in ('G','RG','K'):state['stroke']=[code,args]
                elif code in ('cs','CS','sc','SC','scn','SCN','w','J','j','M','d','ri','i'):
                    state[code]=args
                elif code=='gs':
                    resources=self.resources(row['form_instance_id'])
                    gs=resources['/ExtGState'][args[0]].get_object()
                    state.setdefault('ExtGState',{}).update(dependency(gs))
                elif code in ('BX','EX') or (code=='BDC' and args and args[0]=='/OC'):
                    # Optional content, compatibility and shading contexts are not
                    # proven by this narrowly scoped fallback.
                    state.setdefault('unsupported_context',[]).append([code,args])
                if 'form_child_id' in row:frames[row['form_child_id']]=(deepcopy(state),[])
                frames[row['form_instance_id']]=(state,stack)
            with pymupdf.open(path) as doc:
                self.native={d['seqno']:serial(d) for d in doc[extraction['source']['page']-1].get_drawings(extended=True) if 'seqno' in d}
        except (OSError,ValueError,KeyError,RuntimeError) as error:
            self.error=str(error)

    def reference(self, form_id):
        f=self.forms[form_id]
        row=self.ops[f['invocation_operation_id']]
        resources=self.resources(f['parent_id'])
        return resources['/XObject'].get_object().raw_get(row['resource']['name'])

    def resources(self, form_id):
        if form_id is None:return self.page['/Resources'].get_object()
        ref=self.reference(form_id)
        obj=ref.get_object()
        if '/Resources' in obj:return obj['/Resources'].get_object()
        return self.resources(self.forms[form_id]['parent_id'])

    def prove(self, parts, lookup, path_contours, style, eps):
        if self.error:return {'verified':False,'reason':self.error}
        if not parts:return {'verified':False,'reason':'No vector parts'}
        try:
            origin=[min(p['figure_coordinates']['bbox'][i] for p in parts) for i in (0,1)]
            layers=[];identities=[];clips=[];invocations=[]
            for p in sorted(parts,key=lambda p:(p.get('paint_order') or 0,p['primitive_id'])):
                if p.get('raw_drawing')!=self.native.get(p['source'].get('sequence')):
                    raise ValueError('Vector record differs from original PDF drawing')
                ids=p['source'].get('raw_operator_ids',[])
                if len(ids)!=1:raise ValueError('Ambiguous original paint operation')
                op=self.ops[ids[0]];fid=op.get('form_instance_id')
                if not fid or op['operator'] not in PATH_PAINT:
                    raise ValueError('Not an original Form vector paint operation')
                if p['source'].get('form_instance_lineage',[None])[0]!=fid:
                    raise ValueError('Form invocation association differs')
                ref=self.reference(fid);obj=ref.get_object();state=self.states[ids[0]]
                invocations.append({**self.forms[fid],'generation':ref.generation,'paint_operation_id':ids[0]})
                if state.get('unsupported_context'):raise ValueError('Unproven optional/compatibility/shading context')
                gs=state.get('ExtGState',{})
                if any(k in gs for k in ('/SMask','/TR','/TR2','/HT')):
                    raise ValueError('Unproven graphics-state mask/transfer/halftone')
                if any(gs.get(k,1)!=1 for k in ('/ca','/CA')) or gs.get('/BM','/Normal')!='/Normal':
                    raise ValueError('Backdrop-dependent transparency context')
                inherited=[];ancestor=p.get('parent_id')
                while ancestor:
                    scope=lookup[ancestor];raw=scope.get('raw_drawing',{})
                    if scope['element_type']=='clip':
                        cs=path_contours(raw,[1,0,0,1,0,0],[0,0])
                        if len(cs)!=1 or cs[0]['kind'] not in ('polygon','polyline'):
                            raise ValueError('Non-convex or curved clip not proven non-cutting')
                        vertices=cs[0]['points']
                        if len(vertices)>1 and vertices[0]==vertices[-1]:vertices=vertices[:-1]
                        turns=[]
                        for a,b,c in zip(vertices,vertices[1:]+vertices[:1],vertices[2:]+vertices[:2]):
                            turns.append((b[0]-a[0])*(c[1]-b[1])-(b[1]-a[1])*(c[0]-b[0]))
                        if len(vertices)<3 or not (all(v>=0 for v in turns) or all(v<=0 for v in turns)):
                            raise ValueError('Non-convex clip not proven non-cutting')
                        x0,y0,x1,y1=p['bbox'];margin=(p.get('stroke_width') or 0)/2
                        for point in [(x0-margin,y0-margin),(x1+margin,y0-margin),(x1+margin,y1+margin),(x0-margin,y1+margin)]:
                            crosses=[((b[0]-a[0])*(point[1]-a[1])-(b[1]-a[1])*(point[0]-a[0]))/max(1e-30,((b[0]-a[0])**2+(b[1]-a[1])**2)**.5)
                                     for a,b in zip(vertices,vertices[1:]+vertices[:1])]
                            if not (min(crosses)>=-eps or max(crosses)<=eps):
                                raise ValueError('Clip may cut painted geometry')
                        clips.append({'primitive_id':scope['primitive_id'],'proof':'convex clip contains painted bounds including stroke'})
                    elif scope['element_type']=='group':
                        group={k:raw.get(k) for k in ('isolated','knockout','blendmode','opacity')}
                        if group['blendmode'] not in (None,'Normal') or group['opacity'] not in (None,1) or group['knockout']:
                            raise ValueError('Backdrop-dependent group')
                        inherited.append(group)
                    ancestor=scope.get('parent_id')
                identity={'pdf_sha256':self.extraction['source']['sha256'],
                    'form_reference':[ref.idnum,ref.generation],
                    'decoded_stream_sha256':sha256(obj.get_data()).hexdigest(),
                    'resource_dependencies_sha256':sha256(stable(dependency(self.resources(fid))).encode()).hexdigest(),
                    'form_dictionary_sha256':sha256(stable(dependency(ref)).encode()).hexdigest(),
                    'paint_stream_ordinal':op['stream_ordinal'],'operator':op['operator'],
                    'effective_graphics_state':state}
                identities.append(identity)
                layers.append({'style':style(p),'inherited_groups':inherited,
                    'contours':path_contours(p['raw_drawing'],self.extraction['figure']['normalization']['raw_to_figure_matrix'],origin)})
            return {'verified':True,'identities':identities,'layers':layers,
                'invocations':invocations,'noncutting_clip_evidence':clips,'policy':'same original resource and paint state; original traversal/closure/winding retained'}
        except (OSError,ValueError,KeyError,RuntimeError) as error:
            return {'verified':False,'reason':str(error)}
