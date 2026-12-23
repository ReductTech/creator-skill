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
(()=>{
 if(parent===window)return;
 if(globalThis.__SHUKU_READY_PROBE__)return;
 globalThis.__SHUKU_READY_PROBE__=true;
 // Published guides may predate scroll reporting. Observe their rendered
 // section markers at delivery time so the host can track the visible page.
 if(new URLSearchParams(location.search).get('mode')==='guide'){
  let frame=0,lastPage='';
  const report=()=>{
   frame=0;
   let page='',visibleHeight=0;
   for(const section of document.querySelectorAll('[data-step-id]')){
    const rect=section.getBoundingClientRect();
    const height=Math.min(rect.bottom,innerHeight)-Math.max(rect.top,0);
    if(height>visibleHeight&&section.dataset.stepId){
     page=section.dataset.stepId;
     visibleHeight=height;
    }
   }
   if(page&&page!==lastPage){
    lastPage=page;
    parent.postMessage({channel:'shuku-guide-visible-page-v1',page},'*');
   }
  };
  const schedule=()=>{if(!frame)frame=requestAnimationFrame(report);};
  addEventListener('scroll',schedule,{capture:true,passive:true});
  addEventListener('resize',schedule);
  addEventListener('shuku:page-rendered',schedule,{once:true});

  const legacySections=()=>(window.__SHUKU_PAGE_CATALOG__?.pages||[])
   .filter(entry=>entry.id).map(entry=>document.getElementById(entry.id)).filter(Boolean);
  const pageId=section=>section.dataset.stepId||section.id;
  let quoteButton;
  function showQuote(){
   const selection=getSelection();
   if(!selection?.rangeCount||selection.isCollapsed){quoteButton?.remove();return;}
   const range=selection.getRangeAt(0);
   const start=range.startContainer;
   const element=start.nodeType===Node.ELEMENT_NODE?start:start.parentElement;
   const section=element?.closest('[data-step-id]')||legacySections().find(candidate=>candidate.contains(start));
   const page=section&&pageId(section);
   const text=selection.toString().trim();
   if(!text||text.length>500||!page||!section.contains(range.endContainer)){quoteButton?.remove();return;}
   quoteButton?.remove();
   const rect=range.getBoundingClientRect();
   const button=document.createElement('button');
   quoteButton=button;
   button.type='button';
   button.textContent='问AI 助手';
   Object.assign(button.style,{position:'fixed',left:Math.max(4,Math.min(rect.left,innerWidth-120))+'px',
    top:Math.max(4,Math.min(rect.bottom+6,innerHeight-38))+'px',zIndex:2147483647,
    padding:'6px 10px',background:'#254268',color:'#fff',border:'0',borderRadius:'6px',cursor:'pointer'});
   button.addEventListener('pointerdown',event=>event.preventDefault());
   button.addEventListener('click',()=>{
    parent.postMessage({channel:'shuku-guide-quote-v1',page,text},'*');
    selection.removeAllRanges();
    button.remove();
   });
   (document.body||document.documentElement).append(button);
  }
  document.addEventListener('selectionchange',showQuote);
  document.addEventListener('pointerup',event=>{
   if(event.target!==quoteButton)requestAnimationFrame(showQuote);
  });


 }
 let settled=false,checking=false;
 const root=()=>document.getElementById('root')||document.body;
 const stylesReady=()=>{
  if(document.readyState==='loading')return false;
  if(!document.querySelector('style[type="text/tailwindcss"]'))return true;
  const state=globalThis.__SHUKU_STYLE_STATE__;
  if(state)return state.status==='ready';
  // Historical builds use the unmodified browser runtime: wait for its output.
  return [...document.querySelectorAll('style:not([type])')].some(node=>node.textContent.includes('tailwindcss v'));
 };
 const pendingImage=image=>{
  const rect=image.getBoundingClientRect();return (!image.complete||image.hasAttribute('data-shuku-resource-pending'))&&rect.bottom>0&&rect.top<innerHeight&&rect.right>0&&rect.left<innerWidth;
 };
 const rendered=()=>{
  const node=root();if(!node)return false;
  if([...node.querySelectorAll('[data-shuku-page-pending]')].some(el=>{const r=el.getBoundingClientRect();return r.bottom>0&&r.top<innerHeight;}))return false;
  const children=[...node.children].filter(n=>!['SCRIPT','STYLE','LINK'].includes(n.tagName));
  if(!children.length)return !!node.textContent?.trim()&&!node.querySelector('script');
  return !(children.length===1&&children[0].matches('[role="status"],[data-capture-ready="false"]'));
 };
 const check=async()=>{
  if(settled||checking||!stylesReady()||!rendered())return;
  checking=true;
  if(!performance.getEntriesByName('shuku:content-observed').length)performance.mark('shuku:content-observed');
  const images=[...root().querySelectorAll('img')].filter(pendingImage);
  await Promise.all(images.map(image=>new Promise(resolve=>{
   image.addEventListener('load',resolve,{once:true});image.addEventListener('error',resolve,{once:true});
   image.addEventListener('abort',resolve,{once:true});
   if(image.complete&&!image.hasAttribute('data-shuku-resource-pending'))resolve();
  })));
  performance.mark('shuku:visible-assets-ready');
  if(document.fonts)await document.fonts.ready;
  performance.mark('shuku:fonts-ready');
  // Hidden previews still need a readiness acknowledgement; animation frames may stop.
  let painted=false,frame;
  const finish=()=>{
   if(painted)return;painted=true;clearTimeout(timer);cancelAnimationFrame(frame);
   checking=false;if(!stylesReady()||!rendered())return;
   if([...root().querySelectorAll('img')].some(pendingImage)){check();return;}
   settled=true;observer.disconnect();performance.mark('shuku:first-section');dispatchEvent(new Event('shuku:page-rendered'));parent.postMessage({channel:'shuku-playback-ready-v1'},'*');
  };
  const timer=setTimeout(finish,100);
  frame=requestAnimationFrame(()=>{frame=requestAnimationFrame(finish);});
 };
 const observer=new MutationObserver(check);
 observer.observe(document.documentElement,{subtree:true,childList:true,characterData:true});
 addEventListener('shuku:styles',check);
 addEventListener('DOMContentLoaded',check,{once:true});check();
})();
(()=>{
 if(parent===window||globalThis.__SHUKU_POINTER_RELAY__)return;
 globalThis.__SHUKU_POINTER_RELAY__=true;
 const channel='shuku-player-pointer-v1';
 let enabled=false,tracking=false,activeSource;
 const cursor=document.documentElement.dataset;
 const send=data=>parent.postMessage({channel,action:'pointer',...data},'*');
 const stop=()=>{
  if(!activeSource)return;
  activeSource=undefined;
  delete cursor.shukuLaserActive;
  send({pressed:false});
 };
 const publish=(x,y,source)=>{
  if(!activeSource)cursor.shukuLaserActive='';
  activeSource=source;
  send({pressed:true,x,y});
 };
 const configure=target=>target?.postMessage({channel,action:'configure',enabled,tracking},'*');
 const owner=source=>Array.from(document.querySelectorAll('iframe')).find(frame=>frame.contentWindow===source);
 addEventListener('message',event=>{
  const data=event.data;if(data?.channel!==channel)return;
  if(event.source===parent&&data.action==='configure'&&typeof data.enabled==='boolean'){
   enabled=data.enabled;tracking=data.tracking===true;stop();document.querySelectorAll('iframe').forEach(frame=>configure(frame.contentWindow));return;
  }
  const child=owner(event.source);if(!child)return;
  if(data.action==='ready'){configure(child.contentWindow);return;}
  if(!enabled||data.action!=='pointer')return;
  if(data.pressed!==true){if(child===activeSource)stop();return;}
  if(!Number.isFinite(data.x)||!Number.isFinite(data.y)||data.x<0||data.x>1||data.y<0||data.y>1)return;
  const rect=child.getBoundingClientRect();
  publish((rect.left+data.x*rect.width)/innerWidth,(rect.top+data.y*rect.height)/innerHeight,child);
 });
 const pointer=event=>{
  if(!enabled)return;
  if(!tracking&&!(event.buttons&2)){stop();return;}
  if(event.buttons&2){event.preventDefault();event.stopImmediatePropagation();}
  publish(Math.max(0,Math.min(1,event.clientX/innerWidth)),Math.max(0,Math.min(1,event.clientY/innerHeight)),window);
 };
 const mouse=event=>{if(enabled&&event.button===2){event.preventDefault();event.stopImmediatePropagation();}};
 document.addEventListener('pointerdown',pointer,true);document.addEventListener('pointermove',pointer,true);
 document.addEventListener('pointerup',event=>{if(enabled&&event.button===2){event.preventDefault();event.stopImmediatePropagation();if(!tracking)stop();}},true);
 document.addEventListener('mousedown',mouse,true);document.addEventListener('mouseup',mouse,true);
 document.addEventListener('contextmenu',event=>{if(enabled){event.preventDefault();event.stopImmediatePropagation();}},true);
 document.documentElement.addEventListener('pointerleave',()=>{if(enabled)stop();});
 document.addEventListener('pointercancel',()=>{if(enabled)stop();},true);
 addEventListener('blur',()=>{if(enabled)stop();});
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&enabled)stop();});
 const style=document.createElement('style');
 style.textContent='html[data-shuku-laser-active],html[data-shuku-laser-active] *{cursor:none!important}';
 document.documentElement.append(style);
 parent.postMessage({channel,action:'ready'},'*');
})();
