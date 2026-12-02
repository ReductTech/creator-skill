"""D16 image provenance: binary32 operation envelopes plus exact source reread.

No position is rounded or corrected. A stored matrix must equal the independently
read original MuPDF instance, and the original PDF operation chain must enclose
that matrix and its image-square geometry. Interval width follows actual scalar
loads/multiplies/adds, never a page-wide or device-pixel tolerance.
"""
import math
import struct
from .pdf_operations import IDENTITY
from ..visual_evaluation.coordinate_normalizer import affine,compose

class PrecisionUnverified(ValueError):pass

def binary32(x):
    try:value=struct.unpack('!f',struct.pack('!f',float(x)))[0]
    except (OverflowError,struct.error):raise PrecisionUnverified('Binary32 overflow')
    if not math.isfinite(value):raise PrecisionUnverified('Nonfinite binary32')
    return value

def loaded(x):
    x=float(x)
    if not math.isfinite(x):raise PrecisionUnverified('Nonfinite source coefficient')
    if x==0:return (0.,0.)
    # One outward binary64 ulp encloses conversion of a PDF decimal to the
    # inventory's binary64 value, including a binary32 halfway double-round.
    lo=math.nextafter(x,-math.inf);hi=math.nextafter(x,math.inf)
    return (min(lo,binary32(lo)),max(hi,binary32(hi)))

def rounded(lo,hi):
    # Include exact/double arithmetic and correctly rounded binary32 arithmetic.
    # Directed binary64 endpoints also cover the interpreter's endpoint math.
    if lo==hi==0:return (0.,0.)
    lo=math.nextafter(lo,-math.inf);hi=math.nextafter(hi,math.inf)
    return (min(lo,binary32(lo)),max(hi,binary32(hi)))

def add(x,y):return rounded(x[0]+y[0],x[1]+y[1])
def neg(x):return (-x[1],-x[0])
def mul(x,y):
    if x==(0.,0.) or y==(0.,0.):return (0.,0.)
    v=[a*b for a in x for b in y];return rounded(min(v),max(v))
def matrix(values):
    if len(values)!=6:raise PrecisionUnverified('Not a six-coefficient affine matrix')
    return [loaded(v) for v in values]
def concatenate(outer,inner):
    a,b,c,d,e,f=outer;g,h,i,j,x,y=inner
    return [add(mul(a,g),mul(c,h)),add(mul(b,g),mul(d,h)),
            add(mul(a,i),mul(c,j)),add(mul(b,i),mul(d,j)),
            add(add(mul(a,x),mul(c,y)),e),add(add(mul(b,x),mul(d,y)),f)]
def page_envelope(reader,page_number):
    p=reader.pages[page_number-1];c=p.cropbox;m=p.mediabox;u=loaded(p.get('/UserUnit',1))
    if u[0]<=0:raise PrecisionUnverified('Invalid page unit')
    left=loaded(max(float(c.left),float(m.left)));top=loaded(min(float(c.top),float(m.top)))
    return [u,(0.,0.),(0.,0.),neg(u),neg(mul(left,u)),mul(top,u)]

def operation_envelopes(reader,page_number,report):
    states={None:page_envelope(reader,page_number)};stacks={None:[]};result={}
    for op in report['operations']:
        scope=op['form_instance_id']
        if scope not in states:raise PrecisionUnverified('Missing Form provenance')
        current=states[scope];code=op['operator']
        if code=='q':stacks[scope].append(current)
        elif code=='Q' and stacks[scope]:states[scope]=stacks[scope].pop()
        elif code=='cm':states[scope]=concatenate(current,matrix(op['operands']))
        elif code=='Do':
            if op.get('resource',{}).get('subtype')=='/Image':
                result[op['operation_id']]=concatenate(current,matrix([1,0,0,-1,0,1]))
            elif 'form_child_id' in op:
                obj=reader.get_object(op['resource']['xref']);child=op['form_child_id'];states[child]=concatenate(current,matrix(obj.get('/Matrix',IDENTITY)));stacks[child]=[]
    return result

