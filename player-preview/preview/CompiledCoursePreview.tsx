import {useEffect,useRef,useState} from 'react';
import {PptPlayer} from '../src';
import {LocalPreviewContext} from '../src/LocalPreviewContext';
import {PublishButton} from './PublishButton';
import {LocalCoursePreview} from '../platform/compiler/frame.mjs';
import './compiled-preview.css';

type Course={id:string;title:string;entry?:string;ppt?:{entry?:string};pages:{id:string;title?:string;snippet?:unknown}[]};
export function CompiledCoursePreview({course,origin}:{course:Course;origin:string}){
 const params=new URLSearchParams(location.search),mode=params.get('view')||params.get('mode')||(course.ppt?.entry?'ppt':'guide');
 const [page,setPage]=useState(params.get('page')||course.pages[0]?.id||'');
 const [build,setBuild]=useState<any>(),[error,setError]=useState(''),[status,setStatus]=useState('正在加载课件…'),[ready,setReady]=useState(false);
 const frame=useRef<HTMLIFrameElement>(null),worker=useRef<Worker|null>(null);
 const activePage=useRef(page),started=useRef(false),pendingPage=useRef<string|null>(null);
 useEffect(()=>{
  const controller=new AbortController();let disposed=false,revision='',request=0,timer:ReturnType<typeof setTimeout>|undefined,currentFiles:Record<string,Uint8Array>={};
  const get=async(url:string)=>{const r=await fetch(url,{signal:controller.signal});if(!r.ok)throw Error('加载失败：'+url);return r;};
  async function start(){
   const profile=await (await get('/local-compiler/profile.json')).json();
   const [runtime,bridge,tailwind]=await Promise.all([profile.runtimeURL,profile.bridge,profile.tailwindURL].map(async url=>(await get(url)).text()));
   if(disposed)return;
   const w=worker.current=new Worker('/compiler/worker.js');
   w.onmessage=event=>{if(disposed||event.data.id!==String(request))return;const result=event.data;if(result.error){setError(result.error.map((e:any)=>[e.file,e.line,e.text].filter(Boolean).join(':')).join('\n'));setStatus('编译失败');return;}setBuild({...result,initialPage:activePage.current,files:currentFiles,runtime,bridge,tailwind});setStatus('正在验证页面运行…');};
   w.onerror=()=>{if(!disposed){setError('课件加载失败，请检查预览环境。');setReady(false);}};
   const compile=async()=>{const snapshot=await (await get('/__creator/snapshot?course='+encodeURIComponent(course.id))).json();revision=snapshot.revision;currentFiles=Object.fromEntries(Object.entries(snapshot.files).map(([path,value])=>[path,Uint8Array.from(atob(value as string),c=>c.charCodeAt(0))]));
    const outlinePath=course.id+'/outlines.json',outline=JSON.parse(new TextDecoder().decode(currentFiles[outlinePath]));outline.style_id='76018445-20ab-4dd9-9543-385d177eb159';currentFiles[outlinePath]=new TextEncoder().encode(JSON.stringify(outline));
    if(disposed)return;started.current=false;pendingPage.current=null;setBuild(undefined);setError('');setReady(false);setStatus('正在准备课件…');
    w.postMessage({id:String(++request),workspace:{revision:request,files:currentFiles,snapshot:{course_uuid:course.id}},profile,mode});};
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
   setReady(false);setError(previous=>previous||'课件运行失败，请查看浏览器控制台。');
   return;
  }
  if(mode!=='ppt'){setReady(true);return;}
  const renderedPage=(report as {page?:string}|undefined)?.page;
  if(!renderedPage)return;
  const first=!started.current;started.current=true;
  if(pendingPage.current&&pendingPage.current!==renderedPage){
   if(first)navigate(pendingPage.current);
   return;
  }
  pendingPage.current=null;
  if(renderedPage!==activePage.current)updatePage(renderedPage);
  setReady(true);
 }
 useEffect(()=>{const receive=(event:MessageEvent)=>{if(event.source!==frame.current?.contentWindow)return;const message=event.data;if(message?.channel==='shuku-runtime-diagnostic-v1'&&message.kind==='render-error'){setError(message.message||'课件运行失败');setReady(false);}else if(message?.channel==='shuku-player-v1'){if(message.action==='navigate')select(message.page||message.id);else if(message.action==='next'){const i=course.pages.findIndex(p=>p.id===page);if(course.pages[i+1])select(course.pages[i+1].id);}}};window.addEventListener('message',receive);return()=>window.removeEventListener('message',receive);},[course,page]);
 useEffect(()=>{if(!build||ready||error)return;const timer=setTimeout(()=>{setError('页面未能完成启动。请检查脚本和资源，不将静态截图作为交互预览通过。');},20000);return()=>clearTimeout(timer);},[build,page,ready,error]);
 const current=course.pages.find(p=>p.id===page);
 const surface=<div className="compiled-course-surface" data-ready={ready}>{build&&<LocalCoursePreview ref={frame} build={build} page={mode==='ppt'?build.initialPage:page} persistentPlayback={mode==='ppt'} nonce={String(build.revision)} onState={onFrameState}/>}{(!ready||error)&&<div className="compiled-course-status" role={error?'alert':'status'}><strong>{error?'课件无法正常运行':status}</strong>{error&&<><pre>{error}</pre></>}</div>}</div>;
 const publish=ready&&!error?<PublishButton course={course.id} origin={origin}/>:<span role="status">{error?'运行检查未通过':'正在验证课件'}</span>;
 if(mode==='guide')return <main className="compiled-guide"><header><a href="/">返回课程列表</a>{publish}</header>{surface}</main>;
 return <LocalPreviewContext.Provider value={{publish}}><PptPlayer title={course.title} versionLabel="本地预览" pages={course.pages} activeId={page} notes={typeof current?.snippet==='string'?current.snippet:''} slide={surface} canEdit={false} onHome={()=>location.assign('/')} onEdit={()=>{}} onSelect={select}/></LocalPreviewContext.Provider>;
}
