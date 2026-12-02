"""Explicit graphic/label refinement and conservative reusable-asset indexing.

Assemblies and every original instance remain in the reviewed/exported tree.
The catalogue is a separate view; its definitions never replace replay geometry.
"""

if __name__=='__main__':
    import sys
    from pathlib import Path
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    from scripts.component_extraction.component_cli import main as _checked_main
    _args=sys.argv[1:]
    if _args and _args[0]=='index':_args[0]='catalogue'
    raise SystemExit(_checked_main(_args))

import argparse
from collections import Counter
from copy import deepcopy
from hashlib import sha256
import json
import math
from pathlib import Path
import re
import shutil

if not __package__:
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[2]))
    __package__='scripts.component_extraction'

from .component_exporter import validated_review
from .component_grouper import VECTOR_TYPES
from .component_placement import relocate_placement
from .component_workbench import make_review
from ..visual_evaluation.common import new_output,write_json
from ..visual_evaluation.coordinate_normalizer import affine

RULES={
    'version':'conservative-vector-catalogue-1',
    'equivalence_revision':'1.1-stroke-closure-and-mixed-winding',
    'mixed_nonzero_policy':'Multiple subpaths including an unreversed cubic contour have unproven relative nonzero winding; retain each original definition rather than infer a global reversal from polygon records.',
    'equivalence_position_tolerance_pt':1/4096,
    'style_comparison':'exact effective style values; numeric dash tokens; no color tolerance',
    'tolerance_basis':'Fixed 1/4096 pt (0.000244140625 pt), a few float32 coordinate steps at ordinary PDF-page magnitudes; 1/1024 pixel at 4 px/pt. Larger errors are not accepted. No fit, rotation or scaling for equivalence.',
    'path_equivalence':'Expand rectangle/quad commands, normalize filled closed start vertices, remove exactly collinear subdivisions, accept straight monotonic cubic as line. Preserve relative nonzero winding and primitive paint order. Track explicit stroke closure separately from implicit fill closure. Dashed/stroked paths retain traversal/start conservatively. Mixed cubic contours disable global winding reversal because their full reversal is not implemented.',
    'family_rule':'Display grouping only: exact styles, primitive order, direction/aspect class and contour coordinates normalized to own width/height and quantized to 1/16; winding ignored only for this unproven family view. Definitions and original dimensions remain separate.',
    'equivalence_clustering':'Sorted component IDs; complete-link membership: every pair in a definition must pass, preventing tolerance-chain merges.',
    'non_vector_policy':'Archive as single-source entries; no text/image equivalence claim.',
    'original_form_evidence':'For otherwise unsupported vectors only: verified PDF SHA-256, Form xref/generation, decoded stream, resource dependency graph and effective graphics state; original traversal/closure/winding retained; non-cutting convex clips proven against painted bounds; uncanonicalized geometry still compared at 1/4096 pt with complete-link membership. No backdrop-dependent blend/opacity/mask equivalence claim.',
}
EPS=RULES['equivalence_position_tolerance_pt']


def read(path):return json.loads(Path(path).read_text('utf-8'))
def stable(value):return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def ident(prefix,value):return prefix+sha256(stable(value).encode()).hexdigest()[:20]
def close(a,b,eps=1e-9):return max(abs(a[i]-b[i]) for i in (0,1))<=eps


