import {useEffect,useRef,useState,type RefObject} from 'react';
import {createPortal} from 'react-dom';
import {MessageSquarePlus,Clock3,Check,X,Plus,MapPin} from 'lucide-react';
import {capture,Marks,type Mark} from './Feedback';
import {stamp} from './AudioLane';
import type {useLivePreview} from './LiveControls';
import './live-notes.css';

type Span={startMs:number;endMs:number};
type Note={id:number;comment:string;marks:Mark[];live:Span;revision:string;status:string};
type Props={course:string;page:string;revision?:string;frame:RefObject<HTMLIFrameElement|null>;live:ReturnType<typeof useLivePreview>};
const label=({startMs,endMs}:Span)=>stamp(startMs)+(startMs===endMs?'':' – '+stamp(endMs));
export function LiveNotes({course,page,frame,revision,live}:Props){
 const [open,setOpen]=useState(new URLSearchParams(location.search).get('review')==='1');
 const [notes,setNotes]=useState<Note[]>([]),[active,select]=useState<Note>();
 const [comment,write]=useState(''),[error,fail]=useState(''),[saving,busy]=useState(false);
 const [range,setRange]=useState<Span>();
 const input=useRef<HTMLTextAreaElement>(null);
 const wrap=frame.current?.closest('.cw-slide-wrap'),main=wrap?.closest('main'),track=main?.querySelector('.live-timeline');
 const url='/__creator/feedback?course='+encodeURIComponent(course);
 const {time,duration,paused,seek,send,selection}=live;
 const span=range??selection??{startMs:time,endMs:time};
 const sceneIndex=live.chapters.reduce((last,c,i)=>c.startMs<=span.startMs?i:last,-1);
 const ready=!!revision&&duration>0,anchored=span.startMs===time;
 useEffect(()=>{
  if(!open)return;
  const controller=new AbortController();
  fetch(url,{signal:controller.signal}).then(r=>{if(!r.ok)throw Error();return r.json()})
   .then((rows:Note[])=>setNotes(rows.filter(n=>n.live).reverse()))
   .catch(()=>{if(!controller.signal.aborted)fail('读取批注失败，请关闭面板后重试。')});
  return ()=>controller.abort();
 },[open,url,revision]);
 useEffect(()=>{setRange(undefined);select(undefined)},[revision]);
 function clear(){select(undefined);setRange(undefined);fail('')}
 function pauseAt(ms:number){send('pause');seek(ms)}
 function jump(n:Note){clear();pauseAt(n.live.startMs);setRange(n.live);select(n)}
 const canSave=ready&&paused&&anchored&&!saving&&!!comment.trim();
 async function save(){
  if(!canSave||!frame.current?.contentWindow)return;
  busy(true);fail('');
  try{
   const screenshot=await capture(frame.current.contentWindow,page),marked=screenshot;
   const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({page,revision,comment,marks:[],screenshot,marked,live:{startMs:span.startMs,endMs:span.endMs}})});
   const n=await r.json();if(!r.ok)throw Error(n.error);
   setNotes(list=>[n,...list.filter(item=>item.id!==n.id)]);write('');clear();
  }catch(e){fail(e instanceof Error?e.message:'保存失败，请重试。')}
  finally{busy(false)}
 }
 const visible=open&&ready&&main&&wrap;
 return <>
  <button className="fb-toggle" disabled={!ready||saving} aria-pressed={open} onClick={()=>{if(!open)send('pause');setOpen(!open)}}><MessageSquarePlus/>{open?'收起批注':'添加批注'}</button>
  {visible&&createPortal(<aside className="ln-panel" aria-label="批注面板">
   <header><div><strong>批注</strong><p>对当前时间点提出修改意见</p></div><button aria-label="关闭批注" disabled={saving} onClick={()=>setOpen(false)}><X/></button></header>
   <section className="ln-editor">
    <div className="ln-location"><span><MapPin/>批注位置</span><button className="ln-position-button" disabled={saving} onClick={()=>{send('pause');setRange({startMs:time,endMs:time});select(undefined)}} title="将这条意见关联到当前播放时间">使用当前时间</button>
     <div className="ln-context"><Clock3/><strong>{label(span)}</strong><small>场景 {String(Math.max(0,sceneIndex)+1).padStart(2,'0')}</small></div>
    </div>
    {selection?.text&&!range&&<blockquote>{selection.text}</blockquote>}
    <label htmlFor="live-note-comment">你的修改意见</label>
    <textarea id="live-note-comment" aria-label="修改说明" ref={input} disabled={saving} value={comment} maxLength={2000}
     onChange={e=>{if(!comment&&!range){send('pause');setRange(span);select(undefined)}write(e.target.value)}} placeholder="例如：这里的文字太小，请放大一些。" onFocus={()=>{if(!range){send('pause');setRange(span);select(undefined)}}} onKeyDown={e=>{if((e.ctrlKey||e.metaKey)&&e.key==='Enter'){e.preventDefault();void save()}}}/>
    <div className="ln-input-footer"><span>填写意见后即可保存</span><small>{comment.length}/2000</small></div>
    {(!paused||!anchored)&&<p className="ln-return">批注已定位在 {stamp(span.startMs)}。<button onClick={()=>pauseAt(span.startMs)}>回到此处</button></p>}
    <button className="ln-submit" disabled={!canSave} onClick={()=>void save()}><Check/>{saving?'正在保存…':'保存这条意见'}</button>
    <p className="ln-local">保存在本地工程，不会发布到术库</p>
    {error&&<p role="alert">{error}</p>}
   </section>
   <div className="ln-history-heading"><strong>批注记录 <small>{notes.length}</small></strong><button className="ln-new-button" disabled={saving} onClick={()=>{clear();write('')}}><Plus/>新建</button></div>
   {!notes.length&&<div className="ln-empty"><MessageSquarePlus/><b>还没有批注</b><p>暂停在需要调整的画面，写下修改说明。</p></div>}
   {notes.map(n=><button className="ln-record" disabled={saving} key={n.id} aria-pressed={active?.id===n.id} onClick={()=>jump(n)}>
    <span><b><Clock3/>{label(n.live)}<small>{n.status==='resolved'?'已处理':'待处理'}</small></b><span>{n.comment}</span>{n.revision!==revision&&<small>来自旧版本</small>}</span>
   </button>)}
  </aside>,main)}
  {visible&&paused&&anchored&&active&&active.marks.length>0&&createPortal(<div className="fb-layer ln-readonly"><svg className="fb-draw" viewBox="0 0 1600 900"><Marks items={active.marks}/></svg></div>,wrap)}
  {visible&&track&&createPortal(<>{notes.map(n=><button key={n.id} className="ln-flag" style={{left:100*n.live.startMs/duration+'%'}} title={n.comment} aria-label={'查看批注 '+n.comment} disabled={saving} onClick={()=>jump(n)}/>)}</>,track)}
 </>;
}
