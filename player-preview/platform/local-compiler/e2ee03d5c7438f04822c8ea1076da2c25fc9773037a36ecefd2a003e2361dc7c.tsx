import {useEffect,useRef,useState,type ReactNode} from 'react';
import type {PlayerPage} from './contracts';
import './styles/pages.css';

/** Shared navigation; the host owns page order and persistence. */
/** renderOverlay draws page-level controls beside the thumbnail button (never nested inside it). */
export function PlayerPages({pages,activeId,renderThumbnail,renderOverlay,onSelect,onMove,onAddPage,addPageDisabled=false,addPageLabel='新建幻灯片',disabled=false}:{pages:PlayerPage[];activeId:string;renderThumbnail?:(page:PlayerPage,active:boolean)=>ReactNode;renderOverlay?:(page:PlayerPage)=>ReactNode;onSelect:(id:string)=>void;onMove?:(moving:string,target:string,after:boolean)=>void;onAddPage?:()=>void;addPageDisabled?:boolean;addPageLabel?:string;disabled?:boolean}){
 const [outline,setOutline]=useState(false),[drop,setDrop]=useState<{id:string;after:boolean}|null>(null);
 const dragging=useRef<string|null>(null),list=useRef<HTMLDivElement>(null);
 const pageIds=pages.map(page=>page.id).join('\0');
 useEffect(()=>{
  const scroller=list.current;if(!scroller)return;
  const reveal=()=>{
   const item=scroller.querySelector<HTMLElement>('[aria-current="page"]');if(!item)return;
   const itemBox=item.getBoundingClientRect(),box=scroller.getBoundingClientRect();
   if(itemBox.left<box.left)scroller.scrollLeft-=box.left-itemBox.left;
   else if(itemBox.right>box.right)scroller.scrollLeft+=itemBox.right-box.right;
   if(itemBox.top<box.top)scroller.scrollTop-=box.top-itemBox.top;
   else if(itemBox.bottom>box.bottom)scroller.scrollTop+=itemBox.bottom-box.bottom;
  };
  reveal();
  if(typeof ResizeObserver!=='function')return;
  const observer=new ResizeObserver(reveal);observer.observe(scroller);
  return()=>observer.disconnect();
 },[activeId,pageIds]);
 return <aside className="cw-sidebar cw-ppt-sidebar player-page-sidebar" aria-label="幻灯片导航"><header className="cw-pages-heading"><strong>幻灯片 <span>{pages.length}</span></strong><button data-ui-action="compact" aria-pressed={outline} onClick={()=>setOutline(!outline)}>{outline?'隐藏大纲':'显示大纲'}</button></header><div className="cw-unified-pages" data-player-thumbnail-list ref={list}>
  {pages.map((item,index)=>{const displayNumber=item.number??index+1;return <article key={item.id} aria-label={`第${displayNumber}页`} className={'cw-ppt-page'+(item.id===activeId?' active':'')+(drop?.id===item.id?(drop.after?' drop-after':' drop-before'):'')}
   draggable={!!onMove&&!disabled} onDragStart={event=>{dragging.current=item.id;event.dataTransfer.effectAllowed='move';event.dataTransfer.setData('application/x-shuku-page',item.id);}}
   onDragOver={event=>{if(!dragging.current||disabled||!onMove||dragging.current===item.id)return;event.preventDefault();const bounds=event.currentTarget.getBoundingClientRect();setDrop({id:item.id,after:event.clientY>bounds.top+bounds.height/2});}}
   onDrop={event=>{event.preventDefault();if(dragging.current&&drop&&!disabled)onMove?.(dragging.current,item.id,drop.after);dragging.current=null;setDrop(null);}}
   onDragEnd={()=>{dragging.current=null;setDrop(null);}}>
   <div className="cw-ppt-page-row"><span className="cw-ppt-index">{String(displayNumber).padStart(2,'0')}</span><button className="cw-ppt-thumb" aria-label={`打开第${displayNumber}页：${item.title||item.id}`} aria-current={item.id===activeId?'page':undefined} title={onMove?'拖动调整顺序 · Alt+↑ / ↓':item.title||undefined}
    aria-keyshortcuts={onMove?'Alt+ArrowUp Alt+ArrowDown':undefined} onClick={()=>onSelect(item.id)} onKeyDown={event=>{if(disabled||!onMove||!event.altKey||!['ArrowUp','ArrowDown'].includes(event.key))return;event.preventDefault();const target=pages[index+(event.key==='ArrowUp'?-1:1)];if(target)onMove(item.id,target.id,event.key==='ArrowDown');}}>
    {renderThumbnail?.(item,item.id===activeId)??<span className="cw-ppt-placeholder">{item.title||item.id}</span>}
   </button>{renderOverlay?.(item)}</div>{outline&&<button data-ui-action="compact" className="cw-ppt-title" onClick={()=>onSelect(item.id)}>{item.title||item.id}</button>}
  </article>;})}
  </div>{onAddPage&&<div className="cw-pages-footer"><button data-ui-action="compact" type="button" className="cw-add-page" disabled={disabled||addPageDisabled} onClick={onAddPage}><svg width="14" height="14" viewBox="0 0 16 16" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" aria-hidden="true"><path d="M8 3.5v9M3.5 8h9"/></svg>{addPageLabel}</button></div>}</aside>;
}