def separation_plan(extraction,review,component_ids,graphic_name='独立图形',graphic_type='Other'):
    primitives,components,children,_=validated_review(extraction,review)
    entries=[];mapping=[]
    for key in sorted(set(component_ids)):
        if key not in components:raise ValueError('Unknown separation component: '+key)
        parent=components[key]
        if parent['status']!='confirmed' or children[key]:
            raise ValueError('Separation requires a confirmed unsplit component: '+key)
        vectors=[p for p in parent['primitive_ids'] if primitives[p]['element_type'] in VECTOR_TYPES]
        labels=[p for p in parent['primitive_ids'] if primitives[p]['element_type']=='span']
        if len(vectors)!=1 or len(labels)!=1 or len(parent['primitive_ids'])!=2:
            raise ValueError('Separation requires exactly one vector and one text span; no inferred membership')
        text=primitives[labels[0]]['text_content']
        evidence=['Explicit requested hierarchy refinement; original graphic and text primitive IDs retained.',
                  'Source parent '+key+'; graphic '+vectors[0]+'; label '+labels[0]+'.']
        entries.append({'key':key,'component_id':key,'primitive_ids':[],
            'status':'confirmed','decision_method':'agent_visual','evidence':evidence,
            'name':parent['name'],'component_type':parent['component_type'],'parent_id':parent.get('parent_id')})
        child_ids={}
        for role,parts,name,kind in [('graphic',vectors,graphic_name,graphic_type),('label',labels,'文字标签：'+text,'Label')]:
            child=ident('component-',{'figure':extraction['source']['figure_id'],'parent':key,'role':role,'primitives':sorted(parts)})
            child_ids[role]=child
            entries.append({'key':child,'component_id':child,'primitive_ids':parts,'parent_id':key,
                'name':name,'component_type':kind,'status':'confirmed','decision_method':'agent_visual','evidence':evidence})
        mapping.append({'combination_component_id':key,'graphic_component_id':child_ids['graphic'],
            'label_component_id':child_ids['label'],'graphic_primitive_ids':vectors,'label_primitive_ids':labels,'label_text':text})
    if not mapping:raise ValueError('Select at least one explicit component to separate')
    return {'source_sha256':extraction['source']['sha256'],'figure_id':extraction['source']['figure_id'],
        'replace_component_ids':sorted(set(component_ids)),'components':entries},mapping


def _simplify(points,closed):
    out=[]
    for point in points:
        if not out or not close(point,out[-1]):out.append(point)
    if closed and len(out)>1 and close(out[0],out[-1]):out.pop()
    changed=True
    while changed and len(out)>2:
        changed=False
        for i in range(len(out)):
            if not closed and i in (0,len(out)-1):continue
            a,b,c=out[i-1],out[i],out[(i+1)%len(out)]
            cross=(b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])
            if abs(cross)<=1e-10 and (b[0]-a[0])*(c[0]-b[0])+(b[1]-a[1])*(c[1]-b[1])>=0:
                out.pop(i);changed=True;break
    return out


def _path_contours(drawing,transform,origin):
    contours=[];current=[];segments=[]
    fill=drawing.get('type') in ('f','fs')
    stroked=drawing.get('type') in ('s','fs')
    def point(p):
        x,y=affine(p,transform);return [x-origin[0],y-origin[1]]
    def finish(explicit_closed=False):
        nonlocal current,segments
        if not current:return
        closed=fill or explicit_closed or close(current[0],current[-1])
        if all(x=='L' for x in segments):
            contour={'kind':'polygon' if closed else 'polyline','closed':closed,
                'points':_simplify(current,explicit_closed if stroked else closed)}
        else:contour={'kind':'mixed','closed':closed,'points':current,'segments':segments}
        if stroked:contour['stroke_closed']=bool(explicit_closed)
        contours.append(contour)
        current=[];segments=[]
    for record in drawing.get('items',[]):
        code,*args=record
        if code in ('re','qu'):
            finish()
            if code=='re':
                x0,y0,x1,y1=args[0];vertices=[[x0,y0],[x1,y0],[x1,y1],[x0,y1]]
                if args[1]<0:vertices.reverse()
            else:
                ul,ur,ll,lr=args[0];vertices=[ul,ur,lr,ll]
            contour={'kind':'polygon','closed':True,'points':[point(p) for p in vertices]}
            if stroked:contour['stroke_closed']=True
            contours.append(contour)
        elif code in ('l','c'):
            start,*rest=[point(p) for p in args]
            if current and not close(current[-1],start):finish()
            if not current:current=[start]
            if code=='c':
                a,b,end=rest;dx,dy=end[0]-start[0],end[1]-start[1];length=math.hypot(dx,dy)
                straight=length>0 and all(abs((q[0]-start[0])*dy-(q[1]-start[1])*dx)<=1e-10*length for q in (a,b))
                if straight:
                    fractions=[((q[0]-start[0])*dx+(q[1]-start[1])*dy)/(length*length) for q in (a,b)]
                    straight=0<=fractions[0]<=fractions[1]<=1
                if straight:rest=[end];code='l'
            current.extend(rest);segments.append(code.upper())
        else:raise ValueError('Unsupported vector command for equivalence: '+str(code))
    finish(bool(drawing.get('closePath')))
    if stroked and len(contours)>1 and any(not c['stroke_closed'] for c in contours):
        raise ValueError('Per-subpath stroke closure is not fully proven by the drawing inventory')
    return contours


