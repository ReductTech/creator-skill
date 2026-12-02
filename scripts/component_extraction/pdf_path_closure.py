"""Recover per-subpath closure from existing scoped PDF operator provenance.

No extraction record, fingerprint, identity, coordinate map or paint style is
changed. Source points are used only to align subpaths; repaired commands reuse
MuPDF's archived normalized points, never newly rounded replacement geometry.
"""
from copy import deepcopy
from hashlib import sha256
import json,math
from pathlib import Path
from .pdf_operations import inventory,PATH_PAINT
from ..visual_evaluation.coordinate_normalizer import affine,compose


def subpaths(drawing):
    if 'pdf_subpaths' in drawing:return drawing['pdf_subpaths']
    result=[];current=None;end=None
    for item in drawing['items']:
        code,*args=item
        if code in ('re','qu'):
            current=None;end=None;result.append({'items':[item],'closed':True})
        elif code in ('l','c'):
            if current is None or end!=args[0]:
                current={'items':[],'closed':False};result.append(current)
            current['items'].append(item);end=args[-1]
        else:raise ValueError('Unsupported vector path record '+str(code))
    # Legacy API has evidence for the final subpath only. It says nothing about
    # earlier subpaths. Endpoint equality is NEVER evidence of closure.
    if current is not None and drawing.get('closePath'):current['closed']=True
    return result


def _vertices(items):
    out=[]
    for code,*args in items:
        if code=='re':
            x0,y0,x1,y1=args[0];out.extend([[x0,y0],[x1,y0],[x1,y1],[x0,y1]])
        elif code=='qu':out.extend(args[0])
        elif code in ('l','c'):out.extend(args)
    return out


def closure_index(extraction,source_root,source_pdf=None):
    paths=[source_pdf,extraction['source'].get('file'),Path(source_root)/'source.pdf']
    actual=None
    for candidate in paths:
        if candidate and Path(candidate).is_file() and sha256(Path(candidate).read_bytes()).hexdigest()==extraction['source']['sha256']:
            actual=Path(candidate);break
    if actual:
        report=inventory(actual,extraction['source']['page'],extraction['coordinate_space']['pdf_to_unrotated_matrix'],extraction['figure']['normalization']['raw_to_figure_matrix'])
        basis='original_pdf_sha256_verified'
    else:
        path=Path(source_root)/extraction.get('artifacts',{}).get('operations','pdf_operations.json')
        if not path.is_file():return {}
        report=json.loads(path.read_bytes().decode('utf-8'));basis='existing_runtime_validated_operator_record'
    from .pdf_stroke_state import paint_states
    strokes=paint_states(report,actual)
    frames={};index={};to_page=extraction['coordinate_space']['pdf_to_unrotated_matrix']
    native_frames={}
    def trace(frame,row,matrix):
        code=row['operator'];args=row['operands']
        point=lambda a:affine(a,matrix)
        def start(p):
            child={'items':[],'closed':False,'start':p,'close_operator_ids':[]};frame['paths'].append(child);frame['current']=child;frame['point']=p;return child
        def active():
            child=frame['current']
            if child is not None and child['closed']:child=start(frame['point'])
            return child
        def close():
            child=frame['current']
            if child is not None:
                if not child['closed'] and frame['point']!=child['start']:
                    child['items'].append(['l',frame['point'],child['start']]);child['implicit_closing_line']=True
                child['closed']=True;child['close_operator_ids'].append(row['operation_id']);frame['point']=child['start']
        if code=='m':start(point(args))
        elif code=='l' and frame['current'] is not None:
            child=active();q=point(args);child['items'].append(['l',frame['point'],q]);frame['point']=q
        elif code in ('c','v','y') and frame['current'] is not None:
            child=active();q=[point(args[n:n+2]) for n in range(0,len(args),2)];begin=frame['point']
            if code=='v':q=[begin,*q]
            elif code=='y':q=[q[0],q[1],q[1]]
            child['items'].append(['c',begin,*q]);frame['point']=q[-1]
        elif code=='re':
            x,y,w,h=args;p=[point(a) for a in [[x,y],[x+w,y],[x+w,y+h],[x,y+h]]];child=start(p[0]);child['items']=[['l',a,b] for a,b in zip(p,p[1:]+p[:1])];child['closed']=True;child['rectangle_operator_id']=row['operation_id'];frame['point']=p[0]
        elif code=='h':close()
        elif code in PATH_PAINT or code=='n':
            if code in ('s','b','b*'):close()
            paths=deepcopy([p for p in frame['paths'] if p['items']])
            frame.update(paths=[],current=None,point=None)
            return paths
    for row in report['operations']:
        key=row.get('form_instance_id');empty=lambda:{'paths':[],'current':None,'point':None}
        frame=frames.setdefault(key,empty());native=native_frames.setdefault(key,empty())
        code=row['operator'];matrix=compose(to_page,row['native_ctm'])
        paths=trace(frame,row,matrix);native_paths=trace(native,row,[1,0,0,1,0,0])
        if code in PATH_PAINT:
            alternate=deepcopy(native_paths)
            for child in alternate:
                child['start']=affine(child['start'],matrix)
                child['items']=[[kind,*[affine(p,matrix) for p in points]] for kind,*points in child['items']]
            index[row['operation_id']]={'operator':code,'subpaths':paths,'basis':basis,'paint_ctm_subpaths':alternate}
            if row['operation_id'] in strokes:
                state=strokes[row['operation_id']]
                index[row['operation_id']]['stroke_state']={**state,'paint_to_page_matrix':matrix,'basis':basis}

    return index


