import React,{useEffect,useRef,useState} from 'react';
import {createRoot} from 'react-dom/client';
import {PptPlayer,type PlayerPage} from '@shuku/player';
import {metadata} from 'virtual:shuku-course';
import {mountCourse} from './course-entry';
import './styles.css';
import './offline-player.css';

const params=new URLSearchParams(location.search);
function pageUrl(id:string){
 const url=new URL(location.href);
 url.searchParams.set('mode','ppt');url.searchParams.set('page',id);
 url.searchParams.set('scenedeckCapture','1');url.searchParams.set('shukuViewer','1');
 return url.href;
}

/** A nearby-only local preview also supports releases predating static thumbnails. */
function LocalThumbnail({page}:{page:PlayerPage}){
 const container=useRef<HTMLSpanElement>(null);
 const [visible,setVisible]=useState(false),[scale,setScale]=useState(0);
 useEffect(()=>{
  const element=container.current!;
  const resize=new ResizeObserver(()=>setScale(element.clientWidth/1600));resize.observe(element);
  const observer=new IntersectionObserver(([entry])=>setVisible(entry.isIntersecting),{rootMargin:'160px'});
  observer.observe(element);
  return()=>{resize.disconnect();observer.disconnect();};
 },[]);
 const image=metadata.offlineThumbnails?.[page.id];
 return <span ref={container} className="shuku-offline-thumbnail">
  {image?<img src={image} alt={page.title||'页面预览'}/>:visible&&scale>0?
   <iframe title={`${page.title||'幻灯片'}预览`} tabIndex={-1} aria-hidden="true" src={pageUrl(page.id)} style={{transform:`scale(${scale})`}}/>:
   <span className="shuku-offline-thumbnail-title">{page.title}</span>}
 </span>;
}

function OfflinePlayer(){
 const initial=metadata.pages.find((page:PlayerPage)=>page.id===params.get('page'))||metadata.pages[0];
 const [activeId,setActiveId]=useState(initial.id),[error,setError]=useState('');
 const frame=useRef<HTMLIFrameElement>(null);
 const current=metadata.pages.find((page:PlayerPage)=>page.id===activeId)!;
 useEffect(()=>{
  const receive=(event:MessageEvent)=>{
   if(event.source!==frame.current?.contentWindow)return;
   if(event.data?.channel==='shuku-player-v1'&&event.data.action==='page'&&metadata.pages.some((page:PlayerPage)=>page.id===event.data.page))setActiveId(event.data.page);
   if(event.data?.channel==='shuku-runtime-diagnostic-v1'&&event.data.fatal)setError('此页未能打开，请完整解压离线包后重试。');
  };
  addEventListener('message',receive);return()=>removeEventListener('message',receive);
 },[]);
 function select(id:string){
  setError('');setActiveId(id);
  const url=new URL(location.href);url.searchParams.set('page',id);
  try{history.replaceState(null,'',url);}catch{}
 }
 return <PptPlayer title={metadata.title} versionLabel="离线课件" pages={metadata.pages} activeId={activeId}
  notes={typeof current.snippet==='string'?current.snippet:''} error={error} canEdit={false}
  onHome={()=>select(metadata.pages[0].id)} onEdit={()=>{}} onSelect={select}
  renderThumbnail={page=><LocalThumbnail page={page}/>}
  slide={<iframe ref={frame} key={activeId} className="shuku-offline-slide" title="课件内容" src={pageUrl(activeId)} allow="fullscreen"/>}/>;
}

document.title=metadata.title+' · 术库离线课件';
if(params.get('scenedeckCapture')==='1'){
 // The frozen style renders only the teaching surface; the shell always uses
 // the current platform player, even when the course embeds an older player.
 mountCourse();
}else createRoot(document.getElementById('root')!).render(<OfflinePlayer/>);
