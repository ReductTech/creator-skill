// Playback transport. The scene never sees audio, rate or playback state.
export type Files=Record<string,Uint8Array>;
type Track={file:string;startMs?:number;offsetMs?:number};
type Manifest={durationMs?:number;audio?:Track;captions?:string;chapters?:string;scenes?:{id?:string;title?:string;entry?:string;durationMs:number;thumbnail?:string}[]};
type Caption={startMs:number;endMs?:number;text:string};
type Chapter={startMs:number;title:string;thumbnail?:string};
type Timeline={durationMs:number;chapters:Chapter[];captions:Caption[];audio?:Track;bytes?:Uint8Array};
export function readTimeline(files:Files,id:string):Timeline{
 const read=(file:string)=>JSON.parse(new TextDecoder().decode(files[id+'/'+file]).replace(/^\uFEFF/,''));
 if(files[id+'/storyboard.json']){
  const board=read('storyboard.json');
  if(board.version!==1||!Array.isArray(board.scenes)||!board.scenes.length)throw Error('分镜脚本版本或场景列表无效');
  let durationMs=0;
  const chapters=board.scenes.map((scene:any)=>{
   if(!Number.isFinite(scene.durationMs)||scene.durationMs<=0)throw Error('场景时长无效');
   const startMs=durationMs;
   durationMs+=scene.durationMs;
   const image=files[id+'/'+scene.thumbnail];
   let thumbnail;
   if(image&&image.length<200000){
    let binary='';
    for(const byte of image)binary+=String.fromCharCode(byte);
    thumbnail='data:image/webp;base64,'+btoa(binary);
   }
   return {startMs,title:String(scene.title??scene.id),thumbnail};
  });
  const captions=board.subtitles?read(board.subtitles):[];
  if(!Array.isArray(captions))throw Error('字幕格式无效');
  const audio:Track|undefined=board.audio;
  return {durationMs,chapters,captions,audio,bytes:audio?files[id+'/'+audio.file]:undefined};
 }
 const doc:Manifest=read('live.json');
 if(Array.isArray(doc.scenes)){
  if(!doc.scenes.length)throw Error('live.json 缺少 scenes');
  let durationMs=0;
  const chapters=doc.scenes.map((scene:any)=>{
   if(!Number.isFinite(scene.durationMs)||scene.durationMs<=0)throw Error('场景时长无效');
   const startMs=durationMs; durationMs+=scene.durationMs;
   return {startMs,title:String(scene.title??scene.id),thumbnail:undefined};
  });
  const captions=doc.captions?read(doc.captions):[];
  if(!Array.isArray(captions))throw Error('字幕格式无效');
  const audio:Track|undefined=doc.audio;
  return {durationMs,chapters,captions,audio,bytes:audio?files[id+'/'+audio.file]:undefined};
 }
 const durationMs=doc.durationMs;
 if(typeof durationMs!=='number'||!Number.isFinite(durationMs)||durationMs<=0)throw Error('live.json 缺少有效时长');
 const list=(file?:string)=>{
  const items=file?read(file):[];
  if(!Array.isArray(items))throw Error('时间标记应为数组');
   return items.filter(c=>c&&Number.isFinite(c.startMs)&&c.startMs>=0&&c.startMs<durationMs).sort((a,b)=>a.startMs-b.startMs);
 };
 return {durationMs, captions:list(doc.captions).filter(c=>typeof c.text==='string'),
  chapters:list(doc.chapters).filter(c=>typeof c.title==='string').map(c=>({...c,thumbnail:/^data:image\/(webp|png|jpeg);base64,/.test(c.thumbnail)?c.thumbnail:undefined})),
  bytes:doc.audio?files[id+'/'+doc.audio.file]:undefined};
}
export const channel='shuku-live-v2';
let sequence=0;
export function externalClock(doc:Timeline,post:(data:object)=>void,
 update:(ms:number,paused:boolean)=>void,error:(msg:string)=>void,waiting:(active:boolean)=>void=()=>{}){
 const end=doc.durationMs;
 let position=0,anchor=0,rate=1,paused=true,raf=0,disposed=false;
 let pending:{requestId:number;timeMs:number}|undefined;
 let timeout=0;
 let hold:{id:string;token:string;allowPlay:boolean}|undefined;
 let lastSent=-Infinity;
 function invalidateFrame(){
  clearTimeout(timeout);pending=undefined;
 }
 function cancelHold(){
  if(!hold)return;
  post({channel,type:'interaction-cancelled',interactionId:hold.id,token:hold.token});
  hold=undefined;waiting(false);
 }
 const url=doc.bytes?URL.createObjectURL(new Blob([new Uint8Array(doc.bytes)])):undefined;
 const audio=url?new Audio(url):undefined;
 let blocked=false;
 if(doc.audio&&!audio)error('未找到配音，画面仍可播放。');
 if(audio)audio.onerror=()=>{blocked=true;error('配音无法解码，画面仍可播放。')};
 const sample=()=>paused?position:Math.min(end,position+(performance.now()-anchor)*rate);
 function syncAudio(ms:number,force=false){
  if(!audio||blocked)return;
  const delta=ms-(doc.audio?.startMs??0);
  const seconds=(delta+(doc.audio?.offsetMs??0))/1000;
  if(delta<0||seconds<0||seconds>=audio.duration){audio.pause();return}
  if(force||(!audio.seeking&&Math.abs(audio.currentTime-seconds)>.1))audio.currentTime=seconds;
  if(paused)audio.pause();
  else if(audio.paused)void audio.play().catch(e=>{
   if(!disposed&&e.name!=='AbortError'){blocked=true;error('配音未启动，画面仍可播放。')}
  });
 }
 function fail(){
  clearTimeout(timeout);pending=undefined;
  position=sample();paused=true;cancelAnimationFrame(raf);audio?.pause();
  update(position,true);error('场景未确认当前画面，请重新定位。');
 }
 function draw(timeMs:number,confirm=false){
  if(confirm){
   invalidateFrame();
   pending={requestId:++sequence,timeMs};
   timeout=window.setTimeout(fail,5000);
   post({channel,type:'set-time',...pending,confirm:true});
  }else post({channel,type:'set-time',timeMs});
  update(timeMs,paused);
 }
 function acknowledge(d:{requestId:number;type:string;timeMs:number}){
  if(!pending||pending.requestId!==d.requestId||pending.timeMs!==d.timeMs)return;
  if(d.type==='failed'){fail();return}
  if(d.type!=='presented')return;
  clearTimeout(timeout);pending=undefined;
  update(d.timeMs,paused);
 }
 function tick(){
  const t=sample();
  if(t>=end){position=end;paused=true;audio?.pause()}
  syncAudio(t);
  if(performance.now()-lastSent>=1000/30||paused){lastSent=performance.now();draw(t)}
  if(!paused)raf=requestAnimationFrame(tick);
 }
 function command(type:string,d:Record<string,number>={}){
  if(type==='seek'||type==='seek-confirm'){cancelHold();invalidateFrame()}
  if(hold&&type==='play')return;
  if(hold&&type==='pause')hold.allowPlay=false;
  if(type!=='volume')invalidateFrame();
  if(type==='volume'){if(audio)audio.volume=d.volume;return}
  position=sample();anchor=performance.now();
  if(type==='seek'||type==='seek-confirm')position=Math.max(0,Math.min(end,d.timeMs));
  if(type==='rate'){rate=d.rate;if(audio)audio.playbackRate=rate}
  if(type==='play'){
   if(position>=end-.5)position=0;
   paused=false;blocked=false;
  }
  if(type==='pause'||type==='seek-confirm')paused=true;
  cancelAnimationFrame(raf);syncAudio(position,true);draw(position,type==='seek-confirm');
  if(!paused)raf=requestAnimationFrame(tick);
 }
 function receive(d:any){
  if(disposed)return;
  if(d.type==='render-error'){error('场景报告画面更新失败。');return}
  if(d.type==='interaction-wait'){
   if(typeof d.interactionId!=='string'||!d.interactionId.length||d.interactionId.length>100)return;
   if(hold){
    if(hold.id===d.interactionId)post({channel,type:'interaction-waiting',interactionId:hold.id,token:hold.token});
    return;
   }
   position=sample();paused=true;cancelAnimationFrame(raf);audio?.pause();invalidateFrame();
   hold={id:d.interactionId,token:crypto.randomUUID(),allowPlay:true};
   waiting(true);update(position,true);
   post({channel,type:'interaction-waiting',interactionId:hold.id,token:hold.token});
   draw(position);
   return;
  }
  if(d.type==='interaction-complete'){
   if(!hold||d.interactionId!==hold.id||d.token!==hold.token)return;
   if(!Number.isFinite(d.targetMs)||d.targetMs<0||d.targetMs>end||typeof d.play!=='boolean'){
    post({channel,type:'interaction-rejected',interactionId:hold.id,token:hold.token});return;
   }
   const token=hold.token,id=hold.id,play=d.play&&hold.allowPlay;
   hold=undefined;waiting(false);invalidateFrame();
   position=d.targetMs;paused=true;anchor=performance.now();audio?.pause();
   post({channel,type:'interaction-accepted',interactionId:id,token});
   draw(position);
   if(play)command('play');
   return;
  }
  acknowledge(d);
 }
 return {command,receive,acknowledge,start:()=>draw(0),dispose(){
  cancelHold();disposed=true;cancelAnimationFrame(raf);clearTimeout(timeout);
  if(audio){audio.onerror=null;audio.pause();audio.removeAttribute('src');audio.load()}
  if(url)URL.revokeObjectURL(url);
 }};
}
