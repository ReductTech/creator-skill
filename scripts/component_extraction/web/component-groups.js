/* PaperFigure group v1: one transactional data/affine core for browser and Node. */
(function(global){
  'use strict';
  const PROTOCOL='paperfigure-group-v1',SCENE='paperfigure-scene-v1',I=[1,0,0,1,0,0];
  class GroupError extends Error{constructor(code,message){super(message);this.code=code;}}
  const fail=(c,m)=>{throw new GroupError(c,m);};
  const clone=x=>JSON.parse(JSON.stringify(x));
  const id=kind=>'pf-'+kind+'-'+global.crypto.randomUUID();
  const finite=x=>typeof x==='number'&&Number.isFinite(x);
  const matrix=m=>{if(!Array.isArray(m)||m.length!==6||!m.every(finite)||m[0]*m[3]-m[1]*m[2]===0)fail('INVALID_MATRIX','需要有限、可逆的六项仿射矩阵');return m;};
  function mul(a,b){return [a[0]*b[0]+a[2]*b[1],a[1]*b[0]+a[3]*b[1],a[0]*b[2]+a[2]*b[3],a[1]*b[2]+a[3]*b[3],a[0]*b[4]+a[2]*b[5]+a[4],a[1]*b[4]+a[3]*b[5]+a[5]];}
  function inv(m){matrix(m);const [a,b,c,d,e,f]=m,q=a*d-b*c;return [d/q,-b/q,-c/q,a/q,(c*f-d*e)/q,(b*e-a*f)/q];}
  const point=(m,p)=>[m[0]*p[0]+m[2]*p[1]+m[4],m[1]*p[0]+m[3]*p[1]+m[5]];
  const translate=(x,y)=>[1,0,0,1,x,y];
  function box(b){if(!Array.isArray(b)||b.length!==4||!b.every(finite)||b[2]<b[0]||b[3]<b[1])fail('INVALID_BOUNDS','几何边界必须是有限的 [x0,y0,x1,y1]');return b;}
  function mapBox(b,m){const ps=[[b[0],b[1]],[b[2],b[1]],[b[2],b[3]],[b[0],b[3]]].map(p=>point(m,p));return [Math.min(...ps.map(p=>p[0])),Math.min(...ps.map(p=>p[1])),Math.max(...ps.map(p=>p[0])),Math.max(...ps.map(p=>p[1]))];}
  const union=bs=>bs.length?[Math.min(...bs.map(b=>b[0])),Math.min(...bs.map(b=>b[1])),Math.max(...bs.map(b=>b[2])),Math.max(...bs.map(b=>b[3]))]:null;
  const children=(s,p)=>Object.values(s.nodes).filter(n=>n.parent_id===p);
  function node(s,key){const n=s.nodes[key];if(!n)fail('NODE_NOT_FOUND','组件或组合不存在：'+key);return n;}
  function descendants(s,key){const out=[node(s,key)];for(const c of children(s,key))out.push(...descendants(s,c.id));return out;}
  function world(s,key){const n=node(s,key);return n.parent_id?mul(world(s,n.parent_id),n.matrix):n.matrix.slice();}
  function leaves(s,keys){const seen=new Set();for(const key of keys)for(const n of descendants(s,key))if(n.kind==='component')seen.add(n.id);return [...seen].map(k=>s.nodes[k]).sort((a,b)=>a.paint_rank-b.paint_rank||a.id.localeCompare(b.id));}
  function bounds(s,keys){return union(leaves(s,keys).map(n=>mapBox(n.local_bbox,world(s,n.id))));}
  function roots(s){return children(s,null).map(n=>n.id);}
  function scene(){return {schema_version:1,protocol:SCENE,unit:'pt',nodes:{},assets:{},selection:[],editing_root:null,catalogue:{schema_version:1,protocol:PROTOCOL,definitions:{}}};}
  function validate(s){
    if(!s||s.protocol!==SCENE||s.unit!=='pt'||!s.nodes||!s.assets)fail('INVALID_SCENE','不支持的画布协议');
    const ns=Object.values(s.nodes);if(ns.length>1000)fail('LIMIT_EXCEEDED','画布最多支持 1000 个节点');
    for(const [key,n] of Object.entries(s.nodes)){
      if(n.id!==key||!['component','group'].includes(n.kind))fail('INVALID_NODE','节点身份或类型无效');matrix(n.matrix);
      if(n.parent_id && (!s.nodes[n.parent_id]||s.nodes[n.parent_id].kind!=='group'))fail('INVALID_PARENT','父级必须是现有组合');
      const chain=new Set([key]);let p=n.parent_id;
      while(p){if(!s.nodes[p]||s.nodes[p].kind!=='group')fail('INVALID_PARENT','父级必须是现有组合');if(chain.has(p))fail('CYCLE','组合不能形成循环');chain.add(p);if(chain.size>32)fail('DEPTH_EXCEEDED','组合层级最多 32 层');p=s.nodes[p].parent_id;}
      if(n.kind==='component'){
        box(n.local_bbox);if(!s.assets[n.asset_ref]||typeof s.assets[n.asset_ref].svg!=='string'||!n.source_component_id)fail('ASSET_MISSING','缺少原始 SVG 或来源身份');
        if(!finite(n.paint_rank))fail('INVALID_PAINT_ORDER','画布绘制顺序缺失');
        const vb=s.assets[n.asset_ref].viewBox;if(!Array.isArray(vb)||vb.length!==4||!vb.every(finite)||vb[2]<=0||vb[3]<=0)fail('INVALID_VIEWBOX','素材 viewBox 无效');
      }else if(!children(s,key).length)fail('EMPTY_GROUP','组合不能为空');
    }
    const order=ns.filter(n=>n.kind==='component').map(n=>n.paint_rank);if(new Set(order).size!==order.length)fail('INVALID_PAINT_ORDER','绘制序号必须唯一');
    for(const k of s.selection||[])node(s,k);
    if(s.editing_root && node(s,s.editing_root).kind!=='group')fail('INVALID_EDIT_ROOT','编辑范围必须为组合');
    return {node_count:ns.length,component_count:order.length,group_count:ns.length-order.length,root_ids:roots(s),maximum_depth:Math.max(0,...ns.map(n=>{let d=0,p=n.parent_id;while(p){d++;p=s.nodes[p].parent_id;}return d;})),paint_order:leaves(s,roots(s)).map(n=>n.id),status:'verified'};
  }
  const stable=x=>JSON.stringify((function sort(v){return Array.isArray(v)?v.map(sort):v&&typeof v==='object'?Object.fromEntries(Object.keys(v).sort().map(k=>[k,sort(v[k])])):v;})(x));
  async function hash(text){return [...new Uint8Array(await global.crypto.subtle.digest('SHA-256',new TextEncoder().encode(text)))].map(n=>n.toString(16).padStart(2,'0')).join('');}
  async function asset(s,svg,viewBox){const key='svg-'+await hash(svg);if(!s.assets[key])s.assets[key]={svg,viewBox:clone(viewBox)};else if(s.assets[key].svg!==svg)fail('ASSET_COLLISION','素材摘要冲突');return key;}
  function requireGroup(s,key){const n=node(s,key);if(n.kind!=='group')fail('NOT_GROUP','此操作需要组合');return n;}
  function selection(s,keys){if(!Array.isArray(keys)||new Set(keys).size!==keys.length)fail('INVALID_SELECTION','选择必须是互不重复的 ID 数组');for(const k of keys)node(s,k);return keys;}
  function siblings(s,keys){selection(s,keys);if(keys.length<2)fail('SELECTION_TOO_SMALL','至少选择两个同级节点');const parent=node(s,keys[0]).parent_id;if(keys.some(k=>node(s,k).parent_id!==parent))fail('NOT_SIBLINGS','请进入同一组合范围后选择同级节点');return parent;}
  function resetSnapshot(s,key){return {parent_id:node(s,key).parent_id,nodes:Object.fromEntries(descendants(s,key).map(n=>[n.id,{parent_id:n.parent_id,matrix:n.matrix.slice()}]))};}
  function transform(s,key,p){
    const n=node(s,key);let w=world(s,key),t=I.slice();
    if(p.scale!==undefined){if(!finite(p.scale)||p.scale<=0)fail('INVALID_SCALE','缩放系数必须大于零');const b=bounds(s,[key]),pivot=p.pivot||[b[0],b[1]];if(!Array.isArray(pivot)||pivot.length!==2||!pivot.every(finite))fail('INVALID_PIVOT','缩放中心无效');t=mul(translate(...pivot),mul([p.scale,0,0,p.scale,0,0],translate(-pivot[0],-pivot[1])));}
    if(p.translate!==undefined){if(!Array.isArray(p.translate)||p.translate.length!==2||!p.translate.every(finite))fail('INVALID_TRANSLATION','位移需要两个有限数值');t=mul(translate(...p.translate),t);}
    w=mul(t,w);n.matrix=n.parent_id?mul(inv(world(s,n.parent_id)),w):w;
    if(p.name!==undefined){if(typeof p.name!=='string'||!p.name.trim())fail('INVALID_NAME','名称不能为空');n.name=p.name.trim();}
    if(p.width!==undefined||p.height!==undefined||p.scale_x!==undefined||p.scale_y!==undefined)fail('NON_UNIFORM_GROUP_SCALE','组合使用一个统一 scale 保持比例');
  }
  function bundle(s,key){
    requireGroup(s,key);const selected=descendants(s,key),keys=new Set(selected.map(n=>n.id)),assets={};
    const nodes=selected.map(n=>{const r=clone(n);if(n.id===key){r.parent_id=null;r.matrix=world(s,key);}if(r.asset_ref)assets[r.asset_ref]=clone(s.assets[r.asset_ref]);return r;});
    return {schema_version:1,protocol:PROTOCOL,unit:'pt',root_id:key,nodes,assets,paint_order:leaves(s,[key]).map(n=>n.id)};
  }
  function checkBundle(b){
    if(!b||b.protocol!==PROTOCOL||b.schema_version!==1||b.unit!=='pt'||!Array.isArray(b.nodes)||!b.assets)fail('INVALID_GROUP_PAYLOAD','不支持的组合协议');
    const s=scene();for(const n of b.nodes){if(s.nodes[n.id])fail('DUPLICATE_NODE','组合中节点 ID 重复');s.nodes[n.id]=clone(n);}s.assets=clone(b.assets);validate(s);
    requireGroup(s,b.root_id);if(roots(s).length!==1||roots(s)[0]!==b.root_id)fail('INVALID_GROUP_ROOT','组合必须只有一个根节点');
    const actual=leaves(s,[b.root_id]).map(n=>n.id);if(stable(actual)!==stable(b.paint_order))fail('INVALID_PAINT_ORDER','组合顺序与图元序号不符');
    if(new TextEncoder().encode(JSON.stringify(b)).length>50*1024*1024)fail('LIMIT_EXCEEDED','组合数据超过 50 MiB');return s;
  }
  function validatePayload(p){if(!p||p.type!=='paperfigure.component'||p.version!==2||p.kind!=='group'||p.group_protocol!==PROTOCOL)fail('INVALID_GROUP_PAYLOAD','不支持的组合剪贴板版本');checkBundle(p.bundle);if(p.group_id!==p.bundle.root_id)fail('INVALID_GROUP_ROOT','组合 ID 与根节点不同');return p;}
  function payload(s,key){const n=requireGroup(s,key);return {type:'paperfigure.component',version:2,kind:'group',group_protocol:PROTOCOL,group_id:key,sourceComponentId:n.source_group_definition_id||n.source_group_id||key,name:n.name,bundle:bundle(s,key)};}
  function rekeyLayout(layout,map){if(!layout)return null;return {parent_id:map[layout.parent_id]||null,nodes:Object.fromEntries(Object.entries(layout.nodes).filter(([k])=>map[k]).map(([k,v])=>[map[k],{parent_id:map[v.parent_id]||null,matrix:v.matrix.slice()}]))};}
  async function paste(s,b,p){
    checkBundle(b);const map=Object.fromEntries(b.nodes.map(n=>[n.id,id(n.kind)]));
    for(const [key,a] of Object.entries(b.assets)){const expected='svg-'+await hash(a.svg);if(key!==expected)fail('ASSET_HASH_MISMATCH','组合中的原始 SVG 摘要不符');if(!s.assets[key])s.assets[key]=clone(a);}
    let rank=Math.max(-1,...Object.values(s.nodes).filter(n=>n.kind==='component').map(n=>n.paint_rank));
    const ranks=Object.fromEntries(b.paint_order.map(k=>[k,++rank]));
    for(const original of b.nodes){const n=clone(original);n.id=map[n.id];n.parent_id=map[n.parent_id]||null;n.source_instance_id=original.source_instance_id||original.id;
      if(n.kind==='group'){n.source_group_id=original.source_group_id||original.id;n.reset_layout=rekeyLayout(n.reset_layout,map);}
      else {n.paint_rank=ranks[original.id];n.asset_ref=original.asset_ref;}
      s.nodes[n.id]=n;
    }
    const root=map[b.root_id];transform(s,root,{translate:p.offset||[24,24]});s.nodes[root].reset_layout=resetSnapshot(s,root);s.selection=[root];s.editing_root=null;
    for(const n of descendants(s,root))if(n.kind==='group'&&!n.reset_layout)n.reset_layout=resetSnapshot(s,n.id);
    return {group_id:root,id_map:map,component_ids:leaves(s,[root]).map(n=>n.id)};
  }
  async function definition(s,key,name){
    const b=bundle(s,key),map=Object.fromEntries(b.nodes.map((n,i)=>[n.id,'node-'+i]));
    const nodes=b.nodes.map(n=>{const r=clone(n);r.id=map[n.id];r.parent_id=map[n.parent_id]||null;delete r.reset_layout;delete r.source_group_id;delete r.source_group_definition_id;
      if(n.id===b.root_id){r.matrix[4]=0;r.matrix[5]=0;}return r;});
    const canonical={...b,root_id:map[b.root_id],nodes,paint_order:b.paint_order.map(k=>map[k])};
    const identity=clone(canonical);for(const n of identity.nodes){delete n.name;delete n.original_world_matrix;delete n.source_instance_id;if(n.kind==='component')n.paint_rank=identity.paint_order.indexOf(n.id);}
    const definition_id='pf-group-asset-'+await hash(stable(identity));
    return {definition_id,protocol:PROTOCOL,name:name||node(s,key).name,source_group_id:key,source_instance_ids:leaves(s,[key]).map(n=>n.source_instance_id),
      component_count:b.paint_order.length,hierarchy:canonical.nodes.map(n=>({id:n.id,parent_id:n.parent_id,kind:n.kind,name:n.name,source_component_id:n.source_component_id||null})),bundle:canonical};
  }
  async function verifyDefinition(d){if(!d||d.protocol!==PROTOCOL)fail('INVALID_DEFINITION','组合素材协议无效');const s=checkBundle(d.bundle),actual=await definition(s,d.bundle.root_id,d.name);if(d.definition_id!==actual.definition_id)fail('DEFINITION_HASH_MISMATCH','组合素材定义与内容摘要不符');return true;}
  async function verifyAssets(assets){for(const [key,a]of Object.entries(assets))if(key!=='svg-'+await hash(a.svg))fail('ASSET_HASH_MISMATCH','原始 SVG 与素材摘要不符');return true;}
  async function operate(input,action,p={}){
    try{
      if(!p||typeof p!=='object'||Array.isArray(p))fail('INVALID_PARAMETERS','parameters 必须是对象');
      validate(input);const s=clone(input);let result={};
      switch(action){
        case 'component_add':{
          if(typeof p.svg!=='string'||!p.source_component_id)fail('INVALID_COMPONENT','需要独立 SVG 和原来源组件 ID');
          const vb=p.viewBox;if(!Array.isArray(vb)||vb.length!==4||!vb.every(finite)||vb[2]<=0||vb[3]<=0)fail('INVALID_VIEWBOX','必须提供实际 SVG viewBox');
          const key=id('component'),m=p.matrix||[1,0,0,1,-vb[0],-vb[1]];matrix(m);
          const a=await asset(s,p.svg,vb);const rank=Math.max(-1,...Object.values(s.nodes).filter(n=>n.kind==='component').map(n=>n.paint_rank))+1;
          s.nodes[key]={id:key,kind:'component',name:p.name||'组件',parent_id:null,matrix:m.slice(),original_world_matrix:m.slice(),
            source_component_id:p.source_component_id,source_instance_id:p.source_instance_id||p.source_component_id,
            asset_ref:a,local_bbox:clone(p.local_bbox||[vb[0],vb[1],vb[0]+vb[2],vb[1]+vb[3]]),placement:clone(p.placement||null),
            original_coordinates:clone(p.original_coordinates||p.placement?.figure_bbox||null),source_paint_order:clone(p.paint_order??p.placement?.paint_sequence??null),paint_rank:rank};
          s.selection=[key];result={component_id:key};break;
        }
        case 'select':s.selection=selection(s,p.ids||[]).slice();break;
        case 'enter_group':requireGroup(s,p.id);s.editing_root=p.id;s.selection=[];break;
        case 'exit_group':s.editing_root=s.editing_root?node(s,s.editing_root).parent_id:null;s.selection=[];break;
        case 'group':{
          const keys=p.ids||s.selection,parent=siblings(s,keys),key=id('group');
          s.nodes[key]={id:key,kind:'group',name:p.name||'新组合',parent_id:parent,matrix:I.slice(),source_group_id:key};
          for(const k of keys)s.nodes[k].parent_id=key;s.nodes[key].reset_layout=resetSnapshot(s,key);s.selection=[key];result={group_id:key};break;
        }
        case 'ungroup':{
          const g=requireGroup(s,p.id||s.selection[0]),cs=children(s,g.id);for(const n of cs){n.matrix=mul(g.matrix,n.matrix);n.parent_id=g.parent_id;}
          delete s.nodes[g.id];if(s.editing_root===g.id)s.editing_root=g.parent_id;s.selection=cs.map(n=>n.id);result={component_ids:s.selection.slice()};break;
        }
        case 'group_update':{
          const g=requireGroup(s,p.id),gm=world(s,g.id);
          for(const key of p.add_ids||[]){const n=node(s,key);if(descendants(s,key).some(v=>v.id===g.id))fail('CYCLE','不能把组合的祖先移入自身');const w=world(s,key);n.parent_id=g.id;n.matrix=mul(inv(gm),w);}
          for(const key of p.remove_ids||[]){const n=node(s,key);if(n.parent_id!==g.id)fail('NOT_DIRECT_CHILD','移出的节点必须是组合直接成员');const w=world(s,key);n.parent_id=g.parent_id;n.matrix=g.parent_id?mul(inv(world(s,g.parent_id)),w):w;}
          transform(s,p.id,p);result={id:p.id};break;
        }
        case 'node_update':transform(s,p.id,p);result={id:p.id};break;
        case 'component_update':{
          const n=node(s,p.id);if(n.kind!=='component')fail('NOT_COMPONENT','独立组件操作不能用于组合');
          if(p.matrix){matrix(p.matrix);n.matrix=p.matrix.slice();}if(p.local_bbox)n.local_bbox=clone(box(p.local_bbox));result={id:p.id};break;
        }
        case 'selection_transform':{
          const keys=selection(s,p.ids||s.selection),chosen=new Set(keys);
          for(const k of keys){let parent=node(s,k).parent_id;while(parent){if(chosen.has(parent))fail('OVERLAPPING_SELECTION','父级及其后代不能同时变换');parent=node(s,parent).parent_id;}}
          const b=bounds(s,keys);if(!b)fail('EMPTY_SELECTION','没有可变换的组件');
          for(const k of keys)transform(s,k,{...p,pivot:p.pivot||b.slice(0,2)});break;
        }
        case 'group_reset':{
          const g=requireGroup(s,p.id),r=g.reset_layout;if(!r)fail('ORIGINAL_LAYOUT_UNAVAILABLE','此组合没有创建时布局，可重新加载已保存素材');
          const now=descendants(s,g.id).map(n=>n.id).sort();if(stable(now)!==stable(Object.keys(r.nodes).sort())||g.parent_id!==r.parent_id||now.some(k=>s.nodes[k].parent_id!==r.nodes[k].parent_id))fail('LAYOUT_HIERARCHY_CHANGED','成员或层级已改变，不能静默恢复旧布局');
          for(const [key,value] of Object.entries(r.nodes))s.nodes[key].matrix=value.matrix.slice();result={group_id:g.id};break;
        }
        case 'group_copy':result={payload:payload(s,p.id||s.selection[0])};break;
        case 'group_paste':validatePayload(p.payload);result=await paste(s,p.payload.bundle,p);break;
        case 'group_save':{
          const d=await definition(s,p.id||s.selection[0],p.name);const existing=!!s.catalogue.definitions[d.definition_id];
          s.catalogue.definitions[d.definition_id]=d;node(s,p.id||s.selection[0]).source_group_definition_id=d.definition_id;result={definition:d,reused_definition:existing};break;
        }
        case 'group_load':{
          const d=p.definition||s.catalogue.definitions[p.definition_id];if(!d)fail('DEFINITION_NOT_FOUND','组合素材不存在');
          await verifyDefinition(d);result=await paste(s,d.bundle,p);s.nodes[result.group_id].source_group_definition_id=d.definition_id;
          s.nodes[result.group_id].name=d.name;s.nodes[result.group_id].reset_layout=resetSnapshot(s,result.group_id);break;
        }
        case 'catalogue_import':{
          const c=p.catalogue;if(!c||c.protocol!==PROTOCOL||c.schema_version!==1||!c.definitions)fail('INVALID_CATALOGUE','需要独立组合素材目录');
          for(const [key,d]of Object.entries(c.definitions)){await verifyDefinition(d);if(key!==d.definition_id)fail('INVALID_DEFINITION','目录键与定义 ID 不同');s.catalogue.definitions[key]=clone(d);}break;
        }
        case 'delete':{
          const keys=p.ids||s.selection;for(const k of keys)if(s.nodes[k])for(const n of descendants(s,k))delete s.nodes[n.id];
          let empty;do{empty=Object.values(s.nodes).filter(n=>n.kind==='group'&&!children(s,n.id).length);for(const n of empty)delete s.nodes[n.id];}while(empty.length);
          s.selection=[];if(!s.nodes[s.editing_root])s.editing_root=null;break;
        }
        case 'group_validate':await verifyAssets(s.assets);result={...validate(s),asset_hashes:'verified',browser_rendering:'not_tested_by_data_operation'};break;
        default:fail('UNKNOWN_OPERATION','未知组合操作：'+action);
      }
      const verification=validate(s);return {schema_version:1,status:'success',action,result,state:s,verification};
    }catch(e){return {schema_version:1,status:'error',action,error:{code:e.code||'GROUP_OPERATION_FAILED',message:e.message},state:input};}
  }
  global.PaperFigureGroups={protocol:PROTOCOL,scene,operate,validate,validatePayload,verifyDefinition,verifyAssets,checkBundle,payload,bundle,world,bounds,leaves,children,roots,mul,inv,mapBox,union,stable,hash,GroupError};
  if(typeof module!=='undefined'&&module.exports)module.exports=global.PaperFigureGroups;
})(typeof window!=='undefined'?window:globalThis);
