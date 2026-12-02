"""Deterministic placement metadata and explicit, non-inferred member coverage.

All geometry is read from the real exported SVG and existing coordinate maps.
No padding estimate, representative substitution, fit or unit guess is used.
"""
from collections import Counter, defaultdict
from copy import deepcopy
from hashlib import sha256
import json
import math
from xml.etree import ElementTree as ET

from ..visual_evaluation.coordinate_normalizer import affine, compose, map_box

PROTOCOL='paperfigure-placement-v1'
IDENTITY=[1,0,0,1,0,0]


def inverse(matrix):
    if len(matrix)!=6 or not all(isinstance(v,(float,int)) and math.isfinite(v) for v in matrix):
        raise ValueError('Placement requires six finite affine coefficients')
    a,b,c,d,e,f=matrix;det=a*d-b*c
    if not math.isfinite(det) or det==0:raise ValueError('Singular placement matrix')
    result=[d/det,-b/det,-c/det,a/det,(c*f-d*e)/det,(b*e-a*f)/det]
    if not all(math.isfinite(v) for v in result):raise ValueError('Non-finite placement inverse')
    return result


def viewbox(svg):
    root=ET.fromstring(svg)
    values=[float(v) for v in root.get('viewBox','').replace(',',' ').split()]
    if len(values)!=4 or not all(math.isfinite(v) for v in values) or min(values[2:])<=0:
        raise ValueError('Actual SVG needs a finite positive viewBox')
    return root,values


def mapping_hash(geometry):
    value={k:geometry[k] for k in ('unit','figure_bbox','component_bbox','figure_to_component_matrix','page_to_figure_matrix')}
    return sha256(json.dumps(value,sort_keys=True,separators=(',',':')).encode()).hexdigest()


def nonpainting_ids(root):
    # The existing font exporter emits proven inferred layout gaps as empty
    # metadata groups, never as text. Inspect the actual SVG, not a label alone.
    return [node.get('data-primitive-id') for node in root.iter()
            if node.get('data-primitive-id') and node.get('data-text-role')=='nonpainting-layout-whitespace'
            and all(child.tag.rsplit('}',1)[-1] in ('g','desc') for child in node.iter())]


def make_placement(component_id, geometry, svg, source, canvas, direct_primitive_ids):
    if geometry.get('unit')!='pt':raise ValueError('Placement geometry must declare pt units')
    root,vb=viewbox(svg)
    if root.get('data-component-id')!=component_id:raise ValueError('Placement SVG component identity differs')
    forward=list(geometry['figure_to_component_matrix']);back=inverse(forward)
    _,_,w,h=vb;x,y=vb[:2]
    points=[(x,y),(x+w,y),(x+w,y+h),(x,y+h)]
    error=max(abs(a-b) for point in points for a,b in zip(affine(affine(point,back),forward),point))
    if error>1e-8:raise ValueError('Placement affine round trip is numerically unverified')
    a,b,c,d,e,f=back
    # Exact zero tests: even a small real shear is represented by the matrix.
    axis_aligned=b==0 and c==0 and a>0 and d>0
    viewport={'x':a*x+e,'y':d*y+f,'width':a*w,'height':d*h} if axis_aligned else None
    primitives=geometry['primitives'];ids=[p['primitive_id'] for p in primitives]
    actual=[n.get('data-primitive-id') for n in root.iter() if n.get('data-primitive-id')]
    if Counter(actual)!=Counter(ids) or len(ids)!=len(set(ids)):
        raise ValueError('Placement SVG primitive coverage differs from geometry')
    direct=set(direct_primitive_ids)
    if not direct.issubset(ids):raise ValueError('Direct members absent from component SVG')
    return {'schema_version':1,'protocol':PROTOCOL,'component_id':component_id,
        'source_instance_id':component_id,'asset_id':None,'variant_id':None,
        'unit':'pt','coordinate_system':'figure-local, x right, y down',
        'figure_bbox':geometry['figure_bbox'],'svg_viewBox':vb,
        'figure_to_component_matrix':forward,'component_to_figure_matrix':back,
        'axis_aligned_viewport':viewport,'matrix_required':not axis_aligned,
        'svg_root_overflow_policy':{'explicit_attribute':root.get('overflow'),
            'inline_style':root.get('style'),'standalone_default':'visible',
            'assembly_rule':'preserve explicit source overflow; otherwise preserve standalone visible default when nesting'},
        'figure_viewport_bbox':map_box([x,y,x+w,y+h],lambda p:affine(p,back)),
        'canvas':{'viewBox':list(canvas),'unit':'pt','source_pdf_page':source.get('page'),
                  'source_pdf_sha256':source.get('sha256'),'figure_id':source.get('figure_id'),
                  'page_to_figure_matrix':geometry['page_to_figure_matrix']},
        'svg':'component.svg','geometry':'geometry.json','placement_scope':'component_subtree',
        'source_primitive_ids':ids,'direct_primitive_ids':[pid for pid in ids if pid in direct],
        'nonpainting_primitive_ids':nonpainting_ids(root),
        'paint_sequence':[{'primitive_id':p['primitive_id'],'paint_order':p.get('paint_order'),
                           'owner_component_id':p.get('owner_component_id')} for p in primitives],
        'exact_reconstruction_asset':'original_instance_svg',
        'units_note':'SVG user coordinates and figure coordinates are pt. CSS px conversion belongs only to the outer canvas; 96/72 px per pt at native CSS size. Never convert each placement again.',
        'verification':{'status':'verified_actual_svg_and_geometry','maximum_round_trip_error_pt':error,
            'svg_sha256':sha256(svg).hexdigest(),'geometry_mapping_sha256':mapping_hash(geometry)}}


