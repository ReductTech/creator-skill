"""Reference consumer of an explicit placement plan, not a grouping/assembly engine.

No recognition or geometry calculation occurs here. Each recorded paint layer
selects original primitives from its own instance SVG. The existing clipboard
namespace utility protects references; all coordinate maps come from the plan.
"""
import argparse
import json
from pathlib import Path
import shutil

if not __package__:
    import sys
    sys.path.insert(0,str(Path(__file__).resolve().parents[3]))
    __package__='scripts.component_extraction.examples'

from ..component_placement import verify_placement, validate_coverage, PROTOCOL
from ...visual_evaluation.common import new_output,write_json


RENDER=r'''
const data=JSON.parse(document.querySelector('#placement-data').textContent);
const plan=data.plan, NS='http://www.w3.org/2000/svg';
const root=document.querySelector('#figure');
const box=plan.canvas.viewBox;
root.setAttribute('viewBox',box.join(' '));
root.setAttribute('width',box[2]+'pt');root.setAttribute('height',box[3]+'pt');
window.placementAssembly={status:'loading',rendered_primitive_ids:[]};
(async()=>{
  if(plan.atomic_component_assembly.missing_paint_order_ids.length)
    throw Error('Missing original paint order: use original replay or verify the record first');
  for(const layer of plan.paint_layers){
    const placement=plan.placements[layer.placement_ref];
    const xml=PaperFigureClipboard.namespaceSVG(data.svgs[layer.placement_ref],
      'placement-layer-'+layer.sequence_index,placement.source_instance_id);
    const svg=new DOMParser().parseFromString(xml,'image/svg+xml').documentElement;
    const keep=new Set(layer.primitive_ids);
    for(const node of [...svg.querySelectorAll('[data-primitive-id]')])
      if(!keep.has(node.getAttribute('data-primitive-id')))node.remove();
    const ids=[...svg.querySelectorAll('[data-primitive-id]')].map(n=>n.getAttribute('data-primitive-id'));
    if(ids.length!==keep.size || ids.some(id=>!keep.has(id)))throw Error('Layer member coverage differs');
    // Same local coordinate system as the actual source SVG, including any
    // negative/nonzero viewBox origin. No padding or CSS px calculation.
    const vb=placement.svg_viewBox;
    for(const [key,value] of Object.entries({x:vb[0],y:vb[1],width:vb[2],height:vb[3]}))svg.setAttribute(key,String(value));
    svg.setAttribute('preserveAspectRatio','none');
    // SVG's UA rule hides overflow for nested svg, unlike a standalone root.
    // Preserve explicit clipping; do not introduce a new component viewport clip.
    if(!svg.hasAttribute('overflow') && !svg.style.overflow)
      svg.setAttribute('overflow',placement.svg_root_overflow_policy.standalone_default);
    const group=document.createElementNS(NS,'g');
    group.setAttribute('transform','matrix('+placement.component_to_figure_matrix.join(' ')+')');
    group.setAttribute('data-source-instance-id',placement.source_instance_id);
    group.setAttribute('data-paint-sequence-index',layer.sequence_index);
    group.append(document.importNode(svg,true));root.append(group);
    placementAssembly.rendered_primitive_ids.push(...ids);
  }
  const counts=new Map();for(const id of placementAssembly.rendered_primitive_ids)counts.set(id,(counts.get(id)||0)+1);
  const expected=new Set(plan.expected_primitive_ids);
  const missing=[...expected].filter(id=>!counts.has(id));
  const extra=[...counts.keys()].filter(id=>!expected.has(id));
  const duplicate=[...counts].filter(([,n])=>n!==1).map(([id])=>id);
  placementAssembly.member_coverage={missing_primitive_ids:missing,extra_primitive_ids:extra,duplicate_primitive_ids:duplicate,
    expected_count:expected.size,actual_count:placementAssembly.rendered_primitive_ids.length};
  if(missing.length||extra.length||duplicate.length)throw Error('Global member coverage failed');
  await document.fonts.ready;
  await Promise.all([...root.querySelectorAll('image')].map(async node=>{
    const image=new Image();image.src=node.getAttribute('href')||node.getAttributeNS('http://www.w3.org/1999/xlink','href');await image.decode();
  }));
  await new Promise(resolve=>requestAnimationFrame(()=>requestAnimationFrame(resolve)));
  placementAssembly.status='verified';
})().catch(error=>{placementAssembly.status='failed';placementAssembly.error=String(error);console.error(error)});
'''


def write_example(plan,library_root,output):
    if plan.get('protocol')!=PROTOCOL:raise ValueError('Unknown placement plan protocol')
    if plan['member_coverage']['status']!='verified_exact_once':raise ValueError('Placement plan member coverage not verified')
    library_root=Path(library_root).resolve();output=Path(output);svgs={}
    used={row['placement_ref'] for row in plan['paint_layers']}
    for key in sorted(used):
        placement=plan['placements'][key]
        def source(name):
            path=(library_root/name).resolve()
            if not path.is_relative_to(library_root):raise ValueError('Placement asset leaves original library root')
            return path
        svg=source(placement['svg']).read_bytes()
        geometry=json.loads(source(placement['geometry']).read_text('utf-8'))
        verify_placement(placement,svg,geometry);svgs[key]=svg.decode('utf-8')
    with new_output(output) as folder:
        shutil.copy2(Path(__file__).parents[1]/'web/component-clipboard.js',folder/'component-clipboard.js')
        data=json.dumps({'plan':plan,'svgs':svgs},ensure_ascii=False).replace('<','\\u003c')
        # Only the outer canvas sets pt/CSS sizing. All nested numbers are
        # unitless figure/instance coordinates from placement, never CSS px.
        document='<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>按 placement 原位放置的实际组件</title><style>body{margin:0;background:white}#figure{display:block;max-width:none}</style><svg id="figure" xmlns="http://www.w3.org/2000/svg"></svg><script id="placement-data" type="application/json">'+data+'</script><script src="component-clipboard.js"></script><script>'+RENDER+'</script></html>'
        (folder/'assembly.html').write_text(document,encoding='utf-8')
        write_json(folder/'assembly-plan.json',plan)
        coverage=validate_coverage(plan,[pid for layer in plan['paint_layers'] for pid in layer['primitive_ids']])
        write_json(folder/'member-coverage.json',coverage)
    return {'output':str(output),'html':str(output/'assembly.html'),
        'member_coverage':coverage,'browser_status':'must_verify_placementAssembly_status_after_opening',
        'scope':'Reference rendering of explicit placement paint layers; no grouping, fitting or automatic decisions'}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--plan',type=Path,required=True);parser.add_argument('--library-root',type=Path,required=True)
    parser.add_argument('--output',type=Path,required=True);args=parser.parse_args()
    print(json.dumps(write_example(json.loads(args.plan.read_text('utf-8')),args.library_root,args.output),ensure_ascii=False))


if __name__=='__main__':main()
