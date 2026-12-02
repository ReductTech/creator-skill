"""Source-verified PDF Image interpolation hints, bound to a declared device grid.

Only ordinary XObject magnification is adjusted. Stencil rendering is existing
D12 behavior; minification, mixed samplers and unavailable source stay explicit
legacy approximations. Original image bytes and all placement geometry survive.
"""
from pathlib import Path
from hashlib import sha256
import math
from copy import deepcopy
from .pdf_operations import inventory
from .pdf_stroke_state import device_matrix
from ..visual_evaluation.coordinate_normalizer import compose
from .pdf_image_precision import operation_envelopes,source_instances,exact_instance,verify_geometry,PrecisionUnverified

class ImageSamplingError(ValueError):pass

def interpolate(image):
    from pypdf.generic import BooleanObject
    if '/Interpolate' not in image:return False,'pdf_default_false'
    value=image['/Interpolate']
    if not isinstance(value,BooleanObject):return None,'unverified_nonboolean_interpolate'
    return bool(value.value),'explicit_pdf_boolean'

def image_native_to_page(reader,page_number):
    """Image-info coordinates are unrotated effective CropBox points.

    A rotated-page transformation_matrix may omit the CropBox translation;
    derive this source-verification basis from the actual PDF boxes/UserUnit.
    This never changes extracted transforms, existing geometry or clipping.
    """
    page=reader.pages[page_number-1];crop=page.cropbox;media=page.mediabox
    left=max(float(crop.left),float(media.left));top=min(float(crop.top),float(media.top))
    unit=float(page.get('/UserUnit',1))
    if not math.isfinite(unit) or unit<=0:raise ImageSamplingError('IMAGE_SAMPLING_PAGE_UNIT_UNVERIFIED')
    return [unit,0.,0.,-unit,-left*unit,top*unit]

def minimum_sample_scale(matrix,width,height):
    a,b,c,d=matrix[0]/width,matrix[1]/width,matrix[2]/height,matrix[3]/height
    x=a*a+b*b;y=c*c+d*d;z=a*c+b*d
    # det / largest eigenvalue avoids cancellation for highly anisotropic CTMs.
    largest=(x+y+math.hypot(x-y,2*z))/2
    return abs(a*d-b*c)/math.sqrt(largest) if largest>0 else 0.

def sampling_attributes(record):
    return {'image-rendering':'crisp-edges'} if record and record.get('policy')=='crisp_edges_verified_magnification' else {}