def attach_closure(drawing,primitive,index):
    candidates=[(key,index[key]) for key in primitive.get('source',{}).get('raw_operator_ids') or [] if key in index]
    if not candidates:return drawing
    # For a merged fill+stroke record, stroke semantics determine whether a
    # path must remain open. Fill implicitly closes without needing SVG Z.
    strokes=[c for c in candidates if c[1]['operator'] in ('S','s','B','B*','b','b*')]
    key,record=(strokes or candidates)[-1];native=record['subpaths'];normal=subpaths(drawing)
    pool=list(dict.fromkeys(tuple(p) for p in _vertices(drawing['items'])))
    def snap(p):
        distances=sorted((math.dist(p,q),q) for q in pool)
        if not distances:raise ValueError('PDF closure provenance has no normalized geometry')
        magnitude=max(1,*(abs(v) for v in p));tolerance=max(1e-5,16*2**(math.floor(math.log2(magnitude))-23))
        if distances[0][0]>tolerance:raise ValueError('PDF closure provenance does not match normalized path geometry')
        if len(distances)>1 and distances[0][1]!=distances[1][1] and abs(distances[1][0]-distances[0][0])<1e-12:
            raise ValueError('Ambiguous PDF closure to normalized-geometry correspondence')
        return list(distances[0][1])
    # CTM may change after constructing the path. Accept an alternative only
    # when every literal source point matches the already archived geometry;
    # keep the same strict tolerance and refuse arbitrary mismatches.
    def verified(paths):
        try:
            for child in paths:
                for p in _vertices(child['items']):snap(p)
            return True
        except ValueError:return False
    paint_ctm_reconciled=False
    alternate=record.get('paint_ctm_subpaths')
    if not verified(native) and alternate and verified(alternate):
        native=alternate;paint_ctm_reconciled=True
    repaired=[]
    for n,src in enumerate(native):
        # Verify source-to-record geometry even when only closure flags change.
        for p in _vertices(src['items']):snap(p)
        matched=len(native)==len(normal)
        if matched:
            a=_vertices(src['items']);b=_vertices(normal[n]['items']);matched=bool(a and b) and all(snap(p) in [list(q) for q in b] for p in a)
        if matched and not (not src['closed'] and normal[n]['items'][0][0] in ('re','qu')):
            items=deepcopy(normal[n]['items'])
        else:items=[[code,*[snap(p) for p in points]] for code,*points in src['items']]
        repaired.append({'items':items,'closed':src['closed']})
    result={**drawing,'pdf_subpaths':repaired,'closure_proof':{'paint_operator_id':key,'paint_operator':record['operator'],'basis':record['basis'],'closed':[s['closed'] for s in native],'close_operator_ids':[s['close_operator_ids'] for s in native]}}
    if paint_ctm_reconciled:result['closure_proof']['paint_ctm_reconciled_against_archived_geometry']=True
    if record.get('stroke_state'):result['pdf_stroke_state']=record['stroke_state']
    return result