def source_instances(pdf,page_number):
    import pymupdf
    from pypdf import PdfReader
    from .pdf_operations import inventory
    with pymupdf.open(pdf) as doc:
        page=doc[page_number-1]
        rows=[dict(row) for row in page.get_image_info(xrefs=True)]
        p=list(page.transformation_matrix)
    report=inventory(pdf,page_number,p,[1,0,0,1,0,0])
    operations=[op for op in report['operations'] if op.get('resource',{}).get('subtype')=='/Image']
    if len(operations)==len(rows):
        envelopes=operation_envelopes(PdfReader(pdf),page_number,report)
        if all(all(lo<=v<=hi for v,(lo,hi) in zip(row['transform'],envelopes[op['operation_id']]))
                for row,op in zip(rows,operations)):
            for row,op in zip(rows,operations):
                row['renderer_reported_xref']=row.get('xref')
                row['xref']=op['resource']['xref']
                row['source_operation_id']=op['operation_id']
    return rows

def exact_instance(primitive,instances):
    values=primitive.get('transform');ordinal=primitive.get('source',{}).get('placement');xref=primitive.get('xref') or primitive.get('source',{}).get('xref')
    if not isinstance(ordinal,int) or not 0<=ordinal<len(instances) or not values or len(values)!=6:return None
    row=instances[ordinal]
    if row.get('xref')!=xref or not all(math.isfinite(v) for v in values):return None
    # JSON's binary64 roundtrip is exact for the original binary32 values.
    # Even a change inside an arithmetic envelope is rejected by this check.
    if list(row['transform'])!=list(values):return None
    return row

def point_bounds(envelope,point):
    x,y=map(loaded,point);a,b,c,d,e,f=envelope
    return [add(add(mul(a,x),mul(c,y)),e),add(add(mul(b,x),mul(d,y)),f)]

def verify_geometry(actual,expected,envelope,page_to_figure,figure_to_device,native_match=True):
    if len(actual)!=6 or any(not math.isfinite(x) for x in actual):return None
    if any(not lo<=v<=hi for v,(lo,hi) in zip(actual,envelope)):return None
    points=[]
    for point in [[0,0],[1,0],[0,1],[1,1]]:
        a=affine(point,actual);e=affine(point,expected);bounds=point_bounds(envelope,point)
        if any(not lo<=v<=hi for v,(lo,hi) in zip(a,bounds)):return None
        af=affine(a,page_to_figure);ef=affine(e,page_to_figure);ad=affine(af,figure_to_device);ed=affine(ef,figure_to_device)
        points.append({'image_unit_point':point,'actual_page_pt':a,'PDF_operation_page_pt':e,'page_point_enclosure':[list(b) for b in bounds],
                       'page_distance_pt':math.dist(a,e),'figure_distance_pt':math.dist(af,ef),'device_distance_px':math.dist(ad,ed)})
    return {'method':'source_native_exact_and_operation_binary32_enclosure_v1' if native_match else 'source_original_PDF_stencil_exact_and_operation_enclosure_v1',
            'record_equals_independent_original_instance':native_match,'record_equals_original_PDF_operation':list(actual)==list(expected),'source_coordinate_values_modified':False,
            'coefficient_enclosures':[list(b) for b in envelope],'corner_geometry':points,
            'maximum_page_displacement_pt':max(p['page_distance_pt'] for p in points),
            'maximum_figure_displacement_pt':max(p['figure_distance_pt'] for p in points),
            'maximum_device_displacement_px':max(p['device_distance_px'] for p in points),
            'domain':'affine image unit square; convexity bounds the whole image by its four vertices',
            'acceptance':'exact original instance AND per-operation enclosures; no fixed coordinate/pixel tolerance'}