def _cycle(contour,reverse=False,unoriented=False):
    c=deepcopy(contour);pts=c['points']
    if c['kind']=='mixed':
        if reverse:raise ValueError('Full reversal of a mixed cubic contour is not proven')
        return c  # Keep original controls, segment order and traversal.
    if reverse:pts=list(reversed(pts))
    if c['closed'] and pts:
        candidates=[pts[i:]+pts[:i] for i in range(len(pts))]
        if unoriented:
            rev=list(reversed(pts));candidates += [rev[i:]+rev[:i] for i in range(len(rev))]
        pts=min(candidates,key=lambda p:tuple(round(v,7) for xy in p for v in xy))
    c['points']=pts;return c


def _order_contours(contours):
    return sorted(contours,key=lambda c:(c['kind'],len(c['points']),
        tuple(round(v,7) for xy in c['points'] for v in xy)))


def _canonical(contours,style):
    # Stroke dash phase/start and winding can affect paint. Never discard these.
    if style['fill'] is not None and not style['even_odd'] and len(contours)>1 and any(c['kind']=='mixed' for c in contours):
        raise ValueError('Relative nonzero winding across mixed cubic subpaths is unproven')
    if style['stroke'] is not None:return contours
    if style['even_odd']:
        return _order_contours([_cycle(c,unoriented=True) for c in contours])
    normal=_order_contours([_cycle(c) for c in contours])
    # Reversing only polygons while keeping cubic contours fixed is a local
    # winding change, not a globally equivalent nonzero-fill reversal.
    if any(c['kind']=='mixed' for c in contours):return normal
    reversed_all=_order_contours([_cycle(c,reverse=True) for c in contours])
    return min((normal,reversed_all),key=lambda c:stable(c))


def _style(p):
    raw=p['raw_drawing'];dash=raw.get('dashes')
    if dash:
        match=re.fullmatch(r'\[([^\]]*)\]\s*(.*)',dash)
        if match:dash={'array':[float(v) for v in match[1].split()],'offset':float(match[2] or 0)}
    if isinstance(dash,dict) and not dash['array']:dash=None
    return {**{k:p.get(k) for k in ('fill','stroke','opacity','fill_opacity','stroke_opacity','stroke_width')},
        'paint_type':raw.get('type'),'even_odd':bool(raw.get('even_odd')),
        'line_cap':raw.get('lineCap'),'line_join':raw.get('lineJoin'),'dashes':dash,'layer':raw.get('layer','')}


def analyse_vectors(parts,extraction,lookup):
    if not parts or any(p['element_type'] not in VECTOR_TYPES for p in parts):
        return {'supported':False,'reason':'Non-vector component: retained as a single-source entry'}
    bounds=[min(p['figure_coordinates']['bbox'][i] for p in parts) for i in (0,1)]
    bounds += [max(p['figure_coordinates']['bbox'][i] for p in parts) for i in (2,3)]
    matrix=extraction['figure']['normalization']['raw_to_figure_matrix'];layers=[]
    try:
        for p in sorted(parts,key=lambda p:(p.get('paint_order') or 0,p['primitive_id'])):
            if p.get('geometry_clipped'):raise ValueError('Clipped vector geometry is not proven equivalent')
            inherited=[];ancestor=p.get('parent_id')
            while ancestor:
                scope=lookup[ancestor];raw=scope.get('raw_drawing',{})
                if scope['element_type']=='clip':
                    items=raw.get('items',[]);b=scope['figure_coordinates']['bbox'];pb=p['figure_coordinates']['bbox']
                    if len(items)!=1 or items[0][0]!='re' or not all(b[i]<=pb[i] and pb[i+2]<=b[i+2] for i in (0,1)):
                        raise ValueError('Nontrivial clipping prevents a vector equivalence proof')
                elif scope['element_type']=='group':
                    inherited.append({k:raw.get(k) for k in ('isolated','knockout','blendmode','opacity')})
                ancestor=scope.get('parent_id')
            style=_style(p);contours=_path_contours(p['raw_drawing'],matrix,bounds[:2])
            canonical=_canonical(contours,style)
            winding=[]
            if style['stroke'] is None and not style['even_odd']:
                for c in canonical:
                    points=c['points']
                    area=sum(a[0]*b[1]-b[0]*a[1] for a,b in zip(points,points[1:]+points[:1])) if c['kind']=='polygon' else 0
                    winding.append(1 if area>0 else -1 if area<0 else 0)
            layers.append({'style':style,'inherited_groups':inherited,'winding_signature':winding,'contours':canonical})
    except ValueError as error:return {'supported':False,'reason':str(error)}
    return {'supported':True,'size_pt':[bounds[2]-bounds[0],bounds[3]-bounds[1]],'layers':layers}


