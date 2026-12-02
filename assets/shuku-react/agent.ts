// A bridge to the current Agent session, not another chat or geometry engine.
import {C,G,clone} from './scene';
import type {FigureStore,Scene,FigureNode,ComponentPayload} from './scene';

type Parameters=Record<string,unknown>;
export interface AgentRequest {action:string;parameters?:Parameters;expected_revision?:number}
interface Options {document:string;title:string;fit:()=>void;management:(visible:boolean)=>void;onError:(e:unknown)=>void;whenRendered?:()=>Promise<void>}
const PREFIX='/__paperfigure_agent';
const summaries=new WeakMap<Scene['nodes'],{component_count:number;group_count:number;info:Map<string,ReturnType<typeof info>>}>();
function info(s:Scene,n:FigureNode){
  const ancestors=[];let parent=n.parent_id;while(parent){const p=s.nodes[parent];ancestors.push({id:p.id,name:p.name});parent=p.parent_id;}
  return {...clone(n),bounds:G.bounds(s,[n.id]),world_matrix:G.world(s,n.id),ancestors,children:G.children(s,n.id).map(child=>({id:child.id,name:child.name,kind:child.kind})),
    leaf_count:G.leaves(s,[n.id]).length};
}
export function selectionContext(store:FigureStore){
  const s=store.getSnapshot(),hit=store.getInteraction();let summary=summaries.get(s.nodes);
  if(!summary){const nodes=Object.values(s.nodes);summary={component_count:nodes.filter(n=>n.kind==='component').length,group_count:nodes.filter(n=>n.kind==='group').length,info:new Map()};summaries.set(s.nodes,summary);}
  return {revision:store.getRevision(),selected_ids:s.selection.slice(),editing_root:s.editing_root,
    hit_context:hit&&JSON.stringify(hit.selected_ids)===JSON.stringify(s.selection)?hit:null,
    selection:s.selection.map(id=>{let value=summary!.info.get(id);if(!value){value=info(s,s.nodes[id]);summary!.info.set(id,value);}return value;}),component_count:summary.component_count,
    group_count:summary.group_count};
}
function bundle(store:FigureStore,ids?:string[]):ComponentPayload{
  const original=store.getSnapshot(),chosen=ids||original.selection;
  if(!chosen.length)throw Error('尚未选中组件');
  const selected=new Set(chosen),roots=chosen.filter(id=>{let n=original.nodes[id];if(!n)throw Error('组件不存在：'+id);while(n.parent_id){if(selected.has(n.parent_id))return false;n=original.nodes[n.parent_id];}return true;});
  if(roots.length===1&&original.nodes[roots[0]].kind==='group')return G.payload(original,roots[0]);
  const s=G.scene(),id='pf-extract-'+crypto.randomUUID();
  s.nodes[id]={id,kind:'group',parent_id:null,matrix:[1,0,0,1,0,0],name:'提取的组件'};
  const copy=(key:string)=>{const n=clone(original.nodes[key]);s.nodes[key]=n;if(n.asset_ref)s.assets[n.asset_ref]=original.assets[n.asset_ref];for(const child of G.children(original,key))copy(child.id);};
  for(const key of roots){copy(key);s.nodes[key].matrix=G.world(original,key);s.nodes[key].parent_id=id;}
  return G.payload(s,id);
}
export async function performAgentAction(store:FigureStore,request:AgentRequest,options:Pick<Options,'fit'|'management'>){
  if(request.expected_revision!==undefined&&request.expected_revision!==store.getRevision())throw Error('STALE_SELECTION：页面或选择已经改变，请重新读取当前选择');
  const p=request.parameters||{},s=store.getSnapshot(),id=String(p.id||s.selection[0]||'');
  const command=(action:string,parameters:Parameters)=>store.command(action,parameters,request.expected_revision);
  const allowed=new Set(['select','enter_group','exit_group','group','ungroup','group_update','node_update','component_update',
    'selection_transform','group_reset','group_copy','group_paste','group_save','group_load','catalogue_import','delete','group_validate','component_add']);
  let result:unknown;
  switch(request.action){
    case 'selection':return selectionContext(store);
    case 'inspect':{
      const keys=(p.ids as string[])||s.selection;
      return {revision:store.getRevision(),nodes:keys.map(key=>{
        const n=s.nodes[key];if(!n)throw Error('组件不存在：'+key);
        const asset=n.asset_ref?s.assets[n.asset_ref]:null;
        const xml=asset?new DOMParser().parseFromString(asset.svg,'image/svg+xml'):null;
        return {...info(s,n),elements:xml?[...xml.querySelectorAll('[id]')].map(el=>({id:el.id,tag:el.localName,text:el.localName==='text'?el.textContent:undefined,
          fill:el.getAttribute('fill'),stroke:el.getAttribute('stroke')})):[],...(p.include_svg&&asset?{svg:asset.svg}:{} )};
      })};
    }
    case 'extract':case 'copy':return {payload:bundle(store,p.ids as string[]|undefined)};
    case 'split':result=await command('ungroup',{...p,id});break;
    case 'combine':result=await command('group',{...p,ids:p.ids||s.selection});break;
    case 'operate':{
      const operation=String(p.operation||'');if(!allowed.has(operation))throw Error('不支持的 Groups 操作');
      result=await command(operation,(p.parameters as Parameters)||{});if(operation==='group_load'||operation==='component_add')options.fit();break;
    }
    case 'paste':result=await store.add(p.payload as ComponentPayload,p.offset as number[]|undefined,request.expected_revision);options.fit();break;
    case 'patch_svg':{
      const n=s.nodes[id];if(!n?.asset_ref)throw Error('请用 inspect 找到需要修改的叶组件');
      let svg=p.svg as string|undefined;
      if(svg===undefined){
        const doc=new DOMParser().parseFromString(s.assets[n.asset_ref].svg,'image/svg+xml');
        const matches=[...doc.querySelectorAll(String(p.selector||''))];if(!matches.length)throw Error('SVG 选择器未匹配元素');
        for(const el of matches){
          if(p.text!==undefined){
            if(!['text','tspan'].includes(el.localName))throw Error('只能修改原生 text/tspan；路径字形不能伪装成文本');
            const old=new Set(el.textContent||''),text=String(p.text);
            if([...text].some(ch=>!old.has(ch)&&!(/\s/.test(ch))))throw Error('新增字符需要先用现有字体工具补齐嵌入子集，或提供完整资源的 SVG');
            el.textContent=text;
          }
          for(const [name,value]of Object.entries((p.attributes as Record<string,string>)||{}))el.setAttribute(name,String(value));
        }
        svg=new XMLSerializer().serializeToString(doc.documentElement);
      }
      result=await store.replaceSVG(id,svg,request.expected_revision);break;
    }
    case 'undo':await store.undo(request.expected_revision);break;
    case 'redo':await store.redo(request.expected_revision);break;
    case 'fit':options.fit();break;
    case 'management':options.management(Boolean(p.visible));break;
    case 'export_scene':return {scene:store.exportScene()};
    case 'import_scene':if(!await store.importScene(p.scene as Scene,()=>request.expected_revision===undefined||request.expected_revision===store.getRevision()))throw Error('STALE_SELECTION：请重新读取当前选择');options.fit();break;
    default:throw Error('不支持的 Agent 操作：'+request.action);
  }
  // Never return a second full scene for a tiny operation; the bridge checkpoints it.
  const operationResult=result as {result?:unknown}|undefined;
  return {status:'success',result:operationResult?.result||result&&!(result as {state?:unknown}).state&&result||null,...selectionContext(store)};
}

