import {useEffect,useRef,useState} from 'react';
import {PptPlayer} from '../src';
import {LocalPreviewContext} from '../src/LocalPreviewContext';
import {LiveNotes} from './LiveNotes';
import {Feedback} from './Feedback';
import {PublishButton} from './PublishButton';
import {useLivePreview} from './LiveControls';
import {LocalCoursePreview} from '../platform/compiler/frame.mjs';
import './compiled-preview.css';

type Course={kind?:string;id:string;title:string;entry?:string;ppt?:{entry?:string};pages:{id:string;title?:string;snippet?:unknown}[]};
export function CompiledCoursePreview({course:initial,origin}:{course:Course;origin:string}){
 const [course,setCourse]=useState(initial);
 const params=new URLSearchParams(location.search),mode=initial.kind==='live'?'live':params.get('view')||params.get('mode')||(course.ppt?.entry?'ppt':'guide');
 const [page,setPage]=useState(params.get('page')||course.pages[0]?.id||'');
 const [build,setBuild]=useState<any>(),[error,setError]=useState(''),[status,setStatus]=useState('正在加载内容…'),[ready,setReady]=useState(false);
 const frame=useRef<HTMLIFrameElement>(null),worker=useRef<Worker|null>(null);
 // Resolve the shell from the snapshot before mounting any presentation chrome.
 const [isLive,setIsLive]=useState<boolean>();
 const live=useLivePreview(frame,mode==='live'?build?.files:undefined,course.id);
 const activePage=useRef(page),started=useRef(false),pendingPage=useRef<string|null>(null);
 useEffect(()=>{
  const controller=new AbortController();let disposed=false,revision='',sourceHash='',request=0,timer:ReturnType<typeof setTimeout>|undefined,currentFiles:Record<string,Uint8Array>={};
  const get=async(url:string)=>{const r=await fetch(url,{signal:controller.signal});if(!r.ok)throw Error('加载失败：'+url);return r;};
  async function start(){
   const profile=await (await get('/local-compiler/profile.json')).json();
   const [runtime,bridge,tailwind,capture]=await Promise.all([profile.runtimeURL,profile.bridge,profile.tailwindURL,'/shell/feedback.js'].map(async url=>(await get(url)).text()));
   if(disposed)return;
   const w=worker.current=new Worker(mode==='live'?'/compiler/live-worker.js':'/compiler/worker.js');
   w.onmessage=event=>{if(disposed||event.data.id!==String(request))return;const result=event.data;if(result.error){setError(result.error.map((e:any)=>[e.file,e.line,e.text].filter(Boolean).join(':')).join('\n'));setStatus('编译失败');return;}setBuild({...result,initialPage:activePage.current,files:currentFiles,runtime,bridge:(mode==='live'?'':bridge)+'\n;'+capture,tailwind,sourceRevision:sourceHash});setStatus('正在验证页面运行…');};
   w.onerror=()=>{if(!disposed){setError('内容加载失败，请检查预览环境。');setReady(false);}};
   const compile=async()=>{const snapshot=await (await get('/__creator/snapshot?course='+encodeURIComponent(course.id))).json();revision=snapshot.revision;sourceHash=snapshot.sourceHash;currentFiles=Object.fromEntries(Object.entries(snapshot.files).map(([path,value])=>[path,Uint8Array.from(atob(value as string),c=>c.charCodeAt(0))]));
    const livePath=course.id+'/live.json',outlinePath=course.id+'/outlines.json';
    const liveManifest=Object.hasOwn(currentFiles,livePath);
    setIsLive(liveManifest);
    const outline=liveManifest
      ? {...initial,...JSON.parse(new TextDecoder().decode(currentFiles[livePath])),pages:initial.pages}
      : JSON.parse(new TextDecoder().decode(currentFiles[outlinePath]));
    if(!liveManifest){
    outline.style_id='76018445-20ab-4dd9-9543-385d177eb159';
    currentFiles[outlinePath]=new TextEncoder().encode(JSON.stringify(outline));
    }
    if(disposed)return;
    setCourse(outline);
    if(!outline.pages.some((p:{id:string})=>p.id===activePage.current))updatePage(outline.pages[0]?.id||'');
    started.current=false;pendingPage.current=null;setBuild(undefined);setError('');setReady(false);setStatus('正在准备内容…');
    w.postMessage({id:String(++request),workspace:{revision:request,files:currentFiles,snapshot:{course_uuid:course.id,work_uuid:course.id}},profile,mode});};
   await compile();
   const poll=async()=>{try{const next=await (await get('/__creator/revision?course='+encodeURIComponent(course.id))).json();if(next.revision!==revision)await compile();}catch(e){if(!disposed)setError(String(e));}finally{if(!disposed)timer=setTimeout(poll,1000);}};
   timer=setTimeout(poll,1000);
  }
  void start().catch(e=>{if(!disposed)setError(String(e));});
  return()=>{disposed=true;controller.abort();if(timer)clearTimeout(timer);worker.current?.terminate();worker.current=null;};
 },[course.id,mode]);
 function updatePage(id:string){
  activePage.current=id;setPage(id);
  const url=new URL(location.href);url.searchParams.set('page',id);history.replaceState(null,'',url);
 }
 function navigate(id:string){
  frame.current?.contentWindow?.postMessage({channel:'shuku-player-v1',action:'navigate',page:id},'*');
 }
 function select(id:string){
  if(id===activePage.current||!course.pages.some(p=>p.id===id))return;
  updatePage(id);
  if(mode==='ppt'){
   pendingPage.current=id;
   if(started.current)navigate(id);
   else if(error)return;
  }
  setReady(false);setError('');setStatus('正在验证页面运行…');
 }
 function onFrameState(value:string,report?:unknown){
  if(value==='error'){
   const failure=report as {kind?:string;page?:string;message?:string}|undefined;
   if(mode==='ppt'&&failure?.kind==='render-error'&&failure.page){
    // A mounted error boundary can navigate even if no slide was ready yet.
    const first=!started.current;started.current=true;
    if(failure.page!==activePage.current){
     if(first&&pendingPage.current)navigate(pendingPage.current);
     return;
    }
    pendingPage.current=null;
   }
   setReady(false);setError(previous=>failure?.message||previous||'内容运行失败，请查看浏览器控制台。');
   return;
  }
  if(mode!=='ppt'){setReady(true);return;}
  const renderedPage=(report as {page?:string}|undefined)?.page;
  if(!renderedPage)return;
  const first=!started.current;started.current=true;
  if(renderedPage!==activePage.current){
   if(first&&pendingPage.current)navigate(pendingPage.current);
   return;
  }
  pendingPage.current=null;
  setReady(true);
 }
 useEffect(()=>{const receive=(event:MessageEvent)=>{if(event.source!==frame.current?.contentWindow)return;const message=event.data;if(message?.channel==='shuku-runtime-diagnostic-v1'&&message.kind==='render-error'&&mode!=='ppt'){setError(message.message||'内容运行失败');setReady(false);}else if(message?.channel==='shuku-player-v1'){if(message.action==='ready'&&mode==='ppt'&&!started.current){
    // Navigation is available even when the initial scene never becomes ready.
    started.current=true;
    if(pendingPage.current)navigate(pendingPage.current);
   }else if(message.action==='navigate')select(message.page||message.id);else if(message.action==='next'){const i=course.pages.findIndex(p=>p.id===page);if(course.pages[i+1])select(course.pages[i+1].id);}}};window.addEventListener('message',receive);return()=>window.removeEventListener('message',receive);},[course,page]);
 useEffect(()=>{if(!build||ready||error)return;const timer=setTimeout(()=>{setError('页面未能完成启动。请检查脚本和资源，不将静态截图作为交互预览通过。');},20000);return()=>clearTimeout(timer);},[build,page,ready,error]);
 const tab=useRef(crypto.randomUUID());
 useEffect(()=>{
  const query=new URLSearchParams({tab:tab.current,course:course.id,page,state:error?'error':ready?'ready':'loading'});
  const beat=()=>{void fetch('/__creator/view?'+query,{method:'POST',headers:{'x-creator-ui':'1'}}).catch(()=>{});};
  beat();const timer=setInterval(beat,8000);
  return ()=>clearInterval(timer);
 },[course.id,page,ready,error]);
 const current=course.pages.find(p=>p.id===page);
 const surface=<div className="compiled-course-surface" data-ready={ready}>{build&&<LocalCoursePreview ref={frame} build={build} page={mode==='ppt'?build.initialPage:page} persistentPlayback={mode==='ppt'} nonce={String(build.revision)} onState={onFrameState}/>}{(!ready||error)&&<div className="compiled-course-status" role={error?'alert':'status'}><strong>{error?'内容无法正常运行':status}</strong>{error&&<><pre>{error}</pre></>}</div>}</div>;
 const publish=ready&&!error?<PublishButton course={course.id} origin={origin}/>:<span role="status">{error?'运行检查未通过':'正在验证内容'}</span>;
 if(mode==='guide')return <main className="compiled-guide"><header><a href="/">返回工程列表</a>{publish}</header>{surface}</main>;
 if(isLive===undefined)return <main className="compiled-course-status" role={error?'alert':'status'}>{error||status}</main>;
 if(isLive)return <LiveWorkspace title={course.title} surface={surface} subtitle={live.subtitle}
  actions={<><LiveNotes course={course.id} page={page} frame={frame} live={live} revision={ready&&!error?build?.sourceRevision:undefined}/>{publish}</>}
  controls={live.controls??<div role={live.error?'alert':'status'}>{live.error||'正在加载演播时间轴…'}</div>}/>;
 return <LocalPreviewContext.Provider value={{publish:<><Feedback key={page} course={course.id} page={page} frame={frame} revision={ready&&!error?build?.sourceRevision:undefined}/>{publish}</>}}><PptPlayer title={course.title} versionLabel="本地预览" pages={course.pages} activeId={page} notes={typeof current?.snippet==='string'?current.snippet:''} slide={surface} canEdit={false} onHome={()=>location.assign('/')} onEdit={()=>{}} onSelect={select}/></LocalPreviewContext.Provider>;
}



function LiveWorkspace({title,surface,actions,controls,subtitle}:{title:string;surface:React.ReactNode;actions:React.ReactNode;controls:React.ReactNode;subtitle?:string}){
 const viewport=useRef<HTMLDivElement>(null);
 const [scale,setScale]=useState(1);
 useEffect(()=>{
  const observer=new ResizeObserver(([{contentRect:r}])=>setScale(Math.min(r.width/1600,r.height/900)));
  observer.observe(viewport.current!);
  return()=>observer.disconnect();
 },[]);
 return <main className="creator-live cw-app cw-live-player">
  <header><a href="/">返回工程列表</a><strong>{title}</strong>{actions}</header>
  <div className="cw-viewport" ref={viewport}>
   <div className="cw-slide-wrap" style={{width:1600*scale,height:900*scale}}>
    <div style={{transformOrigin:'top left',transform:'scale('+scale+')'}}>{surface}</div>
    {subtitle&&<p className="live-subtitle">{subtitle}</p>}
   </div>
  </div>
  {controls}
 </main>;
}
