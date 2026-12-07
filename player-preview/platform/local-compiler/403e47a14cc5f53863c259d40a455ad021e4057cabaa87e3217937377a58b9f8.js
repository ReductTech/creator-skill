/* Shuku-owned transport for sandboxed course artifacts. No credentials enter the frame. */
(function installShukuBridge(){
 if(globalThis.__SHUKU_BRIDGE__)return;globalThis.__SHUKU_BRIDGE__=true;
 // Record bounded failure evidence even when a dynamic entry fails before React
 // mounts. The host owns diagnostics and recovery; never reload a lesson itself.
 let diagnosticCount=0;
 function reportFailure(kind,error,fatal){
  if(error?.name==='AbortError'||diagnosticCount>=20)return;diagnosticCount++;
  const data={channel:'shuku-runtime-diagnostic-v1',kind,fatal,name:String(error?.name||'Error').slice(0,80),
   message:String(error?.message||error||'课件资源加载失败').slice(0,500),stack:String(error?.stack||'').slice(0,2200)};
  if(parent!==globalThis)parent.postMessage(data,'*');
  else if(fatal){
   const root=document.getElementById('root');
   if(root&&!root.childElementCount){const panel=document.createElement('p');panel.setAttribute('role','alert');panel.textContent='课件暂时未能打开，请刷新当前页面后重试。';panel.style.cssText='padding:32px;font:16px/1.8 system-ui';root.appendChild(panel);}
  }
 }
 addEventListener('error',event=>{
  const root=document.getElementById('root');
  const source=event.target?.getAttribute?.('src')||event.target?.getAttribute?.('href');
  reportFailure(source?'resource-error':'uncaught-error',event.error||event.message||source,!!root&&!root.childElementCount);
 },true);
 addEventListener('unhandledrejection',event=>{const root=document.getElementById('root');reportFailure('unhandled-rejection',event.reason,!!root&&!root.childElementCount);});
 // Preserve course-owned experiment values without exposing host storage or credentials.
 if(typeof Storage!=='undefined')for(const area of ['localStorage','sessionStorage']){
  try{globalThis[area].getItem('__shuku_probe__');}catch{
   let initial={};try{if(name.startsWith('shuku-course-storage:'))initial=JSON.parse(name.slice(21))[area]||{};}catch{}
   const values=new Map(Object.entries(initial));
   const notify=(action,key,value)=>{if(parent!==globalThis)parent.postMessage({channel:'shuku-storage-v1',area,action,key,value},'*');};
   const storage={get length(){return values.size;},key:index=>[...values.keys()][index]??null,getItem:key=>values.get(String(key))??null,
    setItem(key,value){key=String(key);value=String(value);values.set(key,value);notify('set',key,value);},
    removeItem(key){key=String(key);values.delete(key);notify('remove',key);},clear(){values.clear();notify('clear');}};
   Object.defineProperty(globalThis,area,{value:storage,configurable:true});
  }
 }
 // Canvas pixel reads need CORS even for artifact images: sandbox origins are opaque.
 if(typeof HTMLImageElement!=='undefined'){
 const imageSrc=Object.getOwnPropertyDescriptor(HTMLImageElement.prototype,'src');
 const prepareImage=(image,value)=>{
  try{const url=new URL(String(value),document.baseURI||location.href);
   if(/^https?:$/.test(url.protocol)&&url.origin===new URL(location.href).origin&&!image.crossOrigin)image.crossOrigin='anonymous';
  }catch{/* Leave malformed image URLs to the browser. */}
 };
 if(imageSrc?.set)Object.defineProperty(HTMLImageElement.prototype,'src',{...imageSrc,set(value){prepareImage(this,value);imageSrc.set.call(this,value);}});
 const imageAttribute=HTMLImageElement.prototype.setAttribute;
 HTMLImageElement.prototype.setAttribute=function(name,value){if(name.toLowerCase()==='src')prepareImage(this,value);return imageAttribute.call(this,name,value);};
 }
 const pending=new Map();
 function requestId(){
  if(typeof crypto.randomUUID==='function')return crypto.randomUUID();
  const bytes=crypto.getRandomValues(new Uint8Array(16));
  bytes[6]=(bytes[6]&15)|64;bytes[8]=(bytes[8]&63)|128;
  const value=Array.from(bytes,byte=>byte.toString(16).padStart(2,'0')).join('');
  return value.slice(0,8)+'-'+value.slice(8,12)+'-'+value.slice(12,16)+'-'+value.slice(16,20)+'-'+value.slice(20);
 }
 addEventListener('message',event=>{
  if(event.data?.channel!=='shuku-course-v1')return;
  if(event.source!==parent){
   const child=[...document.querySelectorAll('iframe')].some(frame=>frame.contentWindow===event.source);
   if(!child)return;
   const source=event.source,id=requestId(),timer=setTimeout(()=>pending.delete(id),1850000);
   pending.set(id,data=>{clearTimeout(timer);source.postMessage({...data,id:event.data.id},'*');});
   parent.postMessage({...event.data,id},'*');return;
  }
  const callback=pending.get(event.data.id);if(!callback)return;
  pending.delete(event.data.id);callback(event.data);
 });
 if(typeof HTMLIFrameElement!=='undefined'){
  const descriptor=Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype,'srcdoc');
  const inject=value=>'<script>('+installShukuBridge.toString()+')();<'+'/script>'+value;
  if(descriptor?.set)Object.defineProperty(HTMLIFrameElement.prototype,'srcdoc',{...descriptor,set(value){descriptor.set.call(this,inject(value));}});
  const setAttribute=HTMLIFrameElement.prototype.setAttribute;
  HTMLIFrameElement.prototype.setAttribute=function(name,value){return setAttribute.call(this,name,name.toLowerCase()==='srcdoc'?inject(value):value);};
 }
})();
