import {useEffect,useRef,useState,type PointerEvent,type RefObject} from 'react';
import {createPortal} from 'react-dom';
import {ArrowUpRight,MessageSquarePlus,Square,Undo2,X,Check} from 'lucide-react';
import './feedback.css';

type Tool='rect'|'arrow';
type Point={x:number;y:number};
export type Mark=Point & {type:Tool;x2:number;y2:number};
type Note={id:number;page:string;afterActions?:boolean;status:'open'|'resolved';comment:string;marks:Mark[]};
type Props={course:string;page:string;revision?:string;frame:RefObject<HTMLIFrameElement|null>};

export function capture(frame:Window,page:string):Promise<string> {
  return new Promise((resolve,reject)=>{
    const {port1,port2}=new MessageChannel();
    const timer=setTimeout(()=>{port1.close();reject(Error('截图超时，请重试。'));},10000);
    port1.onmessage=({data})=>{
      clearTimeout(timer);port1.close();
      if(data.error)reject(Error(data.error));else resolve(data.screenshot);
    };
    frame.postMessage({channel:'creator-capture',page},'*',[port2]);
  });
}
export async function annotate(screenshot:string,marks:Mark[]) {
  const image=new Image();
  image.src=screenshot;
  await image.decode();
  const canvas=document.createElement('canvas');
  canvas.width=1600;canvas.height=900;
  const ctx=canvas.getContext('2d')!;
  ctx.drawImage(image,0,0);
  ctx.strokeStyle='#e34a2b';ctx.lineWidth=5;ctx.lineCap='round';ctx.lineJoin='round';
  for(const {type,x,y,x2,y2} of marks){
    if(type==='rect')ctx.strokeRect(x,y,x2-x,y2-y);
    else {
      ctx.save();ctx.translate(x2,y2);ctx.rotate(Math.atan2(y2-y,x2-x));
      ctx.beginPath();ctx.moveTo(-Math.hypot(x2-x,y2-y),0);ctx.lineTo(0,0);
      ctx.moveTo(-20,-13);ctx.lineTo(0,0);ctx.lineTo(-20,13);ctx.stroke();ctx.restore();
    }
  }
  return canvas.toDataURL();
}

export function point(e:PointerEvent<SVGSVGElement>) {
  const b=e.currentTarget.getBoundingClientRect();
  const axis=(n:number,max:number)=>Math.round(Math.min(max,Math.max(0,n*max)));
  return {x:axis((e.clientX-b.left)/b.width,1600),y:axis((e.clientY-b.top)/b.height,900)};
}
export function shape(type:Tool,a:Point,b:Point):Mark {
  return type==='arrow'?{type,...a,x2:b.x,y2:b.y}:
    {type,x:Math.min(a.x,b.x),y:Math.min(a.y,b.y),x2:Math.max(a.x,b.x),y2:Math.max(a.y,b.y)};
}
export function Marks({items}:{items:Mark[]}) {
  return <g stroke="#e34a2b" strokeWidth="5" fill="none" strokeLinejoin="round" strokeLinecap="round">
    {items.map(({type,x,y,x2,y2},i)=>type==='rect'?
      <rect key={i} x={x} y={y} width={x2-x} height={y2-y} rx={6} fill="#fe54280b"/>:
      <g key={i} transform={`translate(${x2} ${y2}) rotate(${Math.atan2(y2-y,x2-x)*180/Math.PI})`}>
        <path d={`M ${-Math.hypot(y2-y,x2-x)} 0 H 0 M -20 -13 L 0 0 -20 13`}/>
      </g>)}
  </g>;
}