def _compare(a,b):
    if isinstance(a,(float,int)) and not isinstance(a,bool) and isinstance(b,(float,int)) and not isinstance(b,bool):
        error=abs(a-b);return error<=EPS,error,None if error<=EPS else 'geometry'
    if type(a)!=type(b):return False,0.0,'structure'
    if isinstance(a,dict):
        if a.keys()!=b.keys():return False,0.0,'structure'
        maximum=0.0
        for k in a:
            if k in ('style','inherited_groups','winding_signature','stroke_closed'):
                if a[k]!=b[k]:return False,maximum,k
            else:
                ok,error,reason=_compare(a[k],b[k]);maximum=max(maximum,error)
                if not ok:return False,maximum,reason
        return True,maximum,None
    if isinstance(a,list):
        if len(a)!=len(b):return False,0.0,'topology'
        maximum=0.0
        for x,y in zip(a,b):
            ok,error,reason=_compare(x,y);maximum=max(maximum,error)
            if not ok:return False,maximum,reason
        return True,maximum,None
    if isinstance(a,(float,int)) and not isinstance(a,bool):
        error=abs(a-b);return error<=EPS,error,None if error<=EPS else 'geometry_or_relative_winding'
    return a==b,0.0,None if a==b else 'structure'


def compare_vectors(a,b):
    fa,fb=a.get('form_identity',{}),b.get('form_identity',{})
    if fa.get('verified') and fb.get('verified'):
        if fa['identities']!=fb['identities']:
            return {'equivalent':False,'reason':'original_form_identity_or_effective_context_differs'}
        ok,error,reason=_compare(fa['layers'],fb['layers'])
        return {'equivalent':ok,'reason':reason,'maximum_coordinate_difference_pt':error,
                'tolerance_pt':EPS,'proof':'same_pdf_form_resource_and_effective_state_original_geometry'}
    if not a.get('supported') or not b.get('supported'):
        return {'equivalent':False,'reason':'unsupported_or_unproven_vector_state',
            'details':list(dict.fromkeys(d['reason'] for d in (a,b) if d.get('reason')))}
    ok,error,reason=_compare(a,b)
    reasons={'winding_signature':'relative_nonzero_winding_not_proven_equivalent',
             'stroke_closed':'stroke_closure_differs'}
    return {'equivalent':ok,'maximum_coordinate_difference_pt':None if reason in reasons else error,
        'tolerance_pt':EPS,'reason':reasons.get(reason,reason)}


def family_key(descriptor,component_id):
    evidence=descriptor.get('form_identity',{})
    if evidence.get('verified'):return stable({'original_form':evidence['identities']})
    if not descriptor['supported']:return stable({'single_source':component_id})
    width,height=descriptor['size_pt'];family=[]
    for layer in descriptor['layers']:
        contours=[]
        for contour in layer['contours']:
            c=deepcopy(contour)
            c['points']=[[round(x/(width or 1)*16),round(y/(height or 1)*16)] for x,y in c['points']]
            contours.append(_cycle(c,unoriented=True))
        family.append({'style':layer['style'],'inherited_groups':layer['inherited_groups'],'contours':_order_contours(contours)})
    direction='horizontal' if width>height*1.1 else 'vertical' if height>width*1.1 else 'balanced'
    return stable({'direction':direction,'layers':family})


