"""The single PDF-library -> editable scene conversion, using verified paint layers.

No geometry is inferred, no semantic members are selected, and no draw order is
invented here. Assets are filtered copies of their original instance SVGs; the
original bytes, source placements and component hierarchy remain in the scene.
"""
from copy import deepcopy
from hashlib import sha256
import json
import re
from pathlib import Path
from xml.etree import ElementTree as ET

from .component_placement import build_assembly_plan, verify_placement, validate_coverage, make_placement
from .runtime_contract import require_environment, require_record
from ..visual_evaluation.common import new_output, write_json

SVG='http://www.w3.org/2000/svg'
ET.register_namespace('',SVG)
ET.register_namespace('xlink','http://www.w3.org/1999/xlink')


def digest(value): return sha256(value).hexdigest()
def canonical(value): return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'))
def identify(kind,value): return 'pf-'+kind+'-'+digest(value.encode())[:20]


def prune_unused_definitions(root):
    """Keep the transitive SVG reference closure, including clips inside clips.

    The unfiltered source remains a separate asset. This only prevents each
    atomic layer from mounting every unrelated source clip in the browser.
    Anonymous definition containers and styles are retained conservatively.
    """
    definitions=[n for n in root.iter() if n.tag.rsplit('}',1)[-1]=='defs']
    by_id={n.get('id'):n for d in definitions for n in d.iter() if n.get('id')}
    def references(node):
        found=set()
        for n in node.iter():
            for key,value in n.attrib.items():
                if key.rsplit('}',1)[-1]=='href' and value.startswith('#'):found.add(value[1:])
                found.update(re.findall(r'url\(\s*[\"\']?#([^\s\)\"\']+)',value))
            if n.tag.rsplit('}',1)[-1]=='style':
                found.update(re.findall(r'url\(\s*[\"\']?#([^\s\)\"\']+)',n.text or ''))
        return found
    # Walk visible content without traversing defs; styles in defs remain live.
    required=set()
    def visible(node):
        if node.tag.rsplit('}',1)[-1]=='defs':
            for child in node:
                if not child.get('id'):required.update(references(child))
            return
        for key,value in node.attrib.items():
            if key.rsplit('}',1)[-1]=='href' and value.startswith('#'):required.add(value[1:])
            required.update(re.findall(r'url\(\s*[\"\']?#([^\s\)\"\']+)',value))
        if node.tag.rsplit('}',1)[-1]=='style':required.update(references(node))
        for child in node:visible(child)
    visible(root)
    previous=None
    while previous!=required:
        previous=set(required)
        for key in list(required):
            if key in by_id:required.update(references(by_id[key]))
        # A referenced descendant retains its container and inherited resources.
        for defs in definitions:
            for child in defs:
                if not child.get('id') or any(n.get('id') in required for n in child.iter()):
                    required.update(references(child))
    for defs in definitions:
        for child in list(defs):
            if child.get('id') and not any(n.get('id') in required for n in child.iter()):defs.remove(child)


def filtered_svg(blob, primitive_id):
    root=ET.fromstring(blob)
    def walk(parent):
        for child in list(parent):
            if child.tag.rsplit('}',1)[-1]=='defs': continue
            pid=child.get('data-primitive-id')
            if pid and pid!=primitive_id: parent.remove(child)
            else:
                walk(child)
                # Exported per-primitive clip wrappers become empty after their
                # paint is removed. Keep the selected paint's ancestors only.
                if child.tag==f'{{{SVG}}}g' and not len(child) and not child.get('id') and not pid:
                    parent.remove(child)
    walk(root)
    ids=[n.get('data-primitive-id') for n in root.iter() if n.get('data-primitive-id')]
    if ids!=[primitive_id]: raise ValueError('LAYER_PRIMITIVE_COVERAGE_INVALID: '+primitive_id)
    # Keep provenance once in the original asset/proof instead of duplicating an
    # entire component subtree's metadata and every embedded font per paint leaf.
    for child in list(root):
        if child.tag.rsplit('}',1)[-1]=='metadata':root.remove(child)
    families={n.get('font-family','').split(',')[0].strip().strip('"\'')
        for n in root.iter() if n.tag.rsplit('}',1)[-1]=='text'}
    declared=set()
    for style in root.iter():
        if style.tag.rsplit('}',1)[-1]!='style':continue
        def font_rule(match):
            family=re.search(r'font-family\s*:\s*([^;]+)',match[0])
            name=family[1].strip().strip('"\'') if family else None
            if name in families:declared.add(name);return match[0]
            return ''
        style.text=re.sub(r'@font-face\s*\{[^{}]*\}',font_rule,style.text or '')
    if families-declared:raise ValueError('FONT_CONVERSION_UNVERIFIED: '+','.join(sorted(families-declared)))
    prune_unused_definitions(root)
    return ET.tostring(root,encoding='utf-8')


