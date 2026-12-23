import {useEffect,useState,useRef,type RefObject} from 'react';
import {Play,Pause,RotateCcw,RotateCw,Volume2} from 'lucide-react';
import './live-controls.css';
import {channel,readTimeline,externalClock,type Files} from './externalClock';
type Chapter={startMs:number;title:string;thumbnail?:string};
const format=(ms:number)=>{const s=Math.floor(ms/1000);return Math.floor(s/60)+':'+String(s%60).padStart(2,'0')};
export function useLivePreview(frame:RefObject<HTMLIFrameElement|null>,files:Files|undefined,id:string){
 const [captions,setCaptions]=useState<{startMs:number;endMs?:number;text:string}[]>([]);
 const [chapters,setChapters]=useState<Chapter[]>([]);
 const [duration,setDuration]=useState(0),[time,setTime]=useState(0),[paused,setPaused]=useState(true),[error,setError]=useState(''),[cc,setCC]=useState(true);
 const [hasAudio,setHasAudio]=useState(false);
 const [waiting,setWaiting]=useState(false);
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
  setHasAudio(false);
  if(!files||!files[id+'/live.json'])return;
  let doc:ReturnType<typeof readTimeline>;
  try{doc=readTimeline(files,id)}catch(e){setError(String(e));return}
  setHasAudio(!!doc.bytes);setDuration(doc.durationMs);setCaptions(doc.captions);setChapters(doc.chapters);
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
   if(e.target instanceof Element&&e.target.closest('input,select,textarea,[contenteditable=true]'))return;
   if(e.code==='Space'){e.preventDefault();send(paused?'play':'pause')}
   if(e.key==='ArrowLeft'||e.key==='ArrowRight'){e.preventDefault();send('seek',{timeMs:Math.max(0,Math.min(duration,time+(e.key==='ArrowRight'?5000:-5000)))})}
  };
  addEventListener('keydown',key,true);return()=>removeEventListener('keydown',key,true);
 },[time,paused,duration]);
 const seek=(value:number)=>send('seek',{timeMs:Math.max(0,Math.min(duration,value))});
 const segments=chapters.length?chapters:[{startMs:0,title:'当前场景'}];
 const controls=duration>0?<div className="live-controls">
  <div className="live-buttons">
   <button disabled={waiting} title={waiting?'请在画面中选择，或拖动时间轴跳过':'播放 / 暂停'} aria-label={waiting?'等待选择':paused?'播放':'暂停'} onClick={()=>{setError('');send(paused?'play':'pause')}}>{paused?<Play/>:<Pause/>}</button>
   <button aria-label="后退五秒" onClick={()=>seek(time-5000)}><RotateCcw/>5</button>
   <button aria-label="前进五秒" onClick={()=>seek(time+5000)}><RotateCw/>5</button>
   {hasAudio&&<><Volume2/><input aria-label="演播音量" type="range" min={0} max={1} step={.05} value={volume} onChange={e=>send('volume',{volume:+e.target.value})}/></>}
   <time>{format(time)} <span>/ {format(duration)}</span></time>
   <span className="live-kind" role="status">{waiting?'等待选择 · 时间轴已暂停':'演播 Live'}</span>
   {captions.length>0&&<button aria-pressed={cc} onClick={()=>setCC(!cc)}>字幕</button>}
   <select aria-label="演播倍速" value={rate} onChange={e=>send('rate',{rate:+e.target.value})}>{[.5,.75,1,1.25,1.5,2].map(x=><option key={x} value={x}>{x}×</option>)}</select>
  </div>
  <div className="live-timeline-heading"><strong>时间轴</strong><span>{chapters.length+' 个场景'}</span><small>点击或拖动定位</small></div>
  <div className="live-timeline">
   <div className="live-ruler">{Array.from({length:Math.ceil(duration/5000)},(_,i)=><span key={i} style={{left:i*5000/duration*100+'%'}}>{format(i*5000)}</span>)}<span className="live-end">{format(duration)}</span></div>
   <div className="live-filmstrip">{segments.map((c,i)=>{
    const end=segments[i+1]?.startMs??duration,active=time>=c.startMs&&time<end;
    return <div key={c.startMs} className={'live-segment'+(active?' is-active':'')} style={{width:(end-c.startMs)/duration*100+'%'}}>
     {c.thumbnail&&<img src={c.thumbnail} alt="" draggable={false}/>}<div className="live-segment-caption"><span>{c.title}</span><small>{format(c.startMs)}</small></div>
    </div>
   })}</div>
   <div className="live-playhead" style={{left:Math.min(100,time/duration*100)+'%'}}><span/></div>
   <input aria-label="演播进度" className="live-scrubber" type="range" min={0} max={duration} step={1} value={time} onChange={e=>seek(+e.target.value)}/>
  </div>
  {error&&<p className="live-error" role="alert">{error}</p>}
 </div>:undefined;
 const current=[...captions].reverse().find(c=>time>=c.startMs&&(c.endMs===undefined||time<c.endMs));
 return {controls,error,subtitle:duration&&cc&&!waiting?current?.text:undefined,active:duration>0};
}
