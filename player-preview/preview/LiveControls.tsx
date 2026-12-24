import {useEffect,useLayoutEffect,useCallback,useState,useRef,type RefObject,type PointerEvent} from 'react';
import {Play,Pause,Volume2,VolumeX,Subtitles,Minus,Plus,Maximize2,TextSelect} from 'lucide-react';
import './live-controls.css';
import {wheelZoom,zoomScroll} from './timelineNavigation';
import {AudioLane,stamp} from './AudioLane';
import {channel,readTimeline,externalClock,type Files} from './externalClock';
type Selection={startMs:number;endMs:number;text?:string};
type Chapter={startMs:number;title:string;thumbnail?:string};
const format=(ms:number)=>{const s=Math.floor(ms/1000);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};
export function useLivePreview(frame:RefObject<HTMLIFrameElement|null>,files:Files|undefined,id:string){
 const [captions,setCaptions]=useState<{startMs:number;endMs?:number;text:string}[]>([]);
 const [chapters,setChapters]=useState<Chapter[]>([]);
 const [duration,setDuration]=useState(0),[time,setTime]=useState(0),[paused,setPaused]=useState(true),[error,setError]=useState(''),[cc,setCC]=useState(true);
 const [audio,setAudio]=useState<Uint8Array>();
 const [waiting,setWaiting]=useState(false);
 const [zoom,setZoom]=useState(1),[selection,setSelection]=useState<Selection>();
 const timeline=useRef<HTMLDivElement>(null);
 const dragging=useRef(false);
 const scroller=useRef<HTMLDivElement|null>(null),zoomValue=useRef(1),lastVolume=useRef(1);
 const zoomAnchor=useRef<{fraction:number;x:number}|undefined>(undefined);
 const wheelCleanup=useRef<(()=>void)|undefined>(undefined);
 const scrollRef=useCallback((node:HTMLDivElement|null)=>{
  wheelCleanup.current?.();scroller.current=node;
  if(!node)return;
  const wheel=(e:WheelEvent)=>{
   if(e.shiftKey||Math.abs(e.deltaX)>Math.abs(e.deltaY))return;
   if(!e.deltaY)return;
   e.preventDefault();
   const width=node.scrollWidth,x=Math.max(0,Math.min(node.clientWidth,e.clientX-node.getBoundingClientRect().left));
   const next=wheelZoom(zoomValue.current,e.deltaY,e.deltaMode,node.clientHeight);
   if(next===zoomValue.current)return;
   zoomAnchor.current={fraction:(node.scrollLeft+x)/width,x};
   zoomValue.current=next;setZoom(next);
  };
  node.addEventListener('wheel',wheel,{passive:false});
  wheelCleanup.current=()=>node.removeEventListener('wheel',wheel);
 },[]);
 useLayoutEffect(()=>{
  zoomValue.current=zoom;
  const node=scroller.current,anchor=zoomAnchor.current;
  if(node&&anchor){node.scrollLeft=zoomScroll(anchor.fraction,node.scrollWidth,anchor.x,node.clientWidth);zoomAnchor.current=undefined}
 },[zoom]);
 useEffect(()=>()=>wheelCleanup.current?.(),[]);
 function changeZoom(next:number){
  const node=scroller.current;
  if(node)zoomAnchor.current={fraction:(node.scrollLeft+node.clientWidth/2)/node.scrollWidth,x:node.clientWidth/2};
  zoomValue.current=Math.max(1,Math.min(8,next));setZoom(zoomValue.current);
 }
 const engine=useRef<ReturnType<typeof externalClock>|undefined>(undefined);
 const [rate,setRate]=useState(1),[volume,setVolume]=useState(1);
 const settings=useRef({rate,volume});settings.current={rate,volume};
 const send=(type:string,data:Record<string,number>={})=>{
  if(type==='play')setError('');
  if(type==='rate')setRate(data.rate);
  if(type==='volume')setVolume(data.volume);
  engine.current?.command(type,data);
 };
 useEffect(()=>{
  setDuration(0);setTime(0);setPaused(true);setWaiting(false);setError('');setCaptions([]);setChapters([]);
  setAudio(undefined);setSelection(undefined);setZoom(1);
  if(!files||!files[id+'/live.json'])return;
  let doc:ReturnType<typeof readTimeline>;
  try{doc=readTimeline(files,id)}catch(e){setError(String(e));return}
  setAudio(doc.bytes);setDuration(doc.durationMs);setCaptions(doc.captions);setChapters(doc.chapters);
  const post=(data:object)=>frame.current?.contentWindow?.postMessage(data,'*');
  const receive=(e:MessageEvent)=>{
   if(e.source!==frame.current?.contentWindow||e.data?.channel!==channel)return;
   if(e.data.type==='ready'&&!engine.current){
    engine.current=externalClock(doc,post,(ms,stop)=>{setTime(ms);setPaused(stop)},setError,setWaiting);
    engine.current.command('rate',{rate:settings.current.rate});
    engine.current.command('volume',{volume:settings.current.volume});
    engine.current.start();
   }else engine.current?.receive(e.data);
  };
  addEventListener('message',receive);
  const timer=setInterval(()=>{if(!engine.current)post({channel,type:'hello'})},500);
  return()=>{clearInterval(timer);removeEventListener('message',receive);engine.current?.dispose();engine.current=undefined};
 },[frame,files,id]);
 useEffect(()=>{
  if(!duration)return;
  const key=(e:KeyboardEvent)=>{
   if(e.target instanceof Element&&e.target.closest('button,input,select,textarea,[role=slider],[contenteditable=true]'))return;
   if(e.code==='Space'){e.preventDefault();send(paused?'play':'pause')}
   if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();send('seek',{timeMs:Math.max(0,Math.min(duration,time+(e.key==='ArrowRight'?5000:-5000)))})}
  };
  addEventListener('keydown',key,true);return()=>removeEventListener('keydown',key,true);
 },[time,paused,duration]);
 const seek=(value:number)=>send('seek',{timeMs:Math.max(0,Math.min(duration,value))});
 function scrub(e:PointerEvent<HTMLElement>){
  const bounds=timeline.current?.getBoundingClientRect();if(!bounds)return;
  send('pause');setSelection(undefined);seek((e.clientX-bounds.left)/bounds.width*duration);
 }
 function choose(startMs:number,endMs:number,text?:string){
  send('pause');seek(startMs);setSelection({startMs,endMs,text});
 }
 const selectedCue=selection?.text;
 const segments=chapters.length?chapters:[{startMs:0,title:'当前场景'}];
 const controls=duration>0?<div className="live-controls">
  <div className="live-transport" role="toolbar" aria-label="播放控制栏">
   <div className="live-transport-play">
    <button className="live-play-button" disabled={waiting} title="空格键播放或暂停" aria-label={paused?'播放':'暂停'} onClick={()=>{setError('');send(paused?'play':'pause')}}>{paused?<Play/>:<Pause/>}<span>{paused?'播放':'暂停'}</span></button>
    <time aria-label="当前时间与总时长">{stamp(time)}<span> / {stamp(duration)}</span></time>
   </div>
   {audio&&<div className="live-volume-group">
    <button className="live-mute-button" aria-label={volume?'静音':'取消静音'} title={volume?'点击静音':'点击恢复声音'} onClick={()=>{if(volume>0)lastVolume.current=volume;send('volume',{volume:volume>0?0:lastVolume.current})}}>{volume?<Volume2/>:<VolumeX/>}<span>音量</span></button>
    <input aria-label="音量" type="range" min={0} max={1} step={.01} value={volume} onChange={e=>send('volume',{volume:+e.target.value})}/><output>{Math.round(volume*100)}%</output>
   </div>}
   <span className="live-transport-message" role="status">{waiting?'请在画面中完成选择':null}</span>
   <div className="live-view-settings">
    {captions.length>0&&<button className="live-caption-button" aria-pressed={cc} onClick={()=>setCC(!cc)}><Subtitles/><span>字幕</span><b>{cc?'开':'关'}</b></button>}
    <label className="live-speed"><span>倍速</span><select aria-label="播放倍速" value={rate} onChange={e=>send('rate',{rate:+e.target.value})}>{[.5,.75,1,1.25,1.5,2].map(x=><option key={x} value={x}>{x}×</option>)}</select></label>
   </div>
  </div>
  <div className="live-timeline-heading"><strong>时间轴</strong><span>{chapters.length} 个场景</span><small>滚轮缩放 · Shift + 滚轮横移 · 拖动定位</small>
   <div className="live-zoom"><button aria-label="缩小时间轴" disabled={zoom<=1} onClick={()=>changeZoom(zoom/1.5)}><Minus/></button><span>{Math.round(zoom*100)}%</span><button aria-label="放大时间轴" disabled={zoom>=8} onClick={()=>changeZoom(zoom*1.5)}><Plus/></button><button aria-label="适应整个时间轴" title="显示完整时间轴" onClick={()=>changeZoom(1)}><Maximize2/></button></div>
  </div>
  <div className="live-timeline-scroll" ref={scrollRef}><div className="live-timeline" ref={timeline} style={{width:zoom*100+'%'}}>
   <div className="live-ruler" role="slider" aria-label="演播进度" aria-valuemin={0} aria-valuemax={duration} aria-valuenow={Math.round(time)} aria-valuetext={stamp(time)} tabIndex={0}
    onKeyDown={e=>{if(['ArrowLeft','ArrowRight','Home','End'].includes(e.key)){e.preventDefault();e.stopPropagation();send('pause');setSelection(undefined);seek(e.key==='Home'?0:e.key==='End'?duration:time+(e.key==='ArrowRight'?1000:-1000))}}}
    onPointerDown={e=>{if(e.button!==0)return;dragging.current=true;e.currentTarget.setPointerCapture(e.pointerId);scrub(e)}} onPointerMove={e=>{if(dragging.current)scrub(e)}} onPointerUp={()=>{dragging.current=false}} onPointerCancel={()=>{dragging.current=false}}>
    {Array.from({length:Math.max(1,Math.floor(duration/(zoom>=4?1000:zoom>=2?2000:5000)))},(_,i)=><span key={i} style={{left:i*(zoom>=4?1000:zoom>=2?2000:5000)/duration*100+'%'}}>{format(i*(zoom>=4?1000:zoom>=2?2000:5000))}</span>)}<span className="live-end">{format(duration)}</span>
   </div>
   <div className="live-filmstrip" onPointerDown={e=>{if(e.button!==0)return;dragging.current=true;e.currentTarget.setPointerCapture(e.pointerId);scrub(e)}} onPointerMove={e=>{if(dragging.current)scrub(e)}} onPointerUp={()=>{dragging.current=false}} onPointerCancel={()=>{dragging.current=false}}>{segments.map((c,i)=>{
    const end=segments[i+1]?.startMs??duration,active=time>=c.startMs&&time<end;
    return <button type="button" key={c.startMs} title={c.title+' · '+format(c.startMs)} aria-label={'跳到场景 '+c.title} aria-current={active?'true':undefined} className={'live-segment'+(active?' is-active':'')} style={{width:(end-c.startMs)/duration*100+'%'}} onClick={e=>{if(e.detail===0)choose(c.startMs,end)}}>
     {c.thumbnail&&<img src={c.thumbnail} alt="" draggable={false}/>}<div className="live-segment-caption"><span><em>{String(i+1).padStart(2,'0')}</em>{c.title}</span><small>{format(c.startMs)}</small></div>
    </button>
   })}</div>
   {audio&&<AudioLane bytes={audio}/>}
   <div className="ln-cues" aria-label="字幕轨道">{captions.map((c,i)=><button type="button" key={i} title={c.text} aria-label={'选择字幕 '+c.text} aria-pressed={selection?.startMs===c.startMs&&!!selectedCue} style={{left:c.startMs/duration*100+'%',width:((c.endMs??duration)-c.startMs)/duration*100+'%'}} onClick={()=>choose(c.startMs,c.endMs??duration,c.text)}>{c.text}</button>)}</div>
   <div className="live-playhead" style={{left:Math.min(100,time/duration*100)+'%'}}><span/></div>
  </div></div>
  {selectedCue&&<div className="live-cue-detail"><TextSelect/><time>{stamp(selection.startMs)}</time><p>{selectedCue}</p><button aria-label="取消字幕选择" onClick={()=>setSelection(undefined)}>取消选择</button></div>}
  {error&&<p className="live-error" role="alert">{error}</p>}
 </div>:undefined;
 const current=[...captions].reverse().find(c=>time>=c.startMs&&(c.endMs===undefined||time<c.endMs));
 return {controls,error,time:Math.round(time),paused,seek,send,duration,chapters,selection,subtitle:duration&&cc&&!waiting?current?.text:undefined,active:duration>0};
}