def verify_scene_assembly(scene):
    """Validate the creation proof; an edited scene must explicitly say edited."""
    source=scene.get('source',{})
    required=source.get('kind')=='pdf_objects' or bool(source.get('pdf') or source.get('pdf_sha256'))
    proof=scene.get('assembly')
    if not proof:
        if required: raise ValueError('PDF_ASSEMBLY_PROOF_REQUIRED: use assemble-scene with the original verified library')
        return None
    raw=proof.get('proof_json','').encode('utf-8')
    if digest(raw)!=proof.get('sha256'): raise ValueError('ASSEMBLY_PROOF_HASH_MISMATCH')
    data=json.loads(raw)
    if data.get('protocol')!='paperfigure-assembly-v1' or data['coverage']['status']!='verified_exact_once':
        raise ValueError('ASSEMBLY_PROOF_INVALID')
    if data['source']['sha256']!=source.get('sha256'):raise ValueError('ASSEMBLY_SOURCE_MISMATCH')
    for row in data['layers']:
        for ref in [row['asset_ref'],row['original_asset_ref']]:
            asset=scene['assets'].get(ref)
            if not asset or 'svg-'+digest(asset['svg'].encode())!=ref:raise ValueError('ASSEMBLY_ASSET_CHANGED')
        if proof.get('current_state')=='pristine':
            node=scene['nodes'].get(row['node_id'])
            if (not node or node['asset_ref']!=row['asset_ref'] or node['matrix']!=row['matrix']
                    or node['paint_rank']!=row['sequence_index'] or node['parent_id']!=row['parent_id']
                    or node.get('placement')!=row['placement']):raise ValueError('ASSEMBLY_INSTANCE_CHANGED')
    if proof.get('current_state')=='pristine':
        actual=[n['source_instance_id'] for n in scene['nodes'].values() if n['kind']=='component']
        if validate_coverage({'expected_primitive_ids':data['expected_primitive_ids']},actual)['status']!='verified_exact_once':
            raise ValueError('ASSEMBLY_SCENE_COVERAGE_INVALID')
        groups={n['id']:n for n in scene['nodes'].values() if n['kind']=='group'}
        if {key:n['parent_id'] for key,n in groups.items()}!=data['group_parents']:
            raise ValueError('ASSEMBLY_HIERARCHY_CHANGED')
    elif proof.get('current_state')!='edited':raise ValueError('ASSEMBLY_CURRENT_STATE_REQUIRED')
    return data