def build_catalogue(extraction,review,library,root_component_id):
    primitives,components,children,_=validated_review(extraction,review)
    exports={c['component_id']:c for c in library['components']}
    def branch(key):return [key]+[x for child in children[key] for x in branch(child)]
    keys=branch(root_component_id)
    if any(components[k]['status']!='confirmed' or k not in exports for k in keys):
        raise ValueError('Every selected instance and assembly must already be confirmed and exported')
    leaves=sorted(k for k in keys if not children[k]);families={};instances=[];descriptors={}
    from .pdf_form_reuse import FormEvidence
    form_evidence=None
    for key in leaves:
        c=components[key];parts=[primitives[p] for p in c['primitive_ids']]
        descriptor=analyse_vectors(parts,extraction,primitives)
        if not descriptor['supported'] and parts and all(p['element_type'] in VECTOR_TYPES for p in parts):
            if form_evidence is None:form_evidence=FormEvidence(extraction)
            descriptor['form_identity']=form_evidence.prove(parts,primitives,_path_contours,_style,EPS)
        descriptors[key]=descriptor
        family=family_key(descriptor,key);families.setdefault(family,[]).append(key)
        labels=[]
        for sibling in children.get(c.get('parent_id'),[]):
            if sibling==key:continue
            s=components[sibling];texts=[primitives[p] for p in s['primitive_ids'] if primitives[p]['element_type']=='span']
            if len(texts)==len(s['primitive_ids']) and texts:
                labels.append({'component_id':sibling,'primitive_ids':s['primitive_ids'],'text':''.join(p['text_content'] for p in texts),
                    'svg':'../component-library/'+exports[sibling]['svg']})
        # Only a two-child graphic/label assembly establishes label association.
        if len(children.get(c.get('parent_id'),[]))!=2:labels=[]
        instances.append({'instance_id':key,'component_id':key,'name':c['name'],'component_type':c['component_type'],
            'parent_combination_id':c.get('parent_id'),'primitive_ids':c['primitive_ids'],
            'figure_bbox':c['component_bbox'],'original_geometry':[{'primitive_id':p['primitive_id'],
                'page_bbox':p['bbox'],'figure_bbox':p['figure_coordinates']['bbox'],'paint_order':p.get('paint_order'),
                'raw_drawing':p.get('raw_drawing'),'source':p['source']} for p in parts],
            'associated_labels':labels,'original_svg':'../component-library/'+exports[key]['svg'],
            'geometry_file':'../component-library/'+exports[key]['geometry'],
            'descriptor':descriptor,
            **({'placement':relocate_placement(exports[key]['placement'],'../component-library/'+exports[key]['svg'],
                '../component-library/'+exports[key]['geometry'])} if exports[key].get('placement') else {})})
    entries=[];pairs=[];by_instance={i['instance_id']:i for i in instances}
    for family,members in sorted(families.items()):
        entry_id=ident('asset-',{'rules':RULES['version'],'family':family});groups=[]
        for key in sorted(members):
            for group in groups:
                if all(compare_vectors(descriptors[key],descriptors[other])['equivalent'] for other in group):
                    group.append(key);break
            else:groups.append([key])
        variants=[]
        for group in groups:
            variant_id=ident('definition-',{'entry':entry_id,'instances':sorted(group)})
            representative=min(group)
            variants.append({'variant_id':variant_id,'instance_ids':group,'representative_instance_id':representative,
                'svg':f'entries/{entry_id}/variants/{variant_id}.svg','size_pt':descriptors[representative].get('size_pt'),
                'equivalence_status':'verified_within_recorded_tolerance' if len(group)>1 else 'single_original_definition'})
            for key in group:
                by_instance[key].update(entry_id=entry_id,variant_id=variant_id)
                if 'placement' in by_instance[key]:
                    by_instance[key]['placement'].update(asset_id=entry_id,variant_id=variant_id)
        for i,a in enumerate(sorted(members)):
            for b in sorted(members)[i+1:]:pairs.append({'entry_id':entry_id,'a':a,'b':b,**compare_vectors(descriptors[a],descriptors[b])})
        representative=min(members)
        entries.append({'entry_id':entry_id,'name':components[representative]['name'],'source_instance_count':len(members),
            'instance_ids':sorted(members),'representative_instance_id':representative,
            'representative_svg':f'entries/{entry_id}/representative.svg','variants':variants,
            'equivalence_status':'unproven_family_variants' if len(groups)>1 else 'verified_within_recorded_tolerance' if len(members)>1 else 'single_source_uncompared'})
    entries.sort(key=lambda c:c['entry_id']);instances.sort(key=lambda c:c['instance_id'])
    return {'schema_version':1,'rules':RULES,'figure_id':extraction['source']['figure_id'],'source':extraction['source'],
        'root_component_id':root_component_id,'entries':entries,'instances':instances,'pairwise_comparisons':pairs,
        **({'assembly_plan':'../component-library/'+library['assembly_plan']} if library.get('assembly_plan') else {}),
        'assemblies':[{'component_id':k,'name':components[k]['name'],'child_ids':children[k],
            'direct_primitive_ids':components[k]['primitive_ids'],'svg':'../component-library/'+exports[k]['svg'],
            **({'placement':relocate_placement(exports[k]['placement'],'../component-library/'+exports[k]['svg'],
                '../component-library/'+exports[k]['geometry'])} if exports[k].get('placement') else {})} for k in sorted(keys) if children[k]],
        'counts':{'component_records':len(keys),'original_leaf_instances':len(leaves),'assembly_records':sum(bool(children[k]) for k in keys),
            'library_entries':len(entries),'retained_definition_count':sum(len(e['variants']) for e in entries),
            'strict_duplicate_definitions_removed':len(leaves)-sum(len(e['variants']) for e in entries),
            'family_entries_with_variants':sum(len(e['variants'])>1 for e in entries),
            'definitions_in_variant_entries':sum(len(e['variants']) for e in entries if len(e['variants'])>1)}}


