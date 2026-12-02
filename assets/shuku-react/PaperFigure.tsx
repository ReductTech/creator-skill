import {useEffect,useLayoutEffect,useRef,useState,useSyncExternalStore,useMemo,useCallback,memo} from 'react';
import {createPortal} from 'react-dom';
import type {PointerEvent as ReactPointerEvent} from 'react';
import {C,G,createFigureStore,sceneBounds,downloadJSON} from './scene';
import type {Scene,FigureNode,FigureStore,Box,ComponentPayload} from './scene';
import {mountSVG} from './svg-runtime';
import {connectAgent} from './agent';
import {SVGHitIndex,PICK_RADIUS,directTarget,normalTarget,overlapTargets} from './picking';
import type {Hit,PickTarget,Point} from './picking';
import './paperfigure.css';

// A same-page fallback for embedded browsers that consume clipboard shortcuts.
// Kept out of the scene, source assets, persistent history and Agent protocol.
let pageClipboard:ComponentPayload|null=null;
const clipboardChanges=new EventTarget();
function rememberClipboard(value:ComponentPayload){pageClipboard=value;clipboardChanges.dispatchEvent(new Event('change'));}

interface Props {
  scene?: Scene; src?: string; title?: string; editable?: boolean;
  onChange?: (scene: Scene) => void; onReady?: (store: FigureStore) => void;
}
const SVGComponent=memo(function SVGComponent({node,scene,onLoad,onError}: {node:FigureNode;scene:Scene;onLoad:(id:string)=>void;onError:(message:string)=>void}) {
  const ref=useRef<HTMLDivElement>(null);
  const renders=useRef(0);renders.current++;
  const unique=useRef('pf-render-'+crypto.randomUUID());
  const asset=scene.assets[node.asset_ref!],v=asset.viewBox,w=G.world(scene,node.id);
  const m=[...w]; m[4]+=w[0]*v[0]+w[2]*v[1]; m[5]+=w[1]*v[0]+w[3]*v[1];
  useLayoutEffect(()=>{
    let active=true;
    ref.current!.dataset.resourceReady='false';
    mountSVG(ref.current!,asset.svg,node.asset_ref!,unique.current,node.source_component_id!).then(()=>{if(active){ref.current!.dataset.resourceReady='true';onLoad(node.id+'@'+node.asset_ref);}}).catch(e=>{if(active)onError(`${node.name}: ${e.message}`);});
    return ()=>{active=false;};
  },[asset.svg,node.asset_ref,node.id,node.source_component_id]);
  return <div ref={ref} className="pf-native-component" data-node-id={node.id} data-pf-render-count={renders.current} title={node.name}
    style={{width:v[2],height:v[3],transform:`matrix(${m.join(',')})`}} />;
});