export function Feedback({course,page,revision,frame}:Props) {
  const [enabled,setEnabled]=useState(false),[tool,setTool]=useState<Tool>('rect');
  const [notes,setNotes]=useState<Note[]>([]),[selected,select]=useState<Note|null>(null);
  const [marks,setMarks]=useState<Mark[]>([]),[pending,draw]=useState<Mark|null>(null);
  const [comment,setComment]=useState(''),[error,setError]=useState(''),[saving,setSaving]=useState(false);
  const start=useRef<Point|null>(null),input=useRef<HTMLTextAreaElement>(null);
  const shot=useRef<Promise<string>|null>(null),source=useRef('');
  const url='/__creator/feedback?course='+encodeURIComponent(course);
  const wrap=frame.current?.closest('.cw-slide-wrap'),heading=wrap?.closest('main')?.querySelector('.cw-page-heading');
  function reset(){
    start.current=null;shot.current=null;draw(null);setMarks([]);setComment('');setError('');
  }
  useEffect(()=>{
    if(!enabled)return;
    let disposed=false;
    const refresh=async()=>{
      try {
        const response=await fetch(url);
        if(!response.ok)throw Error();
        const list:Note[]=await response.json();
        if(!disposed)setNotes(list.filter(n=>n.page===page).reverse());
      } catch {if(!disposed)setError('读取批注失败');}
    };
    void refresh();
    const ticker=setInterval(refresh,3500);
    return ()=>{disposed=true;clearInterval(ticker);};
  },[enabled,page,url]);
  useEffect(()=>{
    if(!enabled)return;
    function key(e:KeyboardEvent){
      if(selected && ['ArrowRight','ArrowLeft','PageUp','PageDown','ArrowUp','ArrowDown'].includes(e.key))e.preventDefault();
      if(e.key!=='Escape'||saving)return;
      if(selected)select(null);else if(marks.length)reset();else setEnabled(false);
    }
    window.addEventListener('keydown',key,true);
    return ()=>window.removeEventListener('keydown',key,true);
  },[enabled,marks,selected,saving]);
  useEffect(()=>{if(marks.length)input.current?.focus();},[marks]);
  function down(e:PointerEvent<SVGSVGElement>){
    if(e.button!==0||!e.isPrimary||!frame.current?.contentWindow||saving||!revision||marks.length>=32)return;
    e.currentTarget.setPointerCapture(e.pointerId);
    start.current=point(e);
    if(!marks.length){
      source.current=revision;
      shot.current=capture(frame.current.contentWindow,page);
      void shot.current.catch(()=>{}); // Display capture errors when saving.
    }
  }
  function up(e:PointerEvent<SVGSVGElement>){
    if(!start.current||!e.isPrimary)return;
    const m=shape(tool,start.current,point(e));
    start.current=null;draw(null);
    const dx=m.x2-m.x,dy=m.y2-m.y;
    if(tool==='rect'?Math.min(dx,dy)>=6:Math.hypot(dx,dy)>=10)setMarks([...marks,m]);
  }
  async function save(){
    if(!marks.length||!comment.trim()||saving||!revision)return;
    setSaving(true);setError('');
    try{
      if(!shot.current && frame.current?.contentWindow)shot.current=capture(frame.current.contentWindow,page);
      const screenshot=await shot.current!;
      const marked=await annotate(screenshot,marks);
      const res=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({page,revision:source.current,marks,comment,screenshot,marked})});
      const note=await res.json();
      if(!res.ok)throw Error(note.error);
      setNotes(prev=>[note,...prev.filter(n=>n.id!==note.id)]);reset();
    }catch(e){shot.current=null;setError(e instanceof Error?e.message:'保存失败');}
    finally{setSaving(false);}
  }
  const open=notes.filter(n=>n.status==='open');
  const anchorMark=marks[0];
  const width=wrap?.clientWidth||1;
  const anchor=anchorMark && (anchorMark.x2/1600*width+294<width?anchorMark.x2/1600*width+12:anchorMark.x/1600*width-284);
  return <>
    <button className="fb-toggle" disabled={!revision||saving} aria-pressed={enabled}
      onClick={()=>{setEnabled(!enabled);reset();select(null);}}><MessageSquarePlus size={17}/>{enabled?'退出批注':'批注'}</button>
    {enabled&&heading&&createPortal(<section className="fb-tools" aria-label="批注工具">
      <button aria-pressed={tool==='rect'} onClick={()=>setTool('rect')}><Square/>框选</button>
      <button aria-pressed={tool==='arrow'} onClick={()=>setTool('arrow')}><ArrowUpRight/>箭头</button>
      <button title="撤回标记" aria-label="撤回标记" disabled={!marks.length||saving}
        onClick={()=>marks.length===1?reset():setMarks(marks.slice(0,-1))}><Undo2/></button>
      <details><summary>本页批注 · {notes.length}</summary><div className="fb-list">
        {!notes.length&&<span>在画面上拖动，写下修改意见。</span>}
        {notes.map(n=><button key={n.id} onClick={e=>{e.currentTarget.closest('details')!.open=false;select(n);}}>
          <b>#{n.id}</b> <span>{n.comment}</span><small>{n.status==='resolved'?'已处理':'待处理'}</small>
        </button>)}
      </div></details>
    </section>,heading)}
    {enabled&&wrap&&createPortal(<div className="fb-layer">
      <svg className="fb-draw" viewBox="0 0 1600 900" aria-label="拖动添加标记"
        onPointerDown={down} onPointerMove={e=>{if(start.current&&e.isPrimary)draw(shape(tool,start.current,point(e)));}}
        onPointerUp={up} onPointerCancel={()=>{start.current=null;draw(null);}}>
        {!marks.length&&!pending&&open.map(n=><Marks key={n.id} items={n.marks}/>)}
        <Marks items={pending?[...marks,pending]:marks}/>
      </svg>
      {!marks.length&&!pending&&open.map(n=><button key={n.id} className="fb-pin"
        title={n.comment} style={{left:n.marks[0].x/16+'%',top:n.marks[0].y/9+'%'}} onClick={()=>select(n)}>{n.id}</button>)}
      {anchorMark&&!pending&&<form className="fb-card" style={{left:Math.max(4,Math.min(width-276,anchor!)),top:Math.max(2,Math.min((wrap.clientHeight-184),anchorMark.y2/900*wrap.clientHeight+10))}}
        onSubmit={e=>{e.preventDefault();void save();}}>
        <header>修改意见<button type="button" aria-label="取消批注" disabled={saving} onClick={reset}><X/></button></header>
        <textarea ref={input} maxLength={2000} value={comment} onChange={e=>setComment(e.target.value)}
          onKeyDown={e=>{if(e.key==='Enter'&&!e.shiftKey&&!e.nativeEvent.isComposing){e.preventDefault();void save();}}}
          placeholder="这里需要怎么改？" aria-label="修改意见"/>
        <footer><small>可继续添加框或箭头</small><button disabled={!comment.trim()||saving}><Check/>{saving?'保存中':'保存'}</button></footer>
      </form>}
      {error&&<div className="fb-error" role="alert">{error}</div>}
    </div>,wrap)}
    {selected&&createPortal(<div className="fb-backdrop" onClick={()=>select(null)}>
      <section role="dialog" aria-modal="true" aria-label="批注详情" onClick={e=>e.stopPropagation()}>
        <header><b>批注 #{selected.id} · {selected.status==='resolved'?'已处理':'待处理'}</b>
          <button onClick={()=>select(null)} aria-label="关闭详情"><X/></button></header>
        <p>{selected.comment}</p>
        <div className="fb-pair">{(selected.status==='resolved'?['before','after']:['before']).map(side=>
          <figure key={side}><div><img src={url+'&id='+selected.id+'&image='+side} alt={side==='before'?'批注时':'处理后'}/>
            {side==='before'&&<svg viewBox="0 0 1600 900"><Marks items={selected.marks}/></svg>}</div>
            <figcaption>{side==='before'?'批注时 · 原操作状态':selected.afterActions?'处理后 · 已执行交互':'处理后 · 页面初始状态'}</figcaption></figure>)}</div>
      </section>
    </div>,document.body)}
  </>;
}