def write_catalogue(extraction,review,library,root_component_id,library_root,output):
    catalogue=build_catalogue(extraction,review,library,root_component_id)
    instances={i['instance_id']:i for i in catalogue['instances']}
    for entry in catalogue['entries']:
        copies=[(entry['representative_svg'],entry['representative_instance_id'])]
        copies += [(v['svg'],v['representative_instance_id']) for v in entry['variants']]
        for target,key in copies:
            relative=instances[key]['original_svg'].removeprefix('../component-library/')
            source=(Path(library_root)/relative).resolve()
            if not source.is_relative_to(Path(library_root).resolve()):raise ValueError('SVG source leaves export root')
            destination=Path(output)/target;destination.parent.mkdir(parents=True,exist_ok=True);shutil.copy2(source,destination)
    write_json(Path(output)/'library-index.json',catalogue)
    from .component_library_page import build_library_page
    build_library_page(catalogue,output,output,library_root)
    return catalogue


def main():
    parser=argparse.ArgumentParser(description=__doc__);sub=parser.add_subparsers(dest='action',required=True)
    p=sub.add_parser('separate')
    p.add_argument('--primitives',type=Path,required=True);p.add_argument('--review',type=Path,required=True)
    p.add_argument('--candidates',type=Path,required=True);p.add_argument('--component-id',action='append',required=True)
    p.add_argument('--graphic-name',default='独立图形');p.add_argument('--graphic-type',default='Other');p.add_argument('--output',type=Path,required=True)
    p=sub.add_parser('index')
    p.add_argument('--primitives',type=Path,required=True);p.add_argument('--review',type=Path,required=True)
    p.add_argument('--library',type=Path,required=True);p.add_argument('--root-component-id',required=True);p.add_argument('--output',type=Path,required=True)
    args=parser.parse_args()
    try:
        ex=read(args.primitives);review=read(args.review)
        if args.action=='separate':
            plan,mapping=separation_plan(ex,review,args.component_id,args.graphic_name,args.graphic_type)
            from tempfile import TemporaryDirectory
            with TemporaryDirectory() as temp:
                decisions=Path(temp)/'separation-plan.json';write_json(decisions,plan)
                result=make_review(argparse.Namespace(primitives=args.primitives,candidates=args.candidates,
                    decisions=decisions,existing_review=args.review,output=args.output))
            write_json(args.output/'separation-plan.json',plan);write_json(args.output/'split-map.json',mapping)
        else:
            with new_output(args.output) as output:
                catalogue=write_catalogue(ex,review,read(args.library),args.root_component_id,args.library.parent,output)
                result=catalogue['counts']
        print(json.dumps(result,ensure_ascii=False))
    except (OSError,ValueError,KeyError) as error:parser.exit(2,str(error)+'\n')


if __name__=='__main__':main()