def verify_placement(placement, svg, geometry=None):
    root,vb=viewbox(svg)
    if placement.get('protocol')!=PROTOCOL or placement.get('unit')!='pt':raise ValueError('Unknown placement protocol or units')
    if placement['svg_viewBox']!=vb or sha256(svg).hexdigest()!=placement['verification']['svg_sha256']:
        raise ValueError('Placement actual SVG/viewBox changed')
    back=inverse(placement['figure_to_component_matrix'])
    if back!=placement['component_to_figure_matrix']:raise ValueError('Placement matrix differs from coordinate inverse')
    a,b,c,d,e,f=back;x,y,w,h=vb
    expected={'x':a*x+e,'y':d*y+f,'width':a*w,'height':d*h} if b==0 and c==0 and a>0 and d>0 else None
    if placement['axis_aligned_viewport']!=expected or placement['matrix_required']!=(expected is None):
        raise ValueError('Placement viewport differs from actual affine mapping')
    actual=[node.get('data-primitive-id') for node in root.iter() if node.get('data-primitive-id')]
    overflow=placement['svg_root_overflow_policy']
    if (overflow['explicit_attribute']!=root.get('overflow') or overflow['inline_style']!=root.get('style')
            or overflow['standalone_default']!='visible'):
        raise ValueError('Placement SVG root overflow policy changed')
    if Counter(actual)!=Counter(placement['source_primitive_ids']):raise ValueError('Placement primitive coverage changed')
    if placement['nonpainting_primitive_ids']!=nonpainting_ids(root):raise ValueError('Placement nonpainting SVG evidence changed')
    if geometry is not None:
        if (mapping_hash(geometry)!=placement['verification']['geometry_mapping_sha256']
                or geometry['figure_to_component_matrix']!=placement['figure_to_component_matrix']
                or geometry['figure_bbox']!=placement['figure_bbox']):
            raise ValueError('Placement geometry mapping changed')
        direct={p['primitive_id'] for p in geometry['primitives'] if p.get('owner_component_id')==placement['component_id']}
        if direct!=set(placement['direct_primitive_ids']):raise ValueError('Placement direct members differ from original ownership')
    if root.get('data-component-id')!=placement['component_id']:raise ValueError('Placement component changed')
    return True


def relocate_placement(placement, svg, geometry=None, **identity):
    result=deepcopy(placement);result['svg']=svg
    if geometry is not None:result['geometry']=geometry
    result.update(identity)
    return result


def validate_coverage(plan, rendered_primitive_ids):
    expected=set(plan['expected_primitive_ids']);counts=Counter(rendered_primitive_ids)
    missing=sorted(expected-set(counts));extra=sorted(set(counts)-expected)
    duplicates=sorted(pid for pid,count in counts.items() if count!=1)
    return {'status':'verified_exact_once' if not (missing or extra or duplicates) else 'failed',
        'expected_count':len(expected),'actual_count':sum(counts.values()),
        'missing_primitive_ids':missing,'extra_primitive_ids':extra,'duplicate_primitive_ids':duplicates}