def assemble_scene(extraction, library, library_root, *, scope='figure', source_root=None):
    require_environment();require_record(extraction,source_root)
    if extraction.get('font_linkage',{}).get('unresolved_spans'):
        raise ValueError('TEXT_LINKAGE_UNRESOLVED: no painting instances may be dropped')
    if extraction.get('paint_identity',{}).get('status')!='verified_occurrences':
        raise ValueError('PAINT_IDENTITY_REQUIRED: re-extract or verify with the current engine')
    from .pdf_paint_identity import verify_identity
    verify_identity(extraction)
    root=Path(library_root).resolve()
    def resource(name):
        path=(root/name).resolve()
        if not path.is_relative_to(root): raise ValueError('ASSEMBLY_RESOURCE_OUTSIDE_LIBRARY')
        return path
    if not library.get('assembly_plan'):raise ValueError('ASSEMBLY_PLAN_REQUIRED')
    plan=json.loads(resource(library['assembly_plan']).read_text('utf-8'))
    regenerated=build_assembly_plan(extraction,library['components'])
    if plan!=regenerated:raise ValueError('ASSEMBLY_PLAN_CHANGED: regenerate from the verified export')
    if plan['atomic_component_assembly']['missing_paint_order_ids']:raise ValueError('ORIGINAL_PAINT_ORDER_REQUIRED')
    if scope not in ('figure','selection'):raise ValueError('ASSEMBLY_SCOPE_INVALID')
    if scope=='figure' and plan['figure_coverage_status']!='all_eligible_covered':
        raise ValueError('FIGURE_COVERAGE_INCOMPLETE: '+','.join(plan['not_rendered_eligible_primitive_ids']))
    actual=[pid for row in plan['paint_layers'] for pid in row['primitive_ids']]
    coverage=validate_coverage(plan,actual)
    if coverage['status']!='verified_exact_once':raise ValueError('ASSEMBLY_COVERAGE_FAILED')
    prim={p['primitive_id']:p for p in extraction['primitives']}
    originals={};geometries={};assets={};nodes={};proof_rows=[]
    groups={r['component_id']:identify('group',r['component_id']) for r in plan['component_tree']}
    for row in plan['component_tree']:
        cid=row['component_id'];gid=groups[cid]
        entry=next(e for e in library['components'] if e['component_id']==cid)
        parent=row['parent_id']
        if parent is not None and parent not in groups:raise ValueError('ASSEMBLY_PARENT_NOT_EXPORTED: '+parent)
        nodes[gid]={'id':gid,'kind':'group','name':entry['name'],'parent_id':groups.get(parent),
            'matrix':[1,0,0,1,0,0],'original_world_matrix':[1,0,0,1,0,0],'source_group_id':cid}
        placement=plan['placements'][cid];blob=resource(placement['svg']).read_bytes()
        geometry=json.loads(resource(placement['geometry']).read_text('utf-8'))
        verify_placement(placement,blob,geometry)
        originals[cid]=blob;geometries[cid]=geometry
    def add_asset(blob,vb):
        key='svg-'+digest(blob)
        assets.setdefault(key,{'svg':blob.decode('utf-8'),'viewBox':vb})
        return key
    for layer in plan['paint_layers']:
        if len(layer['primitive_ids'])!=1:raise ValueError('ATOMIC_PAINT_LAYER_REQUIRED')
        pid=layer['primitive_ids'][0];p=prim[pid];cid=layer['placement_ref'];source=plan['placements'][cid]
        if p.get('paint_order')!=layer['paint_order']:raise ValueError('LAYER_SOURCE_ORDER_CHANGED')
        original_ref=add_asset(originals[cid],source['svg_viewBox'])
        blob=filtered_svg(originals[cid],pid)
        geometry=deepcopy(geometries[cid]);geometry['primitives']=[g for g in geometry['primitives'] if g['primitive_id']==pid]
        direct=[pid] if pid in source['direct_primitive_ids'] else []
        placement=make_placement(cid,geometry,blob,extraction['source'],plan['canvas']['viewBox'],direct)
        verify_placement(placement,blob,geometry)
        ref=add_asset(blob,placement['svg_viewBox']);nid=identify('component',p['source']['paint_instance_id'])
        matrix=source['component_to_figure_matrix'][:]
        name=p.get('text_content') or f"{p['element_type']} {pid}"
        n={'id':nid,'kind':'component','name':name,'parent_id':groups[layer['owner_component_id']],
            'matrix':matrix,'original_world_matrix':matrix[:],'source_component_id':cid,
            'source_instance_id':pid,'source_paint_instance_id':p['source']['paint_instance_id'],
            'asset_ref':ref,'source_asset_ref':ref,'original_instance_asset_ref':original_ref,
            'placement':placement,'local_bbox':geometry['primitives'][0]['component_bbox'],
            'original_coordinates':p['figure_coordinates']['bbox'],'source_paint_order':p.get('paint_order'),
            'source_paint_orders':p.get('paint_orders',[]),'paint_rank':layer['sequence_index']}
        nodes[nid]=n
        proof_rows.append({'node_id':nid,'source_instance_id':pid,'asset_ref':ref,'original_asset_ref':original_ref,
            'matrix':matrix,'parent_id':n['parent_id'],'sequence_index':layer['sequence_index'],'placement':placement})
    proof={'protocol':'paperfigure-assembly-v1','source':extraction['source'],
        'producer_environment':extraction.get('producer_environment'),'scope':scope,
        'figure_coverage_status':plan['figure_coverage_status'],'coverage':coverage,
        'expected_primitive_ids':plan['expected_primitive_ids'],'layers':proof_rows,
        'group_parents':{gid:n['parent_id'] for gid,n in nodes.items() if n['kind']=='group'},
        'paint_identity':extraction['paint_identity'],'canvas':plan['canvas']}
    text=canonical(proof)
    scene={'schema_version':1,'protocol':'paperfigure-scene-v1','unit':'pt','nodes':nodes,'assets':assets,
        'selection':[],'editing_root':None,'catalogue':{'schema_version':1,'protocol':'paperfigure-group-v1','definitions':{}},
        'source':extraction['source'],'assembly':{'protocol':proof['protocol'],'proof_json':text,
            'sha256':digest(text.encode()),'current_state':'pristine'}}
    verify_scene_assembly(scene)
    return scene


def write_scene(primitives_path, library_path, output, *, scope='figure'):
    primitives_path=Path(primitives_path);library_path=Path(library_path)
    extraction=json.loads(primitives_path.read_text('utf-8-sig'));library=json.loads(library_path.read_text('utf-8-sig'))
    scene=assemble_scene(extraction,library,library_path.parent,scope=scope,source_root=primitives_path.parent)
    with new_output(output) as folder:
        write_json(folder/'scene.json',scene)
        write_json(folder/'assembly-verification.json',{'status':'verified','scope':scope,
            'assembly_sha256':scene['assembly']['sha256'],'source':scene['source'],
            'coverage':json.loads(scene['assembly']['proof_json'])['coverage']})
    return {'output':str(output),'scene':str(Path(output)/'scene.json'),'scope':scope,
        'components':sum(n['kind']=='component' for n in scene['nodes'].values()),'assembly_sha256':scene['assembly']['sha256']}