export function PaperFigure({scene:initial,src,title='论文图',editable=true,onChange,onReady}:Props) {
  const store=useMemo(()=>createFigureStore(),[]);
  const root=useRef<HTMLElement>(null),agent=useRef<ReturnType<typeof connectAgent>|null>(null);
  const state=useSyncExternalStore(store.subscribe,store.getSnapshot,store.getSnapshot);
  const viewport=useRef<HTMLDivElement>(null),file=useRef<HTMLInputElement>(null),readyNodes=useRef(new Set<string>());
  const callbacks=useRef({onChange,onReady}); callbacks.current={onChange,onReady};
  const notifiedEpoch=useRef(-1);
  const [management,setManagement]=useState(false),[status,setStatus]=useState('正在加载组件…'),[error,setError]=useState('');
  const [hasClipboard,setHasClipboard]=useState(Boolean(pageClipboard)),[notice,setNotice]=useState('');
  const [actionsHost,setActionsHost]=useState<HTMLElement|null>(null);
  const editing=editable;
  const [loaded,setLoaded]=useState(false),[ready,setReady]=useState(false),[name,setName]=useState('');
  const [epoch,setEpoch]=useState(0);
  const [rubber,setRubber]=useState<Box|null>(null);
  const hitIndex=useMemo(()=>new SVGHitIndex(),[]);
  const [hover,setHover]=useState<{target:PickTarget;point:Point;count:number}|null>(null);
  const [screen,setScreen]=useState<{left:number;top:number;width:number;height:number;viewWidth:number;viewHeight:number}|null>(null);
  const hoverFrame=useRef<number|null>(null),hoverPoint=useRef<(Point&{alt:boolean})|null>(null);
  const [targetMenu,setTargetMenu]=useState<{point:Point;hits:Hit[];targets:PickTarget[]}|null>(null);
  const menuElement=useRef<HTMLDivElement>(null),timingSerial=useRef(0);
  const selectionTask=useRef<Promise<void>>(Promise.resolve());
  const lastPick=useRef<{point:Point;hits:Hit[];geometry:string}|null>(null),secondaryHandled=useRef(false);
  const pickCost=useRef({ms:0,cached:false});
  const [size,setSize]=useState([1600,900]),[fit,setFit]=useState<Box>([0,0,1600,900]);
  const camera=useMemo(()=>{
    const pad=24,scale=Math.min((size[0]-pad*2)/Math.max(.001,fit[2]-fit[0]),(size[1]-pad*2)/Math.max(.001,fit[3]-fit[1]));
    return {scale,x:(size[0]-(fit[2]-fit[0])*scale)/2-fit[0]*scale,y:(size[1]-(fit[3]-fit[1])*scale)/2-fit[1]*scale};
  },[size,fit]);
  const leaves=useMemo(()=>G.leaves(state,G.roots(state)),[state.nodes]),selected=state.selection.length===1?state.nodes[state.selection[0]]:null;
  const geometryVersion=useMemo(()=>JSON.stringify([Object.values(state.nodes).map(n=>[n.id,n.parent_id,n.matrix,n.asset_ref,n.paint_rank]),camera]),[state.nodes,camera]);
  const geometryRef=useRef(geometryVersion);geometryRef.current=geometryVersion;
  useEffect(()=>{hitIndex.invalidate();setHover(null);setTargetMenu(null);lastPick.current=null;},[geometryVersion,hitIndex,screen?.left,screen?.top,screen?.width,screen?.height]);
  const report=(e:unknown)=>{setError(e instanceof Error?e.message:String(e));};
  useEffect(()=>{const change=()=>setHasClipboard(Boolean(pageClipboard));clipboardChanges.addEventListener('change',change);return()=>clipboardChanges.removeEventListener('change',change);},[]);
  useEffect(()=>{if(!targetMenu)return;const close=(e:PointerEvent)=>{if(!(e.target as Element).closest('.pf-target-menu,.pf-selection-actions'))setTargetMenu(null);};
    menuElement.current?.querySelector<HTMLButtonElement>('button[aria-selected=true],button')?.focus({preventScroll:true});
    document.addEventListener('pointerdown',close,true);return()=>document.removeEventListener('pointerdown',close,true);
  },[targetMenu]);
  useLayoutEffect(()=>{
    // Keep editing controls in the host UI, outside the scaled artwork.
    const locate=()=>{
      const host=root.current?.closest('[data-paperfigure-player]')?.querySelector<HTMLElement>('[data-paperfigure-actions-host]');
      setActionsHost(host&&(!document.fullscreenElement||document.fullscreenElement.contains(host))?host:null);
    };
    locate();document.addEventListener('fullscreenchange',locate);
    return()=>document.removeEventListener('fullscreenchange',locate);
  },[]);
  const run=async(action:string,p:Record<string,unknown>={})=>{try{setError('');await store.command(action,p);setStatus('操作完成');}catch(e){report(e);}};
  const importScene=async(value:Scene,current:()=>boolean=()=>true)=>{
    if(!await store.importScene(value,current))return;
    setReady(false);setLoaded(false);readyNodes.current.clear();
    setEpoch(v=>v+1);setFit(sceneBounds(store.getSnapshot()));setLoaded(true);setError('');
    if(!Object.keys(value.nodes).length)setReady(true);
  };
  useEffect(()=>{
    const abort=new AbortController();let active=true;
    (async()=>{
      try{
        let value=initial;
        if(src){const r=await fetch(src,{signal:abort.signal});if(!r.ok)throw Error(`场景加载失败：HTTP ${r.status}`);value=await r.json();}
        if(!value)throw Error('需要 scene 或 src');
        if(active)await importScene(value,()=>active);
      }catch(e){if(active)report(e);}
    })();
    return ()=>{active=false;abort.abort();};
  },[src,initial,store]);
  useEffect(()=>store.subscribe(()=>callbacks.current.onChange?.(store.exportScene())),[store]);
  useEffect(()=>{
    if(!loaded)return;
    // Preserve original scene bounds/data. Readiness only tracks resource loading.
    if(leaves.every(n=>readyNodes.current.has(n.id+'@'+n.asset_ref))){setReady(true);setStatus(`${leaves.length} 个组件 · ${Object.values(state.nodes).filter(n=>n.kind==='group').length} 个组合`);if(notifiedEpoch.current!==epoch){notifiedEpoch.current=epoch;callbacks.current.onReady?.(store);}}else setReady(false);
  },[state,loaded,ready,epoch]);
  useEffect(()=>{
    const el=viewport.current!;
    const observe=new ResizeObserver(()=>setSize([el.clientWidth,el.clientHeight]));observe.observe(el);
    return ()=>observe.disconnect();
  },[]);
  useEffect(()=>{
    const el=viewport.current!;let raf:number|undefined;
    const measure=()=>{if(raf!==undefined)return;raf=requestAnimationFrame(()=>{raf=undefined;const r=el.getBoundingClientRect();
      const viewWidth=window.innerWidth,viewHeight=window.innerHeight;
      setScreen(old=>old&&old.left===r.left&&old.top===r.top&&old.width===r.width&&old.height===r.height&&old.viewWidth===viewWidth&&old.viewHeight===viewHeight?old:{left:r.left,top:r.top,width:r.width,height:r.height,viewWidth,viewHeight});});};
    const resize=new ResizeObserver(measure),mutation=new MutationObserver(measure);
    let ancestor:HTMLElement|null=el;for(let i=0;ancestor&&i<14;i++,ancestor=ancestor.parentElement){resize.observe(ancestor);mutation.observe(ancestor,{attributes:true,attributeFilter:['style','class']});}
    window.addEventListener('resize',measure);window.addEventListener('scroll',measure,true);measure();
    return()=>{resize.disconnect();mutation.disconnect();window.removeEventListener('resize',measure);window.removeEventListener('scroll',measure,true);if(raf!==undefined)cancelAnimationFrame(raf);if(hoverFrame.current!==null)cancelAnimationFrame(hoverFrame.current);};
  },[]);
  const componentReady=useCallback((id:string)=>{readyNodes.current.add(id);hitIndex.invalidate();const current=store.getSnapshot();if(G.leaves(current,G.roots(current)).every(n=>readyNodes.current.has(n.id+'@'+n.asset_ref))){setReady(true);setStatus(`${Object.values(current.nodes).filter(n=>n.kind==='component').length} 个组件已加载`);}},[store,hitIndex]);
  const artwork=useMemo(()=>loaded?leaves.map(n=><SVGComponent key={`${epoch}:${n.id}:${n.asset_ref}`} node={n} scene={state} onLoad={componentReady} onError={setError}/>):null,[loaded,leaves,state.nodes,state.assets,epoch,componentReady]);
  useEffect(()=>{
    if(!loaded||!editable)return;
    const connection=connectAgent(store,{document:src?new URL(src,location.href).href:location.href,title,
      fit:()=>setFit(sceneBounds(store.getSnapshot())),management:setManagement,onError:report,
      whenRendered:()=>new Promise<void>((resolve,reject)=>{
        const start=performance.now();const check=()=>{
          if(!root.current){reject(Error('页面已关闭'));return;}
          const hosts=[...root.current.querySelectorAll<HTMLElement>('.pf-native-component')];
          if(hosts.length===G.leaves(store.getSnapshot(),G.roots(store.getSnapshot())).length&&hosts.every(el=>el.dataset.resourceReady==='true')){resolve();return;}
          if(performance.now()-start>12000){reject(Error('操作已应用，但资源渲染未就绪，请检查当前场景'));return;}requestAnimationFrame(check);
        };requestAnimationFrame(check);
      })});
    agent.current=connection;root.current!.dataset.agentSession=connection.instance;
    return ()=>{connection.dispose();agent.current=null;};
  },[loaded,editable,src,title,store]);
  function point(e:{clientX:number;clientY:number}) {
    const el=viewport.current!,r=el.getBoundingClientRect();
    return [((e.clientX-r.left)*el.clientWidth/r.width-camera.x)/camera.scale,((e.clientY-r.top)*el.clientHeight/r.height-camera.y)/camera.scale];
  }
  function hitsAt(p:Point){const start=performance.now(),hits=hitIndex.find(viewport.current!,store.getSnapshot(),geometryRef.current,p);
    pickCost.current={ms:performance.now()-start,cached:hitIndex.cacheHit};return hits;}
  function measured(start:number,mode:string,query=pickCost.current){
    const serial=++timingSerial.current,data={serial,mode,selected_ids:store.getSnapshot().selection.slice(),query_ms:query.ms,cached:query.cached,commit_ms:performance.now()-start};
    if(root.current)root.current.dataset.pfTiming=JSON.stringify(data);
    requestAnimationFrame(()=>requestAnimationFrame(()=>{if(root.current&&serial===timingSerial.current)root.current.dataset.pfTiming=JSON.stringify({...data,next_frame_ms:performance.now()-start});}));
  }
  function hoverMove(e:ReactPointerEvent<HTMLDivElement>){
    if(!editable||e.buttons)return;hoverPoint.current={x:e.clientX,y:e.clientY,alt:e.altKey};
    if(hoverFrame.current!==null)return;
    hoverFrame.current=requestAnimationFrame(()=>{hoverFrame.current=null;const p=hoverPoint.current;if(!p)return;
      const hits=hitsAt(p),target=directTarget(store.getSnapshot(),hits,p.alt?null:undefined);
      setHover(old=>target?old&&old.target.id===target.id&&old.count===hits.length&&Math.hypot(old.point.x-p.x,old.point.y-p.y)<2?old:{target,point:p,count:hits.length}:null);
    });
  }
  function clearHover(){hoverPoint.current=null;if(hoverFrame.current!==null){cancelAnimationFrame(hoverFrame.current);hoverFrame.current=null;}setHover(null);}
  useEffect(()=>{const p=hoverPoint.current;if(!p)return;const hits=hitsAt(p),target=directTarget(store.getSnapshot(),hits,p.alt?null:undefined);
    setHover(target?{target,point:p,count:hits.length}:null);
  },[state.editing_root]);
  async function selectTarget(target:PickTarget|null,hits:Hit[],p:Point,mode:string,toggle=false,start=performance.now(),cost=pickCost.current){
    lastPick.current={point:p,hits,geometry:geometryRef.current};
    const s=store.getSnapshot(),key=target?.id||null;
    const ids=key?toggle?(s.selection.includes(key)?s.selection.filter(id=>id!==key):[...s.selection,key]):[key]:[];
    store.setInteraction({selected_ids:ids,leaf_id:target?.leaf_id||null,element_id:target?.hit.element_id||null,
      screen_point:[p.x,p.y],tolerance_css_px:PICK_RADIUS,mode,
      candidates:hits.slice(0,40).map(hit=>({id:hit.id,distance_css_px:Number(hit.distance.toFixed(3)),reason:hit.reason}))});
    await store.select(ids,key?s.nodes[key].parent_id:undefined);agent.current?.focus();measured(start,mode,cost);
  }
  function showTargets(p:Point,hits?:Hit[]){
    const start=performance.now(),reused=Boolean(hits);hits ||= hitsAt(p);if(!hits.length)return false;
    lastPick.current={point:p,hits,geometry:geometryRef.current};
    viewport.current?.focus({preventScroll:true});
    setTargetMenu({point:p,hits,targets:overlapTargets(store.getSnapshot(),hits)});measured(start,'menu-open',reused?{ms:0,cached:true}:pickCost.current);return true;
  }
  function contextMenu(e:React.MouseEvent<HTMLDivElement>){
    if(!editable||e.shiftKey)return;const p={x:e.clientX,y:e.clientY};
    if(secondaryHandled.current){
      secondaryHandled.current=false;e.preventDefault();e.stopPropagation();return;
    }
    if(showTargets(p)){e.preventDefault();e.stopPropagation();}
  }
  function doubleClick(e:React.MouseEvent<HTMLDivElement>){
    if(!editable)return;e.stopPropagation();const p={x:e.clientX,y:e.clientY},hits=hitsAt(p);
    selectionTask.current=selectionTask.current.catch(()=>undefined).then(async()=>{
      const s=store.getSnapshot(),chosen=s.selection.length===1?s.nodes[s.selection[0]]:null;
      const group=chosen?.kind==='group'?chosen.id:chosen?.parent_id;if(!group)return;
      await store.command('enter_group',{id:group});setTargetMenu(null);
      const target=normalTarget(store.getSnapshot(),hits,group);hoverPoint.current={...p,alt:false};
      setHover(target?{target,point:p,count:hits.length}:null);await selectTarget(target,hits,p,'drill');
    });void selectionTask.current.catch(report);
  }
  function pointer(e:ReactPointerEvent<HTMLDivElement>) {
    if(!editing)return;
    if(e.button===2&&!e.shiftKey){const p={x:e.clientX,y:e.clientY};if(showTargets(p)){
      secondaryHandled.current=true;e.preventDefault();e.stopPropagation();}return;}
    if(e.button!==0)return;secondaryHandled.current=false;e.stopPropagation();e.preventDefault();setNotice('');setTargetMenu(null);
    const started=performance.now();
    const el=viewport.current!;el.focus({preventScroll:true});if(management)el.setPointerCapture(e.pointerId);
    const p={x:e.clientX,y:e.clientY},hits=hitsAt(p);
    const cost={...pickCost.current},target=directTarget(store.getSnapshot(),hits,e.altKey?null:undefined);
    hoverPoint.current={...p,alt:e.altKey};setHover(target?{target,point:p,count:hits.length}:null);
    const host=target?viewport.current!.querySelector<HTMLElement>(`[data-node-id="${target.leaf_id}"]`):null;
    const start=point(e),s=store.getSnapshot();let previous=start,ids:string[]=[],cancelled=false;
    const setup=selectionTask.current.catch(()=>undefined).then(()=>selectTarget(target,hits,p,e.altKey?'alt':'click',e.shiftKey||e.ctrlKey||e.metaKey,started,cost)).then(()=>{ids=store.getSnapshot().selection.slice();});selectionTask.current=setup;
    if(!management){void setup.catch(report);return;}
    const move=(ev:PointerEvent)=>{const next=point(ev),dx=next[0]-previous[0],dy=next[1]-previous[1];previous=next;
      void setup.then(()=>{if(!cancelled&&ids.length)return store.command('selection_transform',{ids,translate:[dx,dy]});}).catch(report);};
    const end=()=>{el.removeEventListener('pointermove',updateRubber);el.removeEventListener('pointerup',end);el.removeEventListener('pointercancel',cancel);
      if(!cancelled&&!host&&Math.hypot(previous[0]-start[0],previous[1]-start[1])>2){
        const region=[Math.min(start[0],previous[0]),Math.min(start[1],previous[1]),Math.max(start[0],previous[0]),Math.max(start[1],previous[1])];
        void setup.then(()=>{const current=store.getSnapshot(),chosen=G.children(current,current.editing_root).filter(n=>{const b=G.bounds(current,[n.id]);return b&&b[0]>=region[0]&&b[1]>=region[1]&&b[2]<=region[2]&&b[3]<=region[3];}).map(n=>n.id);
          return store.command('select',{ids:[...new Set([...(e.shiftKey||e.ctrlKey||e.metaKey?s.selection:[]),...chosen])]});}).catch(report);
      }
      setRubber(null);
    };
    const cancel=()=>{cancelled=true;end();};
    const updateRubber=(ev:PointerEvent)=>{move(ev);if(!host){const next=point(ev);setRubber([Math.min(start[0],next[0]),Math.min(start[1],next[1]),Math.max(start[0],next[0]),Math.max(start[1],next[1])]);}};
    el.addEventListener('pointermove',updateRubber);el.addEventListener('pointerup',end,{once:true});el.addEventListener('pointercancel',cancel,{once:true});
    void setup.catch(report);
  }
  const copy=async()=>{try{
    const value=store.selectedPayload();rememberClipboard(value);setError('');setNotice('已复制到页面，可粘贴副本');viewport.current?.focus({preventScroll:true});
    try{await C.copy(value);setNotice('已复制，可粘贴副本');}catch{setNotice('已复制到页面，可点击粘贴');}
    viewport.current?.focus({preventScroll:true});agent.current?.focus();
  }catch(e){report(e);}};
  const pasteValue=async(value:ComponentPayload)=>{
    setError('');await store.add(value);setFit(sceneBounds(store.getSnapshot()));setNotice('已粘贴副本 · Ctrl+Z 撤销');
    viewport.current?.focus({preventScroll:true});agent.current?.focus();
  };
  const paste=async()=>{let timer:ReturnType<typeof setTimeout>|undefined;try{
    if(pageClipboard){await pasteValue(pageClipboard);return;}
    setNotice('正在读取剪贴板…');
    const text=await Promise.race([navigator.clipboard.readText(),new Promise<string>((_,reject)=>{timer=setTimeout(()=>reject(Error('浏览器未完成剪贴板读取；请点击画布后按 Ctrl+V，或导入 JSON')),5000);})]);
    await pasteValue(C.decode(text));
  }catch(e){report(e);}finally{if(timer)clearTimeout(timer);}};
  const selectNode=async(n:FigureNode)=>{
    await store.select([n.id],n.parent_id);
  };
  const save=async()=>{try{
    const stored=localStorage.getItem('paperfigure.group-catalogue.v1');
    if(stored)await store.command('catalogue_import',{catalogue:JSON.parse(stored)});
    await store.command('group_save',{id:selected?.id,name:name||undefined});
    const catalogue=store.exportScene().catalogue;localStorage.setItem('paperfigure.group-catalogue.v1',JSON.stringify(catalogue));setStatus('已保存为组合素材，可导出 JSON');
  }catch(e){report(e);}};
  const importFile=async(f:File)=>{try{
    const value=JSON.parse(await f.text());
    if(value.protocol==='paperfigure-scene-v1')await importScene(value);
    else if(value.protocol==='paperfigure-group-v1')await store.command('catalogue_import',{catalogue:value});
    else throw Error('不是支持的场景或组合素材 JSON');
  }catch(e){report(e);}};
  function tree(parent:string|null,depth=0):React.ReactNode {return G.children(state,parent).map(n=><div key={n.id}>
    <button className={state.selection.includes(n.id)?'is-selected':''} style={{paddingLeft:10+depth*12}} onClick={()=>void selectNode(n).catch(report)}>{n.kind==='group'?'▸ ':''}{n.name}</button>{tree(n.id,depth+1)}</div>);}
  const selection=G.bounds(state,state.selection);
  const canChoose=lastPick.current&&lastPick.current.geometry===geometryVersion&&overlapTargets(state,lastPick.current.hits).length>1;
  const visible=screen?{left:Math.max(0,-screen.left),top:Math.max(0,-screen.top),right:Math.min(screen.width,screen.viewWidth-screen.left),bottom:Math.min(screen.height,screen.viewHeight-screen.top)}:null;
  const menuTop=targetMenu&&screen&&visible?Math.max(visible.top+4,Math.min(visible.bottom-300,targetMenu.point.y-screen.top+12)):0;
  const overlayBox=(id:string,padding:number)=>{
    const b=state.nodes[id]&&G.bounds(state,[id]);if(!b||!screen||!viewport.current)return null;
    const sx=screen.width/viewport.current.clientWidth,sy=screen.height/viewport.current.clientHeight;
    const x=(camera.x+b[0]*camera.scale)*sx,y=(camera.y+b[1]*camera.scale)*sy,w=(b[2]-b[0])*camera.scale*sx,h=(b[3]-b[1])*camera.scale*sy;
    return {left:x-padding-Math.max(0,6-w)/2,top:y-padding-Math.max(0,6-h)/2,width:Math.max(6,w)+padding*2,height:Math.max(6,h)+padding*2};
  };
  const selectionActions=editing&&(state.selection.length>0||state.editing_root||hasClipboard)&&<div className="pf-selection-actions" role="toolbar" aria-label="组件选择操作" onKeyDown={e=>{e.stopPropagation();const ctrl=e.ctrlKey||e.metaKey;
        if(ctrl&&e.key.toLowerCase()==='c'){e.preventDefault();void copy();}
        else if(ctrl&&e.key.toLowerCase()==='v'){e.preventDefault();void paste();}
        else if(ctrl&&e.key.toLowerCase()==='z'){e.preventDefault();void(e.shiftKey?store.redo():store.undo());}}}>
        <span className="pf-selected-name" title={selected?.name}>{state.selection.length?`已选：${selected?.name||`${state.selection.length} 个组件`}`:'未选择组件'}</span>
        {Boolean(canChoose)&&<button onClick={()=>{const pick=lastPick.current;if(pick)showTargets(pick.point,pick.hits);}} title="直接点选此处的重叠组件或组合">选择其他</button>}
        <button onClick={()=>void copy()} disabled={state.selection.length!==1}>复制</button>
        <button onClick={()=>void paste()} title="粘贴最近在页面复制的组件；也可在画布按 Ctrl+V">粘贴</button>
        {state.editing_root&&<button onClick={()=>{setTargetMenu(null);void run('exit_group');viewport.current?.focus({preventScroll:true});}} aria-label="返回上一级组合">↰</button>}
        {state.selection.length>0&&<button onClick={()=>{void run('select',{ids:[]});viewport.current?.focus({preventScroll:true});}} aria-label="取消选择">×</button>}
        {notice&&<span className="pf-action-status" role="status">{notice}</span>}
      </div>;
  return <section ref={root} className="pf-native" aria-label={title} data-ready={ready&&!error?'true':'false'} data-selected-ids={JSON.stringify(state.selection)} data-hovered-id={hover?.target.id||''} data-editing-root={state.editing_root||''}>
    {management&&<div className="pf-native-top">
      <button onClick={()=>setManagement(false)}>关闭管理面板</button>
      <button onClick={()=>setFit(sceneBounds(state))}>适合画布</button>
      {editing&&<><button onClick={()=>void store.undo()}>撤销</button><button onClick={()=>void store.redo()}>重做</button>
        <button onClick={()=>downloadJSON('paperfigure-scene.json',store.exportScene())}>保存场景</button>
        <button onClick={()=>file.current?.click()}>导入 JSON</button></>}
      <span role="status">{error||(!ready?status:editing?status:'')}</span>
    </div>}
    {(!ready||error)&&<span className="pf-native-notice" role="status">{error||status}</span>}
    <input ref={file} type="file" accept="application/json" hidden onChange={e=>{const f=e.target.files?.[0];if(f)void importFile(f);e.target.value='';}}/>
    <div className="pf-native-body">
      <div ref={viewport} className="pf-native-viewport" tabIndex={editing?0:-1} onPointerDown={pointer} onPointerMove={hoverMove} onPointerLeave={clearHover} onContextMenu={contextMenu} onDoubleClick={doubleClick}
        onKeyDown={e=>{if(!editing)return;secondaryHandled.current=false;e.stopPropagation();const ctrl=e.ctrlKey||e.metaKey;
          if(ctrl&&e.key.toLowerCase()==='c'){try{rememberClipboard(store.selectedPayload());setNotice('已复制到页面，可粘贴副本');}catch(err){report(err);}}
          else if(ctrl&&e.key.toLowerCase()==='a'){e.preventDefault();void run('select',{ids:G.children(state,state.editing_root).map(n=>n.id)});}
          else if(ctrl&&e.key.toLowerCase()==='g'){e.preventDefault();void run(e.shiftKey?'ungroup':'group',e.shiftKey?{id:selected?.id}:{name:name||'新组合'});}
          else if(ctrl&&e.key.toLowerCase()==='z'){e.preventDefault();void(e.shiftKey?store.redo():store.undo());}
          else if(['Delete','Backspace'].includes(e.key)){e.preventDefault();void run('delete',{ids:state.selection});}
          else if(e.key==='Escape'){e.preventDefault();if(targetMenu)setTargetMenu(null);else void run(state.editing_root?'exit_group':'select',state.editing_root?{}:{ids:[]});}}}
        onCopy={e=>{if(editing)try{const value=store.selectedPayload();C.writeEvent(e.nativeEvent,value);rememberClipboard(value);setNotice('已复制，可粘贴副本');e.stopPropagation();}catch(err){e.preventDefault();report(err);}}}
        onPaste={e=>{if(editing){e.preventDefault();e.stopPropagation();try{void pasteValue(C.readEvent(e.nativeEvent)).catch(report);}catch(err){report(err);}}}}>
        <div className="pf-native-plane" style={{transform:`translate(${camera.x}px,${camera.y}px) scale(${camera.scale})`}}>
          {artwork}
          {editing&&rubber&&<div className="pf-native-rubber" style={{left:rubber[0],top:rubber[1],width:rubber[2]-rubber[0],height:rubber[3]-rubber[1],borderWidth:1/camera.scale}}/>}
        </div>
      </div>
      {management&&<aside className="pf-native-editor">
        <div className="pf-native-actions"><button onClick={()=>void run('select',{ids:G.children(state,state.editing_root).map(n=>n.id)})}>全选</button><button onClick={()=>void run('select',{ids:[]})}>取消选择</button>
          <button onClick={()=>void run('group',{name:name||'新组合'})}>组合</button><button onClick={()=>void run('ungroup',{id:selected?.id})}>取消组合</button>
          <button onClick={()=>void run('enter_group',{id:selected?.id})}>进入组合</button><button onClick={()=>void run('exit_group')}>退出组合</button>
          <button onClick={()=>void copy()}>复制选中</button><button onClick={()=>void paste()}>粘贴</button><button onClick={()=>void run('delete',{ids:state.selection})}>删除</button></div>
        <label>组件/组合名称<input value={name} onChange={e=>setName(e.target.value)} placeholder={selected?.name||'名称'}/></label>
        <div className="pf-native-actions"><button onClick={()=>void run('node_update',{id:selected?.id,name})}>重命名</button>
          <button onClick={()=>void run('selection_transform',{scale:1.1})}>放大 10%</button><button onClick={()=>void run('selection_transform',{scale:1/1.1})}>缩小 10%</button>
          <button onClick={()=>void run('group_reset',{id:selected?.id})}>恢复原始布局</button><button onClick={()=>void save()}>保存组合素材</button>
          <button onClick={()=>downloadJSON('paperfigure-group-catalogue.json',state.catalogue)}>导出素材库</button>
          <button onClick={()=>{try{const value=JSON.parse(localStorage.getItem('paperfigure.group-catalogue.v1')||'null');if(!value)throw Error('尚无已保存素材');void run('catalogue_import',{catalogue:value});}catch(e){report(e);}}}>载入本地素材库</button></div>
        <p>Shift/Ctrl 多选 · 拖动移动 · Alt 点击子组件 · 双击进入组合</p>
        <p>当前范围：{state.nodes[state.editing_root||'']?.name||'画布'} · 已选 {state.selection.length} 项</p>
        <div className="pf-native-tree">{tree(null)}</div>
        {Object.values(state.catalogue.definitions).map(d=><button key={d.definition_id} onClick={()=>void run('group_load',{definition:d}).then(()=>setFit(sceneBounds(store.getSnapshot())))}>复用：{d.name}</button>)}
      </aside>}
    </div>
    {selectionActions&&(actionsHost?createPortal(selectionActions,actionsHost):<div className="pf-native-actions-dock">{selectionActions}</div>)}
    {editing&&screen&&createPortal(<div className="pf-pick-layer" style={{left:screen.left,top:screen.top,width:screen.width,height:screen.height}}>
      {state.selection.map(id=>{const box=overlayBox(id,2);return box&&<div key={id} className="pf-pick-selected" data-selected-node-id={id} style={box}/>;})}
      {hover&&!state.selection.includes(hover.target.id)&&overlayBox(hover.target.id,3)&&<div className="pf-pick-hover" data-hover-node-id={hover.target.id} style={overlayBox(hover.target.id,3)!}/>}
      {!targetMenu&&hover&&visible&&state.nodes[hover.target.id]&&<div className="pf-pick-tooltip" role="tooltip" style={{left:Math.max(visible.left+4,Math.min(visible.right-280,hover.point.x-screen.left+12)),top:Math.max(visible.top+4,Math.min(visible.bottom-42,hover.point.y-screen.top+16))}}>{state.nodes[hover.target.id].name}{hover.count>1&&<small> · 重叠对象，可点“选择其他”</small>}</div>}
      {targetMenu&&visible&&<div ref={menuElement} className="pf-target-menu" role="listbox" aria-label="此处的组件" style={{left:Math.max(visible.left+4,Math.min(visible.right-280,targetMenu.point.x-screen.left+10)),top:menuTop,maxHeight:Math.max(60,visible.bottom-menuTop-8)}} onKeyDown={e=>{
        e.stopPropagation();if(e.key==='Escape'){setTargetMenu(null);viewport.current?.focus({preventScroll:true});}
        else if(['ArrowDown','ArrowUp','Home','End'].includes(e.key)){e.preventDefault();const buttons=[...e.currentTarget.querySelectorAll<HTMLButtonElement>('button')],at=buttons.indexOf(document.activeElement as HTMLButtonElement);
          buttons[e.key==='Home'?0:e.key==='End'?buttons.length-1:(at+(e.key==='ArrowUp'?-1:1)+buttons.length)%buttons.length]?.focus({preventScroll:true});}}}>
        <div>选择此处对象 <small>{targetMenu.targets.length} 项</small></div>
        {targetMenu.targets.map(target=><button key={target.id} role="option" aria-selected={state.selection.includes(target.id)} onPointerEnter={()=>setHover({target,point:targetMenu.point,count:targetMenu.hits.length})} onFocus={()=>setHover({target,point:targetMenu.point,count:targetMenu.hits.length})} onClick={()=>{
          const start=performance.now(),menu=targetMenu;setTargetMenu(null);viewport.current?.focus({preventScroll:true});
          selectionTask.current=selectionTask.current.catch(()=>undefined).then(()=>selectTarget(target,menu.hits,menu.point,'direct-menu',false,start,{ms:0,cached:true}));void selectionTask.current.catch(report);
        }}><span>{state.nodes[target.id].name}</span><small>{state.nodes[target.id].kind==='group'?'组合':'组件'}{state.nodes[target.id].parent_id?` · ${state.nodes[state.nodes[target.id].parent_id!].name}`:''}</small></button>)}
      </div>}

    </div>,document.body)}
  </section>;
}