def build_assembly_plan(extraction, entries):
    lookup={p['primitive_id']:p for p in extraction['primitives']}
    owners={};placements={};tree=[];expected=set();limitations=set();nonpainting=set()
    for entry in entries:
        p=entry['placement'];key=entry['component_id'];expected.update(p['source_primitive_ids'])
        placements[key]=relocate_placement(p,entry['svg'],entry['geometry'])
        nonpainting.update(p['nonpainting_primitive_ids'])
        direct=p['direct_primitive_ids']
        for pid in direct:
            if pid in owners:raise ValueError('Direct primitive has two exported owners: '+pid)
            owners[pid]=key
        node=next(c for c in entry['component_hierarchy'] if c['component_id']==key)
        tree.append({'component_id':key,'parent_id':node.get('parent_id'),
            'child_ids':node.get('child_ids',[]),'direct_primitive_ids':direct,
            'subtree_primitive_ids':p['source_primitive_ids'],'svg':entry['svg'],'placement_ref':key})
        limitations.update(entry.get('limitations',[]))
    if expected!=set(owners):raise ValueError('Exported subtree has missing direct-member owners')
    for row in tree:
        row['child_ids']=sorted(child['component_id'] for child in tree if child['parent_id']==row['component_id'])
    ordered=sorted(expected,key=lambda pid:(lookup[pid].get('paint_order') is None,lookup[pid].get('paint_order') or 0,pid))
    layers=[{'sequence_index':n,'primitive_ids':[pid],'paint_order':lookup[pid].get('paint_order'),
             'paint_role':'nonpainting_layout_metadata' if pid in nonpainting else 'original_paint',
             'owner_component_id':owners[pid],'source_instance_id':owners[pid],
             'placement_ref':owners[pid],'svg':placements[owners[pid]]['svg']} for n,pid in enumerate(ordered)]
    indices=defaultdict(list)
    for n,pid in enumerate(ordered):indices[owners[pid]].append(n)
    atomic=[]
    for key,values in sorted(indices.items()):
        others=sorted({owners[ordered[n]] for n in range(min(values),max(values)+1)}-{key})
        atomic.append({'component_id':key,'placement_ref':key,
            'primitive_ids':[ordered[n] for n in values],'sequence_indices':values,
            'interleaved_with_component_ids':others,'requires_filter_to_direct_members':True})
    interleaved=[v['component_id'] for v in atomic if v['interleaved_with_component_ids']]
    missing_order=[pid for pid in ordered if lookup[pid].get('paint_order') is None and pid not in nonpainting]
    eligible={p['primitive_id'] for p in extraction['primitives'] if p.get('score_eligible')}
    result={'schema_version':1,'protocol':PROTOCOL,'source':extraction['source'],
        'canvas':{'viewBox':extraction['figure']['normalization']['reference_bbox_pt'],'unit':'pt'},
        'placements':placements,'component_tree':tree,'expected_primitive_ids':ordered,
        'paint_layers':layers,'atomic_direct_member_candidates':atomic,
        'nonpainting_primitive_ids':[pid for pid in ordered if pid in nonpainting],
        'atomic_component_assembly':{'status':'unsafe_interleaved_or_missing_order' if interleaved or missing_order else 'ordered_direct_members_available',
             'interleaved_component_ids':interleaved,'missing_paint_order_ids':missing_order,
             'warning':'Whole parent SVG contains descendants. Never render it together with child SVGs. For exact order use paint_layers and filter each SVG to that layer primitive set.'},
        'paint_order_rule':'same as original exporter: known paint_order first, then numeric paint_order, then primitive_id; missing painting orders remain unverified; actual SVG nonpainting layout markers retain coverage without inventing paint order',
        'not_rendered_eligible_primitive_ids':sorted(eligible-expected),
        'figure_coverage_status':'all_eligible_covered' if expected==eligible else 'reviewed_export_members_only_other_primitives_unconfirmed_or_unselected',
        'limitations':sorted(limitations),'exact_reconstruction_policy':'original instance SVGs only, including tolerance-equivalent instances; never substitute representatives'}
    result['member_coverage']=validate_coverage(result,[pid for row in layers for pid in row['primitive_ids']])
    return result
