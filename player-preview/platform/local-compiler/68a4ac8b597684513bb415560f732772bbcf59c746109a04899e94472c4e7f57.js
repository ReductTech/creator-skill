/* Installed before course JS. No platform credentials or remote services. */
(function installOffline(){
 const files=globalThis.__SHUKU_OFFLINE_FILES__,aliases=globalThis.__SHUKU_OFFLINE_ALIASES__;
 const base=globalThis.__SHUKU_OFFLINE_BASE__||new URL('./',location.href).href;
 globalThis.__SHUKU_OFFLINE__=true;
 globalThis.__SHUKU_OFFLINE_BASE__=base;
 // Old published metadata can still prefer guide. Offline delivery is PPT-only,
 // including opening index.html without a query or an old guide bookmark.
 const params=new URLSearchParams(location.search);
 if(location.protocol==='file:'&&params.get('mode')!=='ppt'){
  params.set('mode','ppt');history.replaceState(null,'',location.pathname+'?'+params+location.hash);
 }
 globalThis.__SHUKU_OFFLINE_MISSING__=new Set();
 const assetKey=value=>{
  if(aliases[value])return aliases[value];
  try{const url=new URL(String(value),base);if(url.href.startsWith(base))return decodeURIComponent(url.href.slice(base.length).split(/[?#]/)[0]);}catch{}
 };
 const localAsset=value=>{const key=assetKey(value);return key&&Object.hasOwn(files,key)?files[key]:value;};
 // Embedded games create their own document and loaders. Install the same
 // frozen resource resolver before their scripts, including XHR-based engines.
 const srcdoc=Object.getOwnPropertyDescriptor(HTMLIFrameElement.prototype,'srcdoc');
 if(srcdoc?.set)Object.defineProperty(HTMLIFrameElement.prototype,'srcdoc',{...srcdoc,set(value){
  const code='globalThis.__SHUKU_OFFLINE_FILES__=parent.__SHUKU_OFFLINE_FILES__;globalThis.__SHUKU_OFFLINE_ALIASES__=parent.__SHUKU_OFFLINE_ALIASES__;globalThis.__SHUKU_OFFLINE_BASE__=parent.__SHUKU_OFFLINE_BASE__;('+installOffline.toString()+')();';
  let html=String(value).replace(/<script\b[^>]*>[\s\S]*?<\/script\s*>|<[^>]+>/gi,tag=>/^<script\b/i.test(tag)?tag:tag.replace(/\b(src|poster)\s*=\s*(['"])(.*?)\2/gi,(all,attr,q,url)=>attr+'='+q+localAsset(url)+q));
  const bootstrap='<script>'+code.replace(/<\/script/gi,'<\\/script')+'</script>';
  html=/<head\b[^>]*>/i.test(html)?html.replace(/<head\b[^>]*>/i,head=>head+bootstrap):bootstrap+html;
  srcdoc.set.call(this,html);
 }});
 const setAttribute=Element.prototype.setAttribute;
 Element.prototype.setAttribute=function(name,value){
  if(this instanceof HTMLIFrameElement&&String(name).toLowerCase()==='srcdoc'){this.srcdoc=value;return;}
  return setAttribute.call(this,name,/^(src|poster)$/i.test(name)?localAsset(value):value);
 };
 for(const [type,property] of [[HTMLImageElement,'src'],[HTMLMediaElement,'src'],[HTMLVideoElement,'poster'],[HTMLSourceElement,'src']]){
  const descriptor=Object.getOwnPropertyDescriptor(type.prototype,property);
  if(descriptor?.set)Object.defineProperty(type.prototype,property,{...descriptor,set(value){descriptor.set.call(this,localAsset(value));}});
 }
 const open=XMLHttpRequest.prototype.open;
 XMLHttpRequest.prototype.open=function(method,url,...args){return open.call(this,method,localAsset(url),...args);};
 const unavailable=()=>Object.assign(new Error('离线模式暂不支持此在线功能。'),{name:'ShukuOfflineUnavailable'});
 addEventListener('unhandledrejection',event=>{
  if(event.reason?.name==='ShukuOfflineUnavailable'||event.reason?.message==='此操作需要在术库学习页面中运行。')event.preventDefault();
 });
 globalThis.__SHUKU_OFFLINE_ASSET__=key=>{
  if(!Object.hasOwn(files,key)){
   // Match native image loading: optional prefetches may deliberately probe an
   // absent individual tile before falling back to an atlas. Let onerror run;
   // the verifier still rejects actual broken visible images.
   globalThis.__SHUKU_OFFLINE_MISSING__.add(key);
   return new URL(key,base).href;
  }
  return files[key];
 };
 // MathLive normally discovers its font directory from the module URL/stack.
 // That location no longer exists after bundling into a file:// entry.
 // Supply the frozen fonts directly before the first math-field is registered.
 // https://mathlive.io/mathlive/api/#mathfieldelementfontsdirectory
 if(globalThis.customElements){
  const define=customElements.define.bind(customElements);
  customElements.define=(name,constructor,options)=>{
   if(name==='math-field'){
    constructor.fontsDirectory=null;
    constructor.soundsDirectory=null;
    const loaded=new Set();
    for(const key of Object.keys(files).sort((a,b)=>Number(b.endsWith('.woff2'))-Number(a.endsWith('.woff2')))){
     const match=key.match(/\/(KaTeX_[^/]+)-(Regular|BoldItalic|Bold|Italic)\.(woff2?|ttf)$/);
     if(!match)continue;
     const weight=match[2].includes('Bold')?'700':'400',style=match[2].includes('Italic')?'italic':'normal';
     const id=match[1]+weight+style;if(loaded.has(id))continue;loaded.add(id);
     const font=new FontFace(match[1],'url("'+files[key]+'")',{weight,style});
     document.fonts.add(font);font.load().catch(()=>{});
    }
   }
   return define(name,constructor,options);
  };
 }
 const originalFetch=globalThis.fetch.bind(globalThis);
 // Chrome forbids file:// Worker entry points even when the containing page is
 // local. A data URL also supports module Workers from an opaque file origin;
 // a blob module Worker is rejected by Chrome in this specific origin.
 if(globalThis.Worker){
  const NativeWorker=globalThis.Worker,workers=new Map();
  globalThis.Worker=class extends NativeWorker{
   constructor(url,options){
    const resolved=new URL(String(url),base).href;
    const key=resolved.startsWith(base)?decodeURIComponent(resolved.slice(base.length).split(/[?#]/)[0]):aliases[resolved];
    if(key&&Object.hasOwn(files,key)){
     if(options?.type!=='module'&&!workers.has(key)){
      const bytes=Uint8Array.from(atob(files[key].split(',')[1]),value=>value.charCodeAt(0));
      workers.set(key,URL.createObjectURL(new Blob([bytes],{type:'text/javascript'})));
     }
     url=options?.type==='module'?files[key]:workers.get(key);
    }
    super(url,options);
   }
  };
 }
 globalThis.fetch=(input,options)=>{
  const value=input instanceof Request?input.url:String(input);
  let key=aliases[value];
  if(!key){try{const url=new URL(value,base);if(url.href.startsWith(base))key=decodeURIComponent(url.href.slice(base.length).split(/[?#]/)[0]);}catch{}}
  if(key&&Object.hasOwn(files,key))return originalFetch(files[key],options);
  if(/^(data:|blob:)/.test(value))return originalFetch(input,options);
  return Promise.reject(unavailable());
 };
})();
