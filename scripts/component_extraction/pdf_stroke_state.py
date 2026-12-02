"""Recover paint-time PDF pen state without changing extraction identities.

Ordinary strokes retain the complete paint CTM. A zero-width PDF pen is
materialized in an explicitly declared device-pixel grid, never in fixed pt.
"""
from copy import deepcopy
import math
from pypdf import PdfReader
from pypdf.generic import IndirectObject
from .component_placement import inverse
from ..visual_evaluation.coordinate_normalizer import compose,affine

STROKES={'S','s','B','B*','b','b*'}
DEFAULT={'width':1.0,'cap':0,'join':0,'miter_limit':10.0,'dash':[],'dash_phase':0.0}
DEFAULT_DEVICE=[4/3,0,0,4/3,0,0]  # declared 96 CSS px/in, DPR 1, PDF pt

def device_matrix(value=None):
    result=list(map(float,DEFAULT_DEVICE if value is None else value))
    if len(result)!=6 or not all(math.isfinite(v) for v in result):raise ValueError('INVALID_STROKE_DEVICE_MATRIX: expected six finite coefficients')
    inverse(result)
    return result

def _resources(reader,scope):
    ref=scope.get('resources_reference')
    if ref:return IndirectObject(ref['xref'],ref.get('generation',0),reader).get_object()
    owner=scope.get('owner',{})
    if owner.get('xref'):
        obj=IndirectObject(owner['xref'],owner.get('generation',0),reader).get_object()
        while obj is not None:
            if '/Resources' in obj:return obj['/Resources']
            obj=obj.get('/Parent');obj=obj.get_object() if obj is not None else None
    return {}

def paint_states(report,pdf=None):
    """q/Q and every Form invocation have independent inherited state."""
    reader=PdfReader(pdf) if pdf else None;frames={None:{'pen':deepcopy(DEFAULT),'stack':[]}};result={}
    for row in report['operations']:
        frame=frames.setdefault(row.get('form_instance_id'),{'pen':deepcopy(DEFAULT),'stack':[]})
        pen=frame['pen'];op=row['operator'];args=row['operands']
        if op=='q':frame['stack'].append(deepcopy(pen))
        elif op=='Q' and frame['stack']:frame['pen']=frame['stack'].pop()
        elif op in ('w','J','j','M') and args:pen[{'w':'width','J':'cap','j':'join','M':'miter_limit'}[op]]=float(args[0])
        elif op=='d':pen.update(dash=list(map(float,args[0])),dash_phase=float(args[1]))
        elif op=='gs' and args:
            if reader is None:pen['unresolved_gs']=row['operation_id']
            else:
                resources=_resources(reader,row['resource_scope']);states=resources.get('/ExtGState',{})
                states=states.get_object() if hasattr(states,'get_object') else states
                state=states.get(args[0],{});state=state.get_object() if hasattr(state,'get_object') else state
                for name,key in [('/LW','width'),('/LC','cap'),('/LJ','join'),('/ML','miter_limit')]:
                    if name in state:pen[key]=float(state[name])
                if '/D' in state:pen.update(dash=list(map(float,state['/D'][0])),dash_phase=float(state['/D'][1]))
        if row.get('form_child_id'):frames[row['form_child_id']]={'pen':deepcopy(frame['pen']),'stack':[]}
        if op in STROKES:
            result[row['operation_id']]={**deepcopy(frame['pen']),'native_ctm':row['native_ctm'],'paint_operator_id':row['operation_id']}
    return result

def conformal_scale(matrix):
    a,b,c,d,*_=matrix;x=a*a+b*b;y=c*c+d*d
    return math.sqrt((x+y)/2) if abs(x-y)<=1e-10*max(1,x,y) and abs(a*c+b*d)<=1e-10*max(1,x,y) else None

def stroke_space(drawing,page_to_component,page_to_figure,figure_to_device=None):
    state=drawing.get('pdf_stroke_state')
    if not state:return None
    if state.get('unresolved_gs'):raise ValueError('STROKE_SOURCE_PDF_REQUIRED: ExtGState cannot be resolved from archived operators alone')
    paint_to_page=state['paint_to_page_matrix'];local_from_page=inverse(paint_to_page)
    target=compose(page_to_component,paint_to_page);width=state['width'];dash=state['dash'];phase=state['dash_phase']
    context=None
    if width==0:
        context=device_matrix(figure_to_device);page_to_device=compose(context,page_to_figure)
        local_from_page=page_to_device;target=compose(page_to_component,inverse(page_to_device));width=1.0
        if dash:
            scale=conformal_scale(compose(page_to_device,paint_to_page))
            if scale is None:raise ValueError('HAIRLINE_DASH_NONCONFORMAL: explicit device-space dash splitting is required; no scalar approximation is emitted')
            dash=[v*scale for v in dash];phase*=scale
    return {'path_matrix':local_from_page,'transform':target,'width':width,'cap':int(state['cap']),'join':int(state['join']),
        'miter_limit':state['miter_limit'],'dash':dash,'dash_phase':phase,'source_state':state,'figure_to_device_matrix':context}

def transformed_drawing(drawing,matrix):
    from .pdf_path_closure import subpaths
    result=[]
    for child in subpaths(drawing):
        items=[]
        for code,*args in child['items']:
            if code=='re':
                x0,y0,x1,y1=args[0];p=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]]
                if args[1]>0:p.reverse()
                items.extend([['l',affine(a,matrix),affine(b,matrix)] for a,b in zip(p,p[1:]+p[:1])])
            elif code=='qu':
                ul,ur,ll,lr=args[0];p=[ul,ur,lr,ll];items.extend([['l',affine(a,matrix),affine(b,matrix)] for a,b in zip(p,p[1:]+p[:1])])
            else:items.append([code,*[affine(p,matrix) for p in args]])
        result.append({'items':items,'closed':child['closed']})
    return {**drawing,'pdf_subpaths':result}
