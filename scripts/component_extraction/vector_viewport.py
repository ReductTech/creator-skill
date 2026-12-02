"""Bounds of emitted vector paint for a safe standalone SVG viewport.

This never changes extraction/review coordinates or reconstructs PDF semantics.
It follows explicit subpath closure and the recovered native PDF pen space.
Unlinked legacy records keep their original SVG fallback; no CTM is guessed.
"""
from math import copysign, hypot, sqrt
from ..visual_evaluation.coordinate_normalizer import affine


def _roots(a, b, c):
    scale=max(abs(a),abs(b),abs(c))
    if not scale:return []
    a,b,c=a/scale,b/scale,c/scale
    if abs(a)<1e-14:return [-c/b] if b else []
    disc=b*b-4*a*c
    if disc<0:return []
    q=-0.5*(b+copysign(sqrt(disc),b))
    return [q/a,c/q] if q else [0.0]


def _cubic(points,t):
    a,b,c,d=points
    a=[(1-t)*x+t*y for x,y in zip(a,b)]
    b=[(1-t)*x+t*y for x,y in zip(b,c)]
    c=[(1-t)*x+t*y for x,y in zip(c,d)]
    a=[(1-t)*x+t*y for x,y in zip(a,b)]
    b=[(1-t)*x+t*y for x,y in zip(b,c)]
    return [(1-t)*x+t*y for x,y in zip(a,b)]


def _subpaths(drawing,matrix):
    """Preserve D03 closure while mapping each segment into the pen space."""
    from .pdf_path_closure import subpaths
    paths=[]
    try:records=subpaths(drawing)
    except ValueError:return None
    for record in records:
        segments=[]
        for code,*args in record['items']:
            if code=='re':
                x0,y0,x1,y1=args[0];points=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]]
            elif code=='qu':
                ul,ur,ll,lr=args[0];points=[ul,ur,lr,ll]
            else:
                segments.append([affine(p,matrix) for p in args]);continue
            points=[affine(p,matrix) for p in points]
            segments.extend([[p,q] for p,q in zip(points,points[1:]+points[:1])])
        if segments and record['closed'] and segments[-1][-1]!=segments[0][0]:segments.append([segments[-1][-1],segments[0][0]])
        paths.append((segments,record['closed']))
    return paths


def _unit_tangent(segment,at_end):
    p=segment[-1] if at_end else segment[0]
    pairs=((q,p) for q in reversed(segment[:-1])) if at_end else ((p,q) for q in segment[1:])
    for a,b in pairs:
        x,y=b[0]-a[0],b[1]-a[1];length=hypot(x,y)
        if length:return [x/length,y/length]
    return None


def vector_paint_bounds(primitive,matrix,*,page_to_figure=None,figure_to_device=None):
    """Cubic extrema plus a conservative envelope of the actual SVG stroke."""
    drawing=primitive.get('raw_drawing')
    if not drawing:return None
    if primitive.get('stroke') and drawing.get('pdf_stroke_state'):
        from .pdf_stroke_state import stroke_space,transformed_drawing
        from ..visual_evaluation.coordinate_normalizer import map_box
        pen=stroke_space(drawing,matrix,page_to_figure or [1,0,0,1,0,0],figure_to_device)
        native=transformed_drawing(drawing,pen['path_matrix']);native.pop('pdf_stroke_state',None)
        native.update(lineCap=[pen['cap']]*3,lineJoin=pen['join'],miterLimit=pen['miter_limit'])
        bounds=vector_paint_bounds({**primitive,'raw_drawing':native,'stroke_width':pen['width']},[1,0,0,1,0,0])
        return map_box(bounds,lambda p:affine(p,pen['transform'])) if bounds else None
    paths=_subpaths(drawing,matrix)
    if paths is None:return None  # The exporter already reports unsupported path records.
    points=[]
    for segments,_ in paths:
        for segment in segments:
            points.extend([segment[0],segment[-1]])
            if len(segment)==4:
                for axis in range(2):
                    a,b,c,d=[p[axis] for p in segment]
                    for t in _roots(-a+3*b-3*c+d,2*(a-2*b+c),b-a):
                        if 0<t<1:points.append(_cubic(segment,t))
    if not points:return None
    bounds=[min(p[0] for p in points),min(p[1] for p in points),max(p[0] for p in points),max(p[1] for p in points)]
    if not primitive.get('stroke'):return bounds
    width=primitive.get('stroke_width');radius=max(0,float(width if width is not None else 1))/2
    if not radius:return bounds  # Only legacy records lack a declared device pen.
    bounds=[bounds[0]-radius,bounds[1]-radius,bounds[2]+radius,bounds[3]+radius]
    extra=[];caps=drawing.get('lineCap') or [0];join=int(drawing.get('lineJoin') or 0)
    for segments,closed in paths:
        # Zero-length segments do not erase the join between their neighbors.
        segments=[s for s in segments if _unit_tangent(s,False) is not None]
        if not segments:continue
        if not closed and int(caps[0])==2:
            for segment,at_end in [(segments[0],False),(segments[-1],True)]:
                u=_unit_tangent(segment,at_end)
                if u:
                    p=segment[-1] if at_end else segment[0];sign=1 if at_end else -1
                    for side in (-1,1):extra.append([p[0]+radius*(sign*u[0]-side*u[1]),p[1]+radius*(sign*u[1]+side*u[0])])
        if join==0:
            pairs=list(zip(segments,segments[1:]))
            if closed:pairs.append((segments[-1],segments[0]))
            for left,right in pairs:
                u,v=_unit_tangent(left,True),_unit_tangent(right,False)
                if not u or not v:continue
                den=1+u[0]*v[0]+u[1]*v[1]
                if den<=1e-14:continue
                dx,dy=-(u[1]+v[1])/den,(u[0]+v[0])/den
                # Source PDF M (default 10) when recovered, legacy SVG 4 otherwise.
                if hypot(dx,dy)<=float(drawing.get('miterLimit',4))*(1+1e-12):
                    p=left[-1]
                    for side in (-1,1):extra.append([p[0]+side*radius*dx,p[1]+side*radius*dy])
    if extra:bounds=[min(bounds[0],min(p[0] for p in extra)),min(bounds[1],min(p[1] for p in extra)),max(bounds[2],max(p[0] for p in extra)),max(bounds[3],max(p[1] for p in extra))]
    return bounds


def expand_vector_viewbox(viewbox,primitives,matrix,figure_clip,*,page_to_figure=None,figure_to_device=None):
    """Only expand the existing viewport; preserve its origin mapping and units."""
    x,y,w,h=viewbox;bounds=[x,y,x+w,y+h]
    cx,cy,cw,ch=figure_clip
    for primitive in primitives:
        b=vector_paint_bounds(primitive,matrix,page_to_figure=page_to_figure,figure_to_device=figure_to_device)
        if b is None:continue
        # Keep the existing root figure clip. Out-of-crop source geometry must
        # not create an arbitrarily large viewport or remove the original clip.
        b=[max(b[0],cx),max(b[1],cy),min(b[2],cx+cw),min(b[3],cy+ch)]
        if b[2]<b[0] or b[3]<b[1]:continue
        guard=max(0.5,1e-9*max(1,*(abs(v) for v in b)))
        bounds=[min(bounds[0],b[0]-guard),min(bounds[1],b[1]-guard),max(bounds[2],b[2]+guard),max(bounds[3],b[3]+guard)]
    return [bounds[0],bounds[1],bounds[2]-bounds[0],bounds[3]-bounds[1]]