def sampling_index(extraction,source_root,source_pdf=None,primitive_ids=None,figure_to_device=None):
    images=[p for p in extraction.get('primitives',[]) if p['element_type']=='image' and p.get('score_eligible') and (primitive_ids is None or p['primitive_id'] in primitive_ids)]
    frame=device_matrix(figure_to_device);result={'schema_version':1,'status':'not_required','figure_to_device_matrix':frame,'primitives':{},'context':'valid only at this actual figure-to-device matrix; resize/zoom requires revalidation'}
    if not images:return result
    source=extraction.get('source',{});file=source_pdf or source.get('file');result['source_pdf_sha256']=source.get('sha256')
    if not file or not Path(file).is_file():
        result.update(status='limited_source_unavailable',primitives={p['primitive_id']:{'status':'limited','policy':'legacy_auto_source_unavailable','limitation':'IMAGE_SAMPLING_SOURCE_UNAVAILABLE'} for p in images});return result
    pdf=Path(file)
    if sha256(pdf.read_bytes()).hexdigest()!=source.get('sha256'):raise ImageSamplingError('IMAGE_SAMPLING_SOURCE_HASH_MISMATCH')
    from pypdf import PdfReader
    reader=PdfReader(pdf);page=int(source['page'])
    if not 1<=page<=len(reader.pages):raise ImageSamplingError('IMAGE_SAMPLING_PAGE_MISMATCH')
    p_to_page=image_native_to_page(reader,page);p_to_figure=extraction['figure']['normalization']['raw_to_figure_matrix']
    report=inventory(pdf,page,p_to_page,p_to_figure);ops={row['operation_id']:row for row in report['operations']}
    try:envelopes=operation_envelopes(reader,page,report);instances=source_instances(pdf,page)
    except (PrecisionUnverified,ValueError) as error:raise ImageSamplingError('IMAGE_SAMPLING_SOURCE_PRECISION_UNVERIFIED: '+str(error)) from error
    for p in images:
        pid=p['primitive_id'];xref=p.get('xref') or p.get('source',{}).get('xref');record={'status':'verified_source_hint','source_pdf_sha256':source['sha256'],'source_image_xref':xref}
        if not xref:
            record.update(status='limited',policy='legacy_auto_inline_unverified',limitation='IMAGE_SAMPLING_INLINE_SOURCE_UNVERIFIED');result['primitives'][pid]=record;continue
        image=reader.get_object(int(xref))
        if str(image.get('/Subtype'))!='/Image':raise ImageSamplingError('IMAGE_SAMPLING_SOURCE_OBJECT_MISMATCH')
        declared=p.get('source',{}).get('raw_operator_ids',[]);candidates=[ops[k] for k in declared if k in ops] if declared else list(ops.values())
        candidates=[o for o in candidates if o['operator']=='Do' and o.get('resource',{}).get('xref')==int(xref) and o.get('resource',{}).get('subtype')=='/Image']
        matrix=p.get('transform');matches=[];proofs={}
        native=exact_instance(p,instances)
        # Existing D12 may recover a missing MuPDF image-info entry directly
        # from an original ImageMask Do. Preserve that exact-source path.
        recovered_stencil=bool(getattr(image.get('/ImageMask'),'value',False)) and p.get('source',{}).get('api')=='original_ImageMask_Do'
        for op in candidates:
            expected=compose(p_to_page,compose(op['native_ctm'],[1,0,0,-1,0,1]))
            raw_exact=recovered_stencil and matrix==expected
            proof=verify_geometry(matrix,expected,envelopes[op['operation_id']],p_to_figure,frame,native_match=native is not None) if native is not None or raw_exact else None
            if proof is not None:matches.append(op['operation_id']);proofs[op['operation_id']]=proof
        if not matches:raise ImageSamplingError('IMAGE_SAMPLING_SOURCE_PLACEMENT_UNVERIFIED')
        value,kind=interpolate(image);w,h=int(image['/Width']),int(image['/Height'])
        if min(w,h)<=0:raise ImageSamplingError('IMAGE_SAMPLING_DIMENSIONS_UNVERIFIED')
        record.update(source_interpolate=value,source_declaration=kind,source_size=[w,h],source_operation_ids=matches,page_image_matrix=list(matrix),source_pdf_to_image_page_matrix=p_to_page,source_transform_verification=proofs)
        if image.get('/ImageMask') is not None and bool(getattr(image['/ImageMask'],'value',False)):
            record.update(policy='existing_stencil_renderer',browser_image_rendering='auto' if value else 'pixelated',scope='Existing D12 source-bit/Decode/paint renderer; unchanged by ordinary image sampling fix');result['primitives'][pid]=record;continue
        sample_frame=compose(frame,compose(p_to_figure,matrix));scale=minimum_sample_scale(sample_frame,w,h);record['minimum_device_pixels_per_source_sample']=scale
        soft=image.get('/SMask');mask=None
        if hasattr(soft,'get_object'):
            mask=soft.get_object()
            if not hasattr(mask,'get') or str(mask.get('/Subtype'))!='/Image':mask=None
        if mask is not None:
            mv,mk=interpolate(mask);record['soft_mask']={'xref':getattr(soft,'idnum',None),'interpolate':mv,'declaration':mk,'size':[int(mask['/Width']),int(mask['/Height'])]}
        if value is None:record.update(status='limited',policy='legacy_auto_invalid_interpolate',limitation='IMAGE_SAMPLING_NONBOOLEAN_INTERPOLATE_UNVERIFIED')
        elif mask is not None and (record['soft_mask']['size']!=[w,h] or record['soft_mask']['interpolate']!=value):
            record.update(status='limited',policy='legacy_auto_mixed_soft_mask_sampling',limitation='IMAGE_SAMPLING_SEPARATE_MASK_SAMPLER_UNSUPPORTED')
        elif value:record.update(policy='legacy_auto_interpolation_enabled',browser_image_rendering='auto',limitation='PDF true interpolation algorithm is implementation-dependent; exact renderer equality is not implied')
        elif scale<1-1e-9:record.update(status='limited',policy='legacy_auto_minification',limitation='IMAGE_SAMPLING_MINIFICATION_EXACTNESS_UNSUPPORTED')
        else:record.update(policy='crisp_edges_verified_magnification',browser_image_rendering='crisp-edges')
        result['primitives'][pid]=record
    result['status']='source_verified_with_explicit_limits' if any(r['status']=='limited' for r in result['primitives'].values()) else 'verified_source_sampling_hints'
    return result

def sampling_manifest(index,ids):
    result=deepcopy(index);result['primitives']={k:v for k,v in index['primitives'].items() if k in ids}
    rows=list(result['primitives'].values())
    if not rows:result['status']='not_required'
    elif all(r['policy']=='legacy_auto_source_unavailable' for r in rows):result['status']='limited_source_unavailable'
    else:result['status']='source_verified_with_explicit_limits' if any(r['status']=='limited' for r in rows) else 'verified_source_sampling_hints'
    return result

def audit_sampling(entry,extraction,geometry,root,source_root):
    records={p['primitive_id']:p.get('image_sampling') for p in geometry['primitives'] if 'image_sampling' in p}
    if not records and 'image_sampling' not in entry and 'image_sampling_device_matrix' not in geometry:return [] # Older protocol: no new fidelity claim.
    errors=[]
    try:
        frame=geometry['image_sampling_device_matrix'];ids={p['primitive_id'] for p in geometry['primitives']}
        expected=sampling_index(extraction,source_root,primitive_ids=ids,figure_to_device=frame)
        selected={k:v for k,v in expected['primitives'].items() if k in ids}
        if records!=selected:errors.append('Image sampling geometry differs from original PDF source')
        manifest=sampling_manifest(expected,ids)
        if entry.get('image_sampling')!=manifest:errors.append('Image sampling manifest/source/context mismatch')
        nodes={n.get('data-primitive-id'):n for n in root.iter() if n.get('data-primitive-id')}
        for pid,record in selected.items():
            if record['policy']=='existing_stencil_renderer':continue # Existing compositing audit checks actual mask image CSS.
            node=nodes.get(pid)
            if node is None:errors.append(pid+' image sampling node missing');continue
            want=sampling_attributes(record);actual=node.get('image-rendering')
            if actual!=want.get('image-rendering'):errors.append(pid+' actual SVG image-rendering differs from original source policy')
            if 'image-rendering' in node.get('style',''):errors.append(pid+' unverified CSS override of source sampling policy')
    except (KeyError,ValueError,OSError) as error:errors.append('Image sampling verification failed: '+str(error))
    return errors