export function connectAgent(store:FigureStore,options:Options){
  const instance='pf-session-'+crypto.randomUUID();let disposed=false,registered=false,timer:ReturnType<typeof setTimeout>|undefined;
  let replaces:string|null=null;
  try{const key='paperfigure.agent-instance:'+options.document;replaces=sessionStorage.getItem(key);sessionStorage.setItem(key,instance);}catch{/* Storage is optional for standalone/private browsing. */}
  const seed=G.hash(JSON.stringify(store.exportScene()));
  let publishedContent=-1,publishing=Promise.resolve(),polling=false;
  let wantsFocus=false;
  const post=async(route:string,value:unknown)=>{
    const response=await fetch(PREFIX+route,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(value)});
    if(!response.ok)throw Error(await response.text());return response.json();
  };
  const publish=(force=false)=>{
    publishing=publishing.catch(()=>undefined).then(async()=>{
      if(disposed||!registered)return;
      const next=store.getContentRevision(),context=selectionContext(store);
      await post('/state',{instance,context,...(force||next!==publishedContent?{scene:store.exportScene()}: {})});publishedContent=next;
    });return publishing;
  };
  const perform=async(request:AgentRequest)=>{const answer=await performAgentAction(store,request,options);await options.whenRendered?.();await publish();return answer;};
  const focus=()=>{wantsFocus=true;if(registered)void post('/focus',{instance}).catch(()=>undefined);};
  const unsubscribe=store.subscribe(()=>{void publish().catch(()=>undefined);});
  const poll=async()=>{
    if(disposed||polling)return;polling=true;
    try{
      if(!registered){
        const answer=await post('/join',{instance,replaces,seed:await seed,document:options.document,title:options.title,scene:store.exportScene(),context:selectionContext(store)});
        registered=true;
        if(answer.scene){await store.importScene(answer.scene);options.fit();}
        if(wantsFocus)await post('/focus',{instance});
        publishedContent=-1;await publish(true);
      }
      const response=await fetch(PREFIX+'/poll?instance='+encodeURIComponent(instance),{cache:'no-store'});
      if(!response.ok){registered=false;throw Error('Agent bridge reconnecting');}
      const jobs=await response.json();
      for(const job of jobs){
        try{const result=await perform(job.request);await post('/reply',{instance,id:job.id,result});}
        catch(error){await post('/reply',{instance,id:job.id,error:error instanceof Error?error.message:String(error)});}
      }
    }catch{/* A standalone build can run without the optional local preview bridge. */}
    finally{polling=false;if(!disposed)timer=setTimeout(poll,registered?400:2500);}
  };
  // Reuse a browser Agent's WebMCP when available. The terminal bridge works otherwise.
  const modelContext=(navigator as unknown as {modelContext?:{registerTool:(tool:unknown)=>void;unregisterTool:(name:string)=>void}}).modelContext;
  const names:string[]=[];
  if(modelContext){
    for(const [kind,description,schema]of [
      ['selection','Read the currently selected paper figure components and their source identities.',{type:'object',properties:{}}],
      ['action','Edit/extract/split/combine/copy/reuse selected original components through the existing Groups core. No redraw or chat.',{type:'object',properties:{action:{type:'string'},parameters:{type:'object'},expected_revision:{type:'number'}},required:['action']}]
    ] as const){
      const name='paperfigure_'+kind+'_'+instance.slice(-8);names.push(name);
      modelContext.registerTool({name,description,inputSchema:schema,execute:async(request:AgentRequest)=>({content:[{type:'text',text:JSON.stringify(kind==='selection'?selectionContext(store):await perform(request))}]})});
    }
  }
  void poll();
  return {instance,focus,perform,dispose(){disposed=true;unsubscribe();if(timer)clearTimeout(timer);for(const name of names)modelContext?.unregisterTool(name);}};
}
