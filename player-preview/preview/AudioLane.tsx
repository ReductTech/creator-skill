import {memo,useEffect,useRef} from 'react';
export function stamp(ms:number){
 const s=Math.floor(ms/1000);
 return [Math.floor(s/60),s%60].map(n=>String(n).padStart(2,'0')).join(':')+'.'+String(Math.floor(ms%1000/10)).padStart(2,'0');
}
export const AudioLane=memo(function AudioLane({bytes}:{bytes:Uint8Array}){
 const ref=useRef<HTMLCanvasElement>(null);
 useEffect(()=>{
  let cancelled=false;
  const ctx=new OfflineAudioContext(1,1,16000);
  ctx.decodeAudioData(new Uint8Array(bytes).buffer).then(buffer=>{
   if(cancelled||!ref.current)return;
   const c=ref.current.getContext('2d')!, data=buffer.getChannelData(0);
   c.clearRect(0,0,2400,64);c.fillStyle='#5389d7';
   for(let i=0;i<1200;i++){
    let peak=0;
    for(let j=Math.floor(i*data.length/1200);j<(i+1)*data.length/1200;j++)peak=Math.max(peak,Math.abs(data[j]));
    const height=Math.max(1,30*Math.sqrt(peak));
    c.fillRect(2*i,32-height,1.5,2*height);
   }
  }).catch(()=>{if(!cancelled&&ref.current)ref.current.hidden=true});
  return ()=>{cancelled=true};
 },[bytes]);
 return <canvas className="ln-wave" width="2400" height="64" ref={ref} aria-label="旁白波形"/>;
});
