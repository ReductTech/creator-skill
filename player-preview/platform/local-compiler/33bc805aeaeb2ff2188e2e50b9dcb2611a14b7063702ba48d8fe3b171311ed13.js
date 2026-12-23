(()=>{
 const params=new URLSearchParams(location.search),nonce=globalThis.__SHUKU_VISUAL_BOOT__?.nonce||params.get('nonce');
 let editing=false,model={bindings:[],patches:[]},bindings=new Map(),patches=new Map(),rendered=false,scheduled=false,selected=null;
 const states=new WeakMap(),decoded=new Map();let queue=Promise.resolve();
 let inline=null,captureController=null;
 const targetStyle=document.createElement('style');
 targetStyle.setAttribute('data-wb',''); // Editor outlines must not appear in captures.
 targetStyle.textContent='[data-shuku-focused-image]{outline:3px solid #3974b8!important;outline-offset:3px!important}[data-shuku-editable-text]{outline:1px dashed #b7773d!important;outline-offset:3px!important;cursor:text!important;pointer-events:auto!important;user-select:text!important}[data-shuku-editable-text]:hover{outline:2px solid #b7773d!important}';
 (document.head||document.documentElement).append(targetStyle);
 const send=(action,data={})=>parent.postMessage({channel:'source-demo',nonce,action,...data},'*');
 const idOf=el=>el.getAttribute('shuku-edit-id');
 const pageOf=()=>document.querySelector('[data-scene-id]')?.getAttribute('data-scene-id')||new URLSearchParams(globalThis.__SHUKU_LOCAL_SEARCH__||location.search).get('page');
 const textOf=el=>[...el.childNodes].map(node=>node.nodeName==='BR'?'\n':node.textContent).join('');
 const elements=()=>[...document.querySelectorAll('[shuku-edit-id]')];
 const byId=id=>elements().filter(el=>idOf(el)===id);
 function state(el,b){
  let entry=states.get(el);if(entry&&entry.id===b.id&&entry.kind===b.kind)return entry;
  if(b.kind==='text'){
   if(textOf(el)!==b.text||[...el.children].some(c=>c.tagName!=='BR'&&!(wb.direct&&c.matches('span[data-shuku-run]')&&!c.childElementCount)))return null;
   entry={id:b.id,kind:'text',original:b.text,last:b.text};
  }else{
   if(el.tagName!=='IMG'||el.hasAttribute('srcset')||el.closest('picture'))return null;
   entry={id:b.id,kind:'image',original:el.getAttribute('src'),originalURL:el.currentSrc||el.src,lastURL:el.src};
  }
  states.set(el,entry);return entry;
 }
 function valid(el,b){
  if(!b||byId(b.id).length!==1)return false;const entry=state(el,b);if(!entry)return false;
  return b.kind==='text'?(textOf(el)===entry.original||textOf(el)===entry.last):(el.src===entry.originalURL||el.src===entry.lastURL);
 }
 function info(el){const b=bindings.get(idOf(el)),entry=state(el,b),rect=el.getBoundingClientRect();return {id:b.id,kind:b.kind,text:textOf(el),baselineImageURL:entry?.originalURL,x:rect.x,y:rect.y,width:rect.width,height:rect.height};}
 function coverage(){const all=elements();return {marked:all.length,editable:all.filter(el=>el.getBoundingClientRect().width>0&&valid(el,bindings.get(idOf(el)))).length};}
 function report(){const root=document.getElementById('root');rendered=!document.querySelector('[data-capture-ready="false"]')&&!!(root?.childElementCount||document.querySelector('[data-ppt-canvas],.course-page-surface'));send('snapshot',{rendered,page:pageOf(),coverage:coverage()});}
 async function decode(src){if(!/^data:image\/webp;base64,/.test(src))throw Error('替换图片格式不合法');if(!decoded.has(src))decoded.set(src,new Promise((resolve,reject)=>{const img=new Image();img.onload=()=>resolve();img.onerror=()=>reject(Error('替换图片无法解码'));img.src=src;}));return decoded.get(src);}
 async function apply(candidate,required){
  const nextBindings=new Map((candidate.bindings||[]).map(b=>[b.id,b])),nextPatches=new Map((candidate.patches||[]).map(p=>[p.id,p]));
  // Decode before changing either visible content or the accepted model.
  for(const p of nextPatches.values())if(p.kind==='image')await decode(p.src);
  if(required){const matches=byId(required),b=nextBindings.get(required);if(matches.length!==1||!valid(matches[0],b)||!matches[0].getBoundingClientRect().width)throw Error('目标元素已变化、重复或不在当前画面，未应用替换');}
  for(const [id,b] of nextBindings){
   if(!patches.has(id)&&!nextPatches.has(id))continue;
   const visible=byId(id).filter(el=>el.getBoundingClientRect().width>0);
   if(visible.length&&(visible.length!==1||!valid(visible[0],b)))throw Error('已有编辑元素发生动态变化，未应用本次操作');
  }
  const liveImages=new Set([...nextPatches.values()].filter(p=>p.kind==='image').map(p=>p.src));for(const src of decoded.keys())if(!liveImages.has(src))decoded.delete(src);
  model=candidate;bindings=nextBindings;patches=nextPatches;
  reconcile();
 }
 function reconcile(){
  for(const el of elements()){
   const b=bindings.get(idOf(el));if(!valid(el,b))continue;const entry=state(el,b),patch=patches.get(b.id);
   if(b.kind==='text'){
    const desired=patch?.kind==='text'?patch.text:entry.original;
    if(textOf(el)!==desired)el.replaceChildren(document.createTextNode(desired));entry.last=desired;
   }else{
    const desired=patch?.kind==='image'?patch.src:entry.original;
    if(el.getAttribute('src')!==desired){if(desired===null)el.removeAttribute('src');else el.setAttribute('src',desired);}entry.lastURL=el.src;
   }
  }
  markTextTargets();
 }
 function markTextTargets(){
  const targets=new Set();
  if(editing)for(const el of elements()){
   const b=bindings.get(idOf(el));if(b?.kind!=='text'||!valid(el,b))continue;
   const rect=el.getBoundingClientRect(),style=getComputedStyle(el);
   if((rect.width&&rect.height&&style.display!=='none'&&style.visibility!=='hidden'&&style.opacity!=='0')||inline?.el===el)targets.add(el);
  }
  for(const el of document.querySelectorAll('[data-shuku-editable-text]'))if(!targets.has(el))el.removeAttribute('data-shuku-editable-text');
  for(const el of targets)if(!el.hasAttribute('data-shuku-editable-text'))el.setAttribute('data-shuku-editable-text','');
  refreshControls();
 }
 function schedule(){if(scheduled||wbGesture)return;scheduled=true;setTimeout(()=>{scheduled=false;if(!wbGesture){reconcile();report();}},60);}
 // The direct workbench edits one text element. Only text and these five properties cross
 // the frame boundary. The original source element and its identity stay intact.
 const runKeys=['fontWeight','fontStyle','textDecoration','color','fontSize'];
 let editToken=0;
 function appendRun(runs,text,style){
  if(!text)return;
  const last=runs.at(-1);
  if(last&&runKeys.every(key=>last.style[key]===style[key]))last.text+=text;
  else runs.push({text,style});
 }
 function readRuns(el){
  const runs=[];
  for(const node of el.childNodes){
   const style={};
   if(node.nodeName==='SPAN'&&node.hasAttribute('data-shuku-run')){
    for(const key of runKeys)if(node.style[key])style[key]=node.style[key];
   }
   // The editing surface uses literal newlines. Ignore the caret placeholder <br>
   // inserted by the browser after a trailing newline or in an empty editor.
   appendRun(runs,node.nodeName==='BR'?(el.isContentEditable?'':'\n'):node.textContent,style);
  }
  return runs;
 }
 function renderRuns(el,runs){
  el.replaceChildren();
  for(const run of runs){
   const node=document.createTextNode(run.text);
   if(!Object.keys(run.style).length){el.append(node);continue;}
   const span=document.createElement('span');
   span.setAttribute('data-shuku-run','');
   if(run.style.textDecoration==='none')span.style.display='inline-block';
   for(const key of runKeys)if(run.style[key])span.style[key]=run.style[key];
   span.append(node);el.append(span);
  }
 }
 function captureRange(){
  if(!inline?.rich||!document.hasFocus())return;
  const {input}=inline,selection=getSelection();
  if(!selection.rangeCount||!input.contains(selection.anchorNode)||!input.contains(selection.focusNode))return;
  const r=selection.getRangeAt(0),prefix=document.createRange();
  prefix.selectNodeContents(input);prefix.setEnd(r.startContainer,r.startOffset);
  const start=prefix.toString().length,end=start+r.toString().length;
  inline.range=start<end?{start,end}:null;
  wbRectSoon();
 }
 document.addEventListener('selectionchange',captureRange);
 function selectedTextStyle(){
  if(!inline?.range)return;
  const {input,range:{start,end},token}=inline,style={};
  const base=getComputedStyle(input);
  let i=0;
  for(const {text,style:own} of readRuns(input)){
   const from=i;i+=text.length;
   if(i<=start||from>=end)continue;
   for(const key of runKeys){
    const prop=key==='textDecoration'?'textDecorationLine':key,value=own[key]||base[prop];
    if(!(prop in style))style[prop]=value;
    else if(value!==style[prop])style[prop]='';
   }
  }
  return {start,end,token,style};
 }
 function formatSelection(d){
  if(!editing||!wb.direct||wb.mode!=='select'||!inline?.range||inline.id!==d.id||inline.token!==d.token)return;
  const {input,range:{start,end}}=inline;
  if(d.start!==start||d.end!==end)return;
  const runs=[],base=getComputedStyle(input);
  let offset=0;
  for(const {text,style} of readRuns(input)){
   const left=Math.max(0,start-offset),right=Math.min(text.length,end-offset);
   offset+=text.length;
   if(left>=right){appendRun(runs,text,style);continue;}
   const next={...style};
   for(const key of runKeys)if(typeof d.style?.[key]==='string'){
    const normal=base[key==='textDecoration'?'textDecorationLine':key];
    if(d.style[key]===normal)delete next[key];else next[key]=d.style[key];
   }
   appendRun(runs,text.slice(0,left),style);
   appendRun(runs,text.slice(left,right),next);
   appendRun(runs,text.slice(right),style);
  }
  renderRuns(input,runs);
  // Rebuild the selection after splitting/merging spans. Never steal focus from
  // a size or colour field in the host while the user is typing there.
  if(document.hasFocus()&&document.activeElement===input){
   const range=document.createRange();
   let at=0;
   for(const child of input.childNodes){
    const node=child.firstChild||child,len=node.length;
    if(start>=at&&start<at+len)range.setStart(node,start-at);
    if(end>at&&end<=at+len)range.setEnd(node,end-at);
    at+=len;
   }
   const selection=getSelection();selection.removeAllRanges();selection.addRange(range);
  }
  inline.formatted=true;
  inlineChanged();wbRectSoon();
 }
 // Browsers paste lines as sibling divs but Range.toString() omits block
 // boundaries. Keep the editor, selection offsets and saved text on the same LF representation.
 function normalizeLines(input){
  const lines=input.querySelectorAll('div,p');
  if(!lines.length)return;
  const selection=getSelection(),caret=document.createTextNode('');
  if(selection.rangeCount&&input.contains(selection.focusNode)){
   const pos=selection.getRangeAt(0).cloneRange();pos.collapse(false);pos.insertNode(caret);
  }
  for(const line of lines){
   if(line.lastElementChild?.tagName==='BR')line.lastElementChild.remove();
   if(line.previousSibling)line.before('\n');
   line.replaceWith(...line.childNodes);
  }
  if(caret.isConnected){selection.collapse(caret,0);caret.remove();}
 }
 function inlineChanged(event){
  const {id,input,before,rich,formatted}=inline;
  if(rich&&event&&!event.isComposing)normalizeLines(input);
  const text=rich?input.textContent:input.value;
  send('wb-interacting',{active:true});send('inline-editing',{active:true,dirty:formatted||text!==before});
  send('wb-live',{id,text});
 }
 function finishInline(cancel=false){
  if(!inline)return;
  const {el,input,id,before,visibility,rich,formatted,styled,pageId}=inline;inline=null;
  const text=rich?input.textContent:input.value;
  const runs=rich&&(formatted||styled||text.includes('\n'))?readRuns(input):undefined;
  input.remove();el.style.visibility=visibility;
  if(!cancel&&(text!==before||formatted&&JSON.stringify(runs)!==JSON.stringify(readRuns(el)))){
   send('inline-change',{id,text,before,runs,pageId});
   if(runs){
    renderRuns(el,runs);
    const entry=states.get(el);if(entry)entry.last=entry.original=text;
   }
  }
  send('wb-live',{id,text:cancel?before:text});
  send('inline-editing',{active:false});send('wb-interacting',{active:false});
  wbSel();
 }
 function beginInline(el,event){
  if(inline?.el===el)return;
  finishInline();
  const b=bindings.get(idOf(el));if(b?.kind!=='text'||!valid(el,b))return;
  const rich=wb.direct,rect=el.getBoundingClientRect(),style=getComputedStyle(el),input=document.createElement(rich?'div':'textarea');
  const before=textOf(el);
  if(rich){
   input.contentEditable='plaintext-only';input.setAttribute('role','textbox');input.setAttribute('aria-multiline','true');
   renderRuns(input,readRuns(el));
  }else input.value=before;
  input.setAttribute('aria-label','直接编辑文字');input.setAttribute('data-shuku-inline-editor','');
  input.style.cssText='position:fixed;box-sizing:border-box;margin:0;resize:none;z-index:2147483647;border:0;border-radius:0;outline:2px solid #b7773d;outline-offset:3px;background:transparent;overflow:hidden;';
  for(const key of ['fontFamily','fontSize','fontWeight','fontStyle','lineHeight','letterSpacing','textAlign','textTransform','color','paddingTop','paddingRight','paddingBottom','paddingLeft','wordSpacing','whiteSpace','textDecorationLine'])input.style[key]=style[key];
  Object.assign(input.style,{left:rect.left+'px',top:rect.top+'px',width:(rect.width+8)+'px',[rich?'minHeight':'height']:Math.max(rect.height,parseFloat(style.lineHeight)||parseFloat(style.fontSize)*1.2)+'px'});
  if(rich){
   Object.assign(input.style,{whiteSpace:'pre-wrap',overflowWrap:'anywhere'});
   // A left-anchored, auto-sized caption can grow when the selection gets larger.
   // Preserve that behaviour in the overlay without widening fixed-width text boxes.
   const css=style.position==='absolute'&&el.computedStyleMap?.();
   if(css&&String(css.get('width'))==='auto'&&String(css.get('right'))==='auto'&&String(css.get('left'))!=='auto'){
    const available=(el.offsetParent?.clientWidth||innerWidth)-el.offsetLeft;
    Object.assign(input.style,{minWidth:input.style.width,width:'auto',maxWidth:style.maxWidth==='none'?available+'px':style.maxWidth});
   }
  }
  inline={el,input,id:b.id,before,visibility:el.style.visibility,rich,styled:!!el.querySelector('[data-shuku-run]'),formatted:false,token:++editToken,pageId:model.canvas?.pageId};
  el.style.visibility='hidden';document.body.append(input);
  input.addEventListener('input',inlineChanged);
  // The host closes a rich edit when clicking outside the toolbar. A blur
  // alone can also mean the user is editing the colour or size field.
  if(!rich)input.addEventListener('blur',()=>finishInline());
  input.addEventListener('keydown',e=>{e.stopPropagation();if(e.key==='Escape'&&!e.isComposing){e.preventDefault();finishInline(true);}else if(e.key==='Enter'&&(e.ctrlKey||e.metaKey)&&!e.isComposing){e.preventDefault();finishInline();}});
  input.focus();
  if(rich){getSelection().selectAllChildren(input);captureRange();}else input.select();
  send('inline-editing',{active:true,dirty:false});send('wb-interacting',{active:true});
 }
 // Editing controls are transient DOM only. Completed gestures are committed to source by the parent.
 const controls=document.createElement('div');controls.className='source-canvas-selection';controls.setAttribute('data-shuku-canvas-controls','');
 let gesture=null,pendingCanvas=null,suppressClick=false;
 // The Claude-style workbench (wb-mode direct) draws its own selection and gestures: keep these controls out of its way.
 const canvasEnabled=()=>!document.documentElement.hasAttribute('data-wb-direct')&&editing&&model.canvas&&Number.isInteger(model.canvas.revision)&&typeof model.canvas.pageId==='string'&&!pendingCanvas;
 const editableElement=el=>!!el&&valid(el,bindings.get(idOf(el)))&&bindings.get(idOf(el)).canvasEditable===true;
 function setControlStyle(key,value){if(controls.style[key]!==value)controls.style[key]=value;}
 function refreshControls(){
  const ready=canvasEnabled()?'true':'false',revision=model.canvas?String(model.canvas.revision):'';
  if(document.documentElement.getAttribute('data-shuku-canvas-ready')!==ready)document.documentElement.setAttribute('data-shuku-canvas-ready',ready);
  if(document.documentElement.getAttribute('data-shuku-canvas-revision')!==revision)document.documentElement.setAttribute('data-shuku-canvas-revision',revision);
  const show=canvasEnabled()&&editableElement(selected)&&selected.isConnected;
  setControlStyle('display',show?'block':'none');if(!show)return;
  if(!controls.isConnected)(document.body||document.documentElement).append(controls);
  const r=selected.getBoundingClientRect();
  for(const [key,value] of Object.entries({left:Math.round(r.left*1000)/1000+'px',top:Math.round(r.top*1000)/1000+'px',width:Math.round(r.width*1000)/1000+'px',height:Math.round(r.height*1000)/1000+'px'}))setControlStyle(key,value);
  const top=r.top<34?'4px':'-30px';if(toolbar.style.top!==top)toolbar.style.top=top;
 }
 function choose(el){
  if(inline&&inline.el!==el)finishInline();selected=el;
  elements().forEach(item=>item.removeAttribute('data-shuku-focused-image'));
  if(el){if(bindings.get(idOf(el))?.kind==='image')el.setAttribute('data-shuku-focused-image','');send('selected',{selection:{...info(el),canvasEditable:editableElement(el)}});}else send('selected',{selection:null});
  refreshControls();
 }
 function restoreStyle(el,value){if(value===null)el.removeAttribute('style');else el.setAttribute('style',value);}
 function cancelGesture(){if(!gesture)return;restoreStyle(gesture.el,gesture.style);gesture=null;refreshControls();}
 function scalar(value,percentBase=1){return value?.endsWith('%')?parseFloat(value)*percentBase/100:parseFloat(value);}
 function basis(el){
  let px=1,py=1;
  for(let node=el;node;node=node.parentElement){
   const style=getComputedStyle(node),m=new DOMMatrixReadOnly(style.transform==='none'?undefined:style.transform);
   if(!m.is2D||Math.abs(m.b)>.0001||Math.abs(m.c)>.0001||m.a<=0||m.d<=0||style.rotate!=='none'&&parseFloat(style.rotate)!==0||node.getAnimations().some(animation=>animation.playState==='running'))throw Error('unsupported geometry');
   if(node!==el){const scale=style.scale==='none'?[1,1]:style.scale.split(/\s+/).map(v=>scalar(v));px*=m.a*scale[0];py*=m.d*(scale[1]??scale[0]);}
  }
  const style=getComputedStyle(el),scale=style.scale==='none'?[1,1]:style.scale.split(/\s+/).map(v=>scalar(v)),translate=style.translate==='none'?['0','0']:style.translate.split(/\s+/);
  const value={px,py,sx:scale[0],sy:scale[1]??scale[0],tx:scalar(translate[0],el.offsetWidth),ty:scalar(translate[1]||'0',el.offsetHeight)};
  if(!Object.values(value).every(Number.isFinite)||px<=0||py<=0||value.sx<=0||value.sy<=0)throw Error('unsupported geometry');return value;
 }
 function startGesture(event,handle='move',el=selected){
  if(event.button!==0||!canvasEnabled()||!editableElement(el))return;
  if(inline){const dirty=inline.input.value!==inline.before;finishInline();if(dirty)return;}
  let base;try{base=basis(el);}catch{send('canvas-notice');return;}
  choose(el);const rect=el.getBoundingClientRect();if(rect.width<1||rect.height<1)return;
  const css=getComputedStyle(el),font=parseFloat(css.fontSize),line=parseFloat(css.lineHeight);
  const text=bindings.get(idOf(el)).kind==='text'?{font,line:line>0?line/font:1.2,inline:css.display==='inline',width:rect.width/base.px,height:rect.height/base.py}:null;
  gesture={el,handle,base,text,rect:{x:rect.x,y:rect.y,width:rect.width,height:rect.height},startX:event.clientX,startY:event.clientY,style:el.getAttribute('style'),context:{...model.canvas},moved:false,command:null};
  try{event.target.setPointerCapture(event.pointerId);}catch{/* Window listeners still receive events inside the canvas. */}
  if(handle!=='move'||event.target.closest('[data-shuku-canvas-controls]'))event.preventDefault();
 }
 function previewGesture(event){
  const g=gesture;if(!g)return;
  if(!canvasEnabled()||model.canvas.revision!==g.context.revision||model.canvas.pageId!==g.context.pageId||!editableElement(g.el)){cancelGesture();return;}
  const dx=event.clientX-g.startX,dy=event.clientY-g.startY;if(!g.moved&&Math.hypot(dx,dy)<3)return;
  g.moved=true;event.preventDefault();
  const r=g.rect,h=g.handle;let x=r.x,y=r.y,w=r.width,height=r.height;
  if(h==='move'){x+=dx;y+=dy;}else{
   if(h.includes('e'))w+=dx;if(h.includes('w'))w-=dx;if(h.includes('s'))height+=dy;if(h.includes('n'))height-=dy;
   if(bindings.get(idOf(g.el)).kind==='image'&&h.length===2&&!event.shiftKey){let ratio=Math.abs(dx/r.width)>Math.abs(dy/r.height)?w/r.width:height/r.height;ratio=Math.max(12/r.width,12/r.height,.02/g.base.sx,.02/g.base.sy,Math.min(ratio,(innerWidth-2)/r.width,(innerHeight-2)/r.height,50/g.base.sx,50/g.base.sy));w=r.width*ratio;height=r.height*ratio;}
   w=Math.max(12,Math.min(w,innerWidth-2,r.width*50/g.base.sx));height=Math.max(12,Math.min(height,innerHeight-2,r.height*50/g.base.sy));
   if(h.includes('w'))x=r.x+r.width-w;if(h.includes('n'))y=r.y+r.height-height;
  }
  x=Math.max(1,Math.min(innerWidth-w-1,x));y=Math.max(1,Math.min(innerHeight-height-1,y));
  const sx=Math.max(.02,g.base.sx*w/r.width),sy=Math.max(.02,g.base.sy*height/r.height);
  let textSize;
  if(g.text&&h!=='move'){
   const width=w/g.base.px,heightValue=height/g.base.py;
   // Resize the layout box and reflow real text. Never stretch glyphs with X/Y scales.
   Object.assign(g.el.style,{boxSizing:'border-box',width:width+'px',height:heightValue+'px',minWidth:'0',minHeight:'0',maxWidth:'none',maxHeight:'none',scale:'none',transformOrigin:'0 0'});
   if(getComputedStyle(g.el).display==='inline')g.el.style.display='inline-block';
   // Side handles trim whitespace/reflow first; corners intentionally scale the text box.
   const fontRatio=h.length===1?1:Math.min(width/g.text.width,heightValue/g.text.height);
   let low=.5,high=Math.min(2048,g.text.font*fontRatio);
   const fits=size=>{g.el.style.fontSize=size+'px';g.el.style.lineHeight=String(g.text.line);const range=document.createRange();range.selectNodeContents(g.el);const box=g.el.getBoundingClientRect();return g.el.scrollWidth<=g.el.clientWidth+1&&g.el.scrollHeight<=g.el.clientHeight+1&&[...range.getClientRects()].every(r=>r.width<=box.width+1&&r.bottom<=box.bottom+1);};
   high=Math.max(low,high);
   if(fits(high))low=high;else for(let i=0;i<12;i++){const middle=(low+high)/2;if(fits(middle))low=middle;else high=middle;}
   fits(low);textSize={width,height:heightValue,fontSize:low,lineHeight:g.text.line,inline:g.text.inline};
   g.el.style.translate=g.base.tx+'px '+g.base.ty+'px';
  }else{g.el.style.transformOrigin='0 0';g.el.style.scale=sx+' '+sy;g.el.style.translate=g.base.tx+'px '+g.base.ty+'px';}
  const actual=g.el.getBoundingClientRect(),tx=g.base.tx+(x-actual.x)/g.base.px,ty=g.base.ty+(y-actual.y)/g.base.py;
  g.el.style.translate=tx+'px '+ty+'px';g.command=textSize?{type:'resize-text',id:idOf(g.el),translateX:tx,translateY:ty,...textSize}:g.text?{type:'move',id:idOf(g.el),translateX:tx,translateY:ty}:{type:'transform',id:idOf(g.el),translateX:tx,translateY:ty,scaleX:sx,scaleY:sy};refreshControls();
 }
 function submitCanvas(command,el,style,context){
  const requestId=crypto.randomUUID();pendingCanvas={requestId,el,style};refreshControls();send('canvas-command',{requestId,...context,command});
 }
 function endGesture(){
  const g=gesture;if(!g)return;gesture=null;
  if(!g.moved||!g.command){refreshControls();return;}
  suppressClick=true;setTimeout(()=>{suppressClick=false;},100);
  const r=g.el.getBoundingClientRect();
  if(Math.abs(r.x-g.rect.x)<.1&&Math.abs(r.y-g.rect.y)<.1&&Math.abs(r.width-g.rect.width)<.1&&Math.abs(r.height-g.rect.height)<.1){restoreStyle(g.el,g.style);refreshControls();return;}
  submitCanvas(g.command,g.el,g.style,g.context);
 }
 function deleteCanvas(){
  if(!canvasEnabled()||!editableElement(selected))return;
  const el=selected,context={...model.canvas};finishInline(true);const style=el.getAttribute('style');el.style.visibility='hidden';submitCanvas({type:'delete',id:idOf(el)},el,style,context);
 }
 const toolbar=document.createElement('div');toolbar.className='source-canvas-actions';
 const move=document.createElement('button');move.type='button';move.textContent='移动';move.setAttribute('aria-label','移动所选元素');move.style.cursor='move';move.addEventListener('pointerdown',e=>{e.stopPropagation();startGesture(e);});
 const remove=document.createElement('button');remove.type='button';remove.textContent='删除';remove.setAttribute('aria-label','删除所选元素');remove.addEventListener('pointerdown',e=>e.preventDefault());remove.addEventListener('click',e=>{e.stopPropagation();deleteCanvas();});
 toolbar.append(move,remove);controls.append(toolbar);
 for(const handle of ['nw','n','ne','e','se','s','sw','w']){
  const button=document.createElement('button');button.type='button';button.className='source-canvas-handle';button.setAttribute('data-resize-handle',handle);button.setAttribute('aria-label','缩放 '+handle);button.style.cursor=handle+'-resize';
  Object.assign(button.style,{left:handle.includes('w')?'0':handle.includes('e')?'100%':'50%',top:handle.includes('n')?'0':handle.includes('s')?'100%':'50%'});
  button.addEventListener('pointerdown',e=>{e.stopPropagation();startGesture(e,handle);});controls.append(button);
 }
 targetStyle.textContent+=' .source-canvas-selection{display:none;position:fixed;border:2px solid #3974b8;box-sizing:border-box;z-index:2147483647;pointer-events:none}.source-canvas-actions{position:absolute;left:0;display:flex;gap:3px;pointer-events:auto;white-space:nowrap}.source-canvas-actions button{font:13px sans-serif;background:#3974b8;color:white;border:0;border-radius:3px;padding:3px 8px;cursor:pointer}.source-canvas-handle{position:absolute;width:12px;height:12px;padding:0;border:2px solid #3974b8;background:white;transform:translate(-50%,-50%);pointer-events:auto;border-radius:2px}.source-canvas-handle:hover{background:#dbeafe}';
 document.addEventListener('pointerdown',event=>{
  if(!canvasEnabled()||event.target.closest?.('[data-shuku-inline-editor],[data-shuku-canvas-controls]'))return;
  let el=event.target.closest?.('[shuku-edit-id]');while(el&&!valid(el,bindings.get(idOf(el))))el=el.parentElement?.closest('[shuku-edit-id]');
  if(el)startGesture(event,'move',el);else choose(null);
 },true);
 addEventListener('pointermove',previewGesture,{passive:false});addEventListener('pointerup',endGesture);addEventListener('pointercancel',cancelGesture);
 document.addEventListener('dragstart',event=>{if(canvasEnabled()||(wb.direct&&wb.mode==='select'&&!event.target.closest?.('[data-shuku-inline-editor]')))event.preventDefault();},true);
 addEventListener('keydown',event=>{
  if(!canvasEnabled()||inline||event.isComposing||event.target.closest?.('input,textarea,select,[contenteditable="true"]'))return;
  if(event.key==='Escape'){event.preventDefault();if(gesture)cancelGesture();else choose(null);}
  else if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='z'){event.preventDefault();cancelGesture();send('canvas-history',{direction:event.shiftKey?'redo':'undo'});}
  else if((event.ctrlKey||event.metaKey)&&event.key.toLowerCase()==='y'){event.preventDefault();send('canvas-history',{direction:'redo'});}
  else if(event.key==='Delete'||event.key==='Backspace'){event.preventDefault();deleteCanvas();}
 });
 function reportError(message,source='',line=0,column=0,stack=''){
  // An extension can inject scripts into this frame. Its failure is not a
  // course failure. Keep the browser's original console error untouched.
  const firstFrame=stack.split('\n').find(value=>/^\s*at\s/.test(value)||/^[^@]*@\w[\w-]*:\/\//.test(value))||'';
  const extensionSource=/^(?:chrome|moz|safari-web)-extension:\/\//i.test(source.trim())||/\b(?:chrome|moz|safari-web)-extension:\/\//i.test(firstFrame);
  // Some injected scripts expose only a basename in ErrorEvent.filename.
  // Match this reported sniffer narrowly, never all SecurityErrors.
  const snifferFile=/(?:^|[\/\s(])(?:get-video-src|video-src-sniff)\.js(?=[:?#)\s]|$)/;
  const knownVideoSniffer=(snifferFile.test(source)||snifferFile.test(firstFrame))&&
   /\b(?:getVideoObj|GetVideoSrc\.(?:scan|getVideoUrls))\b/.test(stack)&&
   /SecurityError|Blocked a frame.*cross-origin frame/.test(message);
  if(extensionSource||knownVideoSniffer){
   console.warn('[源码预览] 浏览器注入脚本报错，未归类为演示故障。',{message,source,line,column,stack});
   return;
  }
  send('error',{message,source,line,column,stack});
 }
 addEventListener('error',e=>reportError(e.message||'资源加载失败',e.filename||'',e.lineno||0,e.colno||0,String(e.error?.stack||'')));
 addEventListener('unhandledrejection',e=>reportError(String(e.reason?.message||e.reason),'',0,0,String(e.reason?.stack||'')));


 addEventListener('message',e=>{
  const d=e.data;if(e.source!==parent||d?.channel!=='source-demo'||d.nonce!==nonce)return;
  if(d.action==='canvas-result'){
   if(pendingCanvas?.requestId!==d.requestId)return;
   if(!d.ok)restoreStyle(pendingCanvas.el,pendingCanvas.style);pendingCanvas=null;refreshControls();return;
  }
  if(d.action==='flush-inline'){finishInline();send('inline-flushed',{requestId:d.requestId});return;}
  if(d.action==='select-image'){
   if(!editing)return;const matches=byId(d.id),el=matches.length===1?matches[0]:null,b=bindings.get(d.id);
   if(!el||b?.kind!=='image'||!valid(el,b))return;
   choose(el);el.scrollIntoView({block:'nearest',inline:'nearest'});return;
  }
  if(d.action==='inspect'){send('inspect-result',{requestId:d.requestId,items:elements().filter(el=>el.getBoundingClientRect().width>0&&valid(el,bindings.get(idOf(el)))).map(info)});return;}
  if(d.action==='configure'||d.action==='apply'){
   queue=queue.catch(()=>{}).then(async()=>{
    try{await apply(d.model||{bindings:[],patches:[]},d.required);editing=!!d.editing;markTextTargets();if(wb.direct)wbSel();send('model-applied',{requestId:d.requestId,ok:true});report();}
    catch(error){send('model-applied',{requestId:d.requestId,ok:false,message:error.message});}
   });
  }
 });
 document.addEventListener('click',e=>{
  if(!editing||e.target.closest?.('[data-shuku-canvas-controls],[data-shuku-inline-editor]'))return;let el=e.target.closest?.('[shuku-edit-id]');
  // A marked <br> or other non-editable child must not swallow its editable text parent.
  while(el&&!valid(el,bindings.get(idOf(el))))el=el.parentElement?.closest('[shuku-edit-id]');
  if(!el)return;const b=bindings.get(idOf(el));
  if(!valid(el,b)){if(b)send('unsupported',{message:'此元素重复渲染或内容已变化，暂不支持替换'});return;}
  e.preventDefault();e.stopImmediatePropagation();if(suppressClick)return;choose(el);
  if(b.kind==='text'&&e.detail>=2)beginInline(el,e);
 },true);
 // Reapply temporary feedback only while a node still matches its baseline or last accepted edit.
 // Unexpected dynamic values remain untouched. No React internals, wrappers or source markers are injected.
 new MutationObserver(schedule).observe(document.documentElement,{subtree:true,childList:true,characterData:true,attributes:true,attributeFilter:['src','shuku-edit-id','style','class','hidden']});
 addEventListener('load',schedule,true);addEventListener('resize',()=>{schedule();refreshControls();});document.addEventListener('scroll',()=>{refreshControls();if(selected?.isConnected&&valid(selected,bindings.get(idOf(selected)))){const r=selected.getBoundingClientRect();send('selection-position',{selection:{id:idOf(selected),x:r.x,y:r.y,width:r.width,height:r.height}});}},true);
 // ---- Workbench protocol (Claude-style editor): element picking, live style preview, comment pins.
 // Additive: hosts that never send wb-* messages see the original behaviour.
 const wb={mode:'off',selected:null,selEl:null,multi:[],flash:null,pins:[],styles:new Map(),direct:false,suppress:false};
 const wbStyle=document.createElement('style');
 wbStyle.textContent='[data-wb-hover]{outline:1.5px solid rgba(47,124,246,.6)!important;outline-offset:1px!important}[data-wb-selected]{outline:2px solid #2f7cf6!important;outline-offset:2px!important}[data-wb-anchor]{outline:2px dashed #e07a1f!important;outline-offset:3px!important}[data-wb-flash]{outline:3px solid #e07a1f!important;outline-offset:4px!important;transition:outline-offset .3s}#wb-pins{position:fixed;inset:0;pointer-events:none;z-index:2147483646}#wb-pins button{position:fixed;pointer-events:auto;min-width:64px;height:64px;padding:0 14px;border-radius:32px 32px 32px 6px;border:4px solid #fff;background:#e07a1f;color:#fff;font:800 30px/1 Inter,sans-serif;box-shadow:0 6px 16px rgba(0,0,0,.3);cursor:pointer}#wb-pins button[data-status="resolved"]{background:#9a948c;opacity:.75}#wb-pins button[data-active]{background:#2f7cf6}html[data-wb-mode="comment"],html[data-wb-mode="comment"] *{cursor:crosshair!important}';
 // Direct manipulation (opt-in, wb-mode {direct:true}): a muted selection box with resize handles drawn
 // above the page, drag to move, handles to resize, double-click to edit text. Sizes follow the host zoom (--wb-k).
 const WB_SEL='#4f6d9a',k=v=>'calc('+v+'px*var(--wb-k,1))';
 wbStyle.textContent+='[data-wb-hidden]{display:none!important}';
wbStyle.textContent+='html[data-wb-direct] [data-wb-selected]{outline:none!important}html[data-wb-direct] [data-wb-hover]{outline:'+k(1.5)+' solid rgba(79,109,154,.55)!important}'
  +'#wb-sel{position:fixed;pointer-events:none;z-index:2147483646;border:'+k(1.5)+' solid '+WB_SEL+';display:none;box-sizing:border-box}'
  +'#wb-sel[data-editing="1"]{border-style:dashed}#wb-sel[data-editing="1"]>i{display:none}'
  +'#wb-guides{position:fixed;inset:0;pointer-events:none;z-index:2147483645}#wb-guides i{position:fixed;pointer-events:none}'
  +'#wb-guides i[data-axis=x]{top:0;bottom:0;width:0;border-left:1px dashed #e05a47}'
  +'#wb-guides i[data-axis=y]{left:0;right:0;height:0;border-top:1px dashed #e05a47}'
  +'#wb-sel>i{position:absolute;width:'+k(10)+';height:'+k(10)+';background:#fff;border:'+k(2)+' solid '+WB_SEL+';border-radius:'+k(2)+';box-sizing:border-box;pointer-events:auto}'
  +'#wb-sel>i[data-h=nw]{left:'+k(-6)+';top:'+k(-6)+';cursor:nwse-resize}#wb-sel>i[data-h=n]{left:calc(50% - '+k(5)+');top:'+k(-6)+';cursor:ns-resize}#wb-sel>i[data-h=ne]{right:'+k(-6)+';top:'+k(-6)+';cursor:nesw-resize}'
  +'#wb-sel>i[data-h=e]{right:'+k(-6)+';top:calc(50% - '+k(5)+');cursor:ew-resize}#wb-sel>i[data-h=se]{right:'+k(-6)+';bottom:'+k(-6)+';cursor:nwse-resize}#wb-sel>i[data-h=s]{left:calc(50% - '+k(5)+');bottom:'+k(-6)+';cursor:ns-resize}'
  +'#wb-sel>i[data-h=sw]{left:'+k(-6)+';bottom:'+k(-6)+';cursor:nesw-resize}#wb-sel>i[data-h=w]{left:'+k(-6)+';top:calc(50% - '+k(5)+');cursor:ew-resize}'
  +'html[data-wb-gesture],html[data-wb-gesture] *{user-select:none!important}'
  +'html[data-wb-pan="1"],html[data-wb-pan="1"] body{cursor:grab!important}'
  +'html[data-wb-pan="grabbing"],html[data-wb-pan="grabbing"] *{cursor:grabbing!important;user-select:none!important}';
 wbStyle.textContent+='html[data-wb-direct] [data-shuku-editable-text],html[data-wb-direct] [data-shuku-editable-text]:hover{outline:none!important;cursor:default!important;user-select:none!important}html[data-wb-direct] [data-shuku-inline-editor]{cursor:text!important;user-select:text!important}html[data-wb-direct] [data-wb-hover]:not([data-wb-selected]){outline:1.5px solid rgba(79,109,154,.55)!important}html[data-wb-direct] [data-wb-multi]{outline:2px solid '+WB_SEL+'!important;outline-offset:1px!important}html[data-wb-direct] img,html[data-wb-direct] a{-webkit-user-drag:none!important;user-drag:none!important}html[data-wb-direct] [class^="pdfp-"]>.c,html[data-wb-direct] [class*=" pdfp-"]>.c,html[data-wb-pasteboard] #root,html[data-wb-pasteboard] #root>div,html[data-wb-pasteboard] [data-wb-unclip="1"],html[data-wb-pasteboard] [class^="pdfp-"],html[data-wb-pasteboard] [class*=" pdfp-"]{overflow:visible!important}';
 wbStyle.setAttribute('data-wb','');
 (document.head||document.documentElement).append(wbStyle);
 const wbText=el=>(el.innerText||el.textContent||'').replace(/\s+/g,' ').trim();
 const wbPath=el=>{const root=document.getElementById('root');const path=[];for(let node=el;node&&node!==root&&node.parentElement;node=node.parentElement)path.unshift([...node.parentElement.children].indexOf(node));return path;};
 const wbAt=path=>{let node=document.getElementById('root');for(const i of path||[]){node=node?.children[i];if(!node)return null;}return node;};
 const wbKind=el=>{const tag=el.tagName.toLowerCase();if(tag==='img')return 'image';if(tag==='svg'||el.closest('svg'))return 'icon';const b=bindings.get(idOf(el)||'');if(b?.kind==='text')return 'text';if(!el.children.length||[...el.children].every(c=>c.tagName==='BR'))return wbText(el)?'text':'shape';return 'group';};
 const WB_PROPS=['display','flexDirection','flexWrap','alignItems','justifyContent','gap','paddingTop','paddingRight','paddingBottom','paddingLeft','marginTop','marginRight','marginBottom','marginLeft','width','height','backgroundColor','backgroundImage','opacity','borderTopLeftRadius','borderTopStyle','borderTopColor','borderTopWidth','borderRightWidth','borderBottomWidth','borderLeftWidth','boxShadow','filter','fontFamily','fontSize','fontWeight','color','textAlign','lineHeight','letterSpacing','fontStyle','textDecorationLine','textTransform','textShadow','transform','mixBlendMode','objectFit','objectPosition','flexGrow','flexShrink','flexBasis','aspectRatio','position','gridTemplateColumns','listStyleType','listStylePosition','zIndex','textDecorationStyle'];
 function wbInfo(el){
  const cs=getComputedStyle(el),style={};for(const k of WB_PROPS)style[k]=cs[k];
  const own={};for(let i=0;i<el.style.length;i++){const k=el.style[i];own[k.replace(/-([a-z])/g,(_,c)=>c.toUpperCase())]=el.style.getPropertyValue(k);}
  const r=el.getBoundingClientRect(),chain=[];
  for(let node=el.parentElement;node&&node!==document.body;node=node.parentElement){const id=idOf(node);if(id)chain.unshift({id,tag:node.tagName.toLowerCase(),text:wbText(node).slice(0,24)});}
  const parent=el.parentElement?getComputedStyle(el.parentElement):null;
  return {id:idOf(el),tag:el.tagName.toLowerCase(),kind:wbKind(el),text:wbText(el).slice(0,400),className:typeof el.className==='string'?el.className:'',alt:el.getAttribute('alt')||'',src:el.tagName==='IMG'?(el.currentSrc||el.src).slice(0,200000):undefined,
   rect:{x:r.x,y:r.y,width:r.width,height:r.height},style,inline:own,chain,path:wbPath(el),parentLayout:parent?{display:parent.display,direction:parent.flexDirection}:null,
   editableText:bindings.get(idOf(el)||'')?.kind==='text',editableImage:bindings.get(idOf(el)||'')?.kind==='image',viewport:{width:innerWidth,height:innerHeight},
   link:el.parentElement?.matches('a[data-wb-link]')?el.parentElement.getAttribute('href'):null};
 }
 function wbMark(attr,el){for(const node of document.querySelectorAll('['+attr+']'))if(node!==el)node.removeAttribute(attr);if(el&&!el.hasAttribute(attr))el.setAttribute(attr,'');}
 const wbFind=id=>id?byId(id).find(el=>el.getBoundingClientRect().width>0)||byId(id)[0]||null:null;
 function wbPins(){
  let host=document.getElementById('wb-pins');if(!host){host=document.createElement('div');host.id='wb-pins';document.body.append(host);}
  // translate() percentages use the pin's own size, including multi-digit numbers.
  const shift=(at,limit,preferred)=>`clamp(${-at}px,${preferred},calc(${limit-at}px - 100%))`;
  host.replaceChildren(...wb.pins.map(pin=>{
   const anchor=wbFind(pin.id),r=anchor?.getBoundingClientRect();
   const x=r&&r.width?r.x+r.width*pin.fx:pin.fx*innerWidth,y=r&&r.width?r.y+r.height*pin.fy:pin.fy*innerHeight;
   const b=document.createElement('button');b.type='button';b.textContent=String(pin.number);b.dataset.status=pin.status;if(pin.active)b.dataset.active='';
   b.style.left=x+'px';b.style.top=y+'px';b.title=pin.text||'';
   // A 64px pin needs room above the point. Flip it below near the top edge
   // so it stays visible without covering the spot the user clicked.
   const below=y<68;
   if(below)b.style.borderRadius='6px 32px 32px 32px';
   b.style.transform=`translate(${shift(x,innerWidth,'-4px')},${shift(y,innerHeight,below?'4px':'calc(-100% - 4px)')})`;
   b.addEventListener('click',e=>{e.preventDefault();e.stopPropagation();send('wb-pin',{commentId:pin.commentId});});
   return b;
  }));
 }
 const wbCurrent=()=>wb.selEl?.isConnected?wb.selEl:wbFind(wb.selected);
 // Pointer selection uses the frontmost painted target, never an enclosing slide.
 function wbTarget(el){
  const r=el.getBoundingClientRect(),rr=document.getElementById('root')?.getBoundingClientRect(),rw=rr?.width||innerWidth,rh=rr?.height||innerHeight;
  if(el===document.getElementById('root')||el===document.body||el.classList?.contains('course-page-surface'))return null;
  if(el.classList?.contains('c')&&el.parentElement?.closest('[class^="pdfp-"],[class*=" pdfp-"]'))return null;
  return r.width>=rw*.95&&r.height>=rh*.95?null:el;
 }
 function wbSel(){
  let box=document.getElementById('wb-sel');
  if(!box){box=document.createElement('div');box.id='wb-sel';box.innerHTML=['nw','n','ne','e','se','s','sw','w'].map(h=>'<i data-h="'+h+'"></i>').join('');document.body.append(box);}
  const el=wb.direct&&wb.mode==='select'?wbCurrent():null,r=el?.getBoundingClientRect();
  wbRectSoon();
  if(!el||!r||!r.width){box.style.display='none';return;}
  Object.assign(box.style,{display:'block',left:r.left+'px',top:r.top+'px',width:r.width+'px',height:r.height+'px'});
  box.dataset.editing=!editing||inline?.el===el?'1':'';
 }
 // The host draws its quick toolbar over the selection: report the selection box (once per frame, only when it changed).
 let wbRectQueued=false,wbRectLast='';
 function wbRectSoon(){if(wbRectQueued)return;wbRectQueued=true;requestAnimationFrame(()=>{wbRectQueued=false;
  const el=wb.direct&&wb.mode==='select'?wbCurrent():null,moving=!!wbGesture?.moved;
  const editing=!!el&&inline?.el===el;
  const r=!moving&&el?(editing?inline.input:el).getBoundingClientRect():null;
  const data={id:el?idOf(el):null,path:el?wbPath(el):null,rect:el&&r&&r.width?{x:r.x,y:r.y,width:r.width,height:r.height}:null,editing,moving};
  if(data.editing)data.range=selectedTextStyle();
  const key=JSON.stringify(data);if(key===wbRectLast)return;wbRectLast=key;send('wb-rect',data);});}
 const wbClearMulti=()=>{for(const n of wb.multi)n.removeAttribute('data-wb-multi');wb.multi=[];};
 function wbUnclip(el){
  if(!el||!document.documentElement.hasAttribute('data-wb-pasteboard'))return;
  const root=document.getElementById('root');
  for(let n=el.parentElement;n&&n!==document.documentElement;n=n.parentElement){
   if(n===root||n.parentElement===root||n.parentElement?.parentElement===root||n.clientWidth>=1500||n.clientHeight>=850){
    if(getComputedStyle(n).overflow!=='visible')n.setAttribute('data-wb-unclip','1');
   }
   if(n===root)break;
  }
 }
 function wbRefresh(){const cur=wbCurrent();wbUnclip(cur);wbMark('data-wb-selected',wb.mode==='select'?cur:null);wbPins();wbSel();}
 function wbPick(e,final){
  if(wb.mode==='off')return null;
  let el=e.target instanceof Element?e.target:null;if(!el||el.closest('#wb-pins'))return null;
  if(el.closest('[data-shuku-inline-editor]')){if(wb.mode!=='comment')return null;finishInline();}
  // Converted slides often stack full-size absolutely positioned boxes: pick the frontmost painted box under the
  // pointer that actually draws something (text, image, icon or a filled shape), in paint order.
  const root=document.getElementById('root'),area=n=>{const r=n.getBoundingClientRect();return r.width*r.height;};
  const stack=(document.elementsFromPoint?.(e.clientX,e.clientY)||[]).filter(n=>n instanceof Element&&n!==root&&root?.contains(n)&&!n.closest('#wb-pins')&&!n.hasAttribute('data-shuku-inline-editor')&&area(n)>4);
  const visible=n=>{const k=wbKind(n);if(k!=='group')return true;const cs=getComputedStyle(n);return cs.backgroundColor!=='rgba(0, 0, 0, 0)'||cs.backgroundImage!=='none'||parseFloat(cs.borderTopWidth)>0;};
  const drawn=stack.filter(n=>visible(n)&&(wbKind(n)!=='text'||wbText(n)));
  if(drawn.length)el=drawn[0];else if(stack.length)el=stack.sort((a,b)=>area(a)-area(b))[0];
  if(el.closest('svg')&&el.tagName.toLowerCase()!=='svg')el=el.closest('svg');
  if(el.matches('span[data-shuku-run]'))el=el.parentElement;
  // Prefer an element the source can address; fall back to the clicked element (the host can assign an id).
  const addressed=el.closest('[shuku-edit-id]');
  return {el,addressed};
 }
 addEventListener('click',e=>{
  if(wb.suppress){wb.suppress=false;e.preventDefault();e.stopImmediatePropagation();return;}
  if(wb.mode==='off')return;const hit=wbPick(e);if(!hit)return;
  const r=hit.el.getBoundingClientRect(),anchor=hit.addressed&&(wb.mode==='comment'||hit.addressed===hit.el)?hit.addressed:hit.el;const ar=anchor.getBoundingClientRect();
  const point={x:e.clientX,y:e.clientY,fx:ar.width?(e.clientX-ar.x)/ar.width:e.clientX/innerWidth,fy:ar.height?(e.clientY-ar.y)/ar.height:e.clientY/innerHeight};
  if(wb.mode==='comment'){e.preventDefault();e.stopImmediatePropagation();send('wb-pick',{mode:'comment',element:wbInfo(anchor),point});return;}
  const pickedEl=wb.direct?wbTarget(hit.el):hit.el;
  if(wb.direct&&pickedEl&&pickedEl===wbCurrent()&&!wb.multi.length){e.preventDefault();e.stopImmediatePropagation();return;}
  // Direct mode: a click on the slide background (full-size layers only) clears the selection.
  if(wb.direct&&!pickedEl){e.preventDefault();e.stopImmediatePropagation();finishInline();wbClearMulti();wb.selEl=null;wb.selected=null;wbRefresh();send('wb-pick',{mode:'select',element:null,point});return;}
  send('wb-pick',{mode:'select',element:wbInfo(pickedEl),addressed:hit.addressed&&hit.addressed!==hit.el?wbInfo(hit.addressed):null,point,clickRect:{x:r.x,y:r.y,width:r.width,height:r.height}});
  // Direct mode: a click only selects (like a design tool); text editing starts on double-click.
  if(wb.direct){e.preventDefault();e.stopImmediatePropagation();finishInline();wbClearMulti();wb.selEl=pickedEl;wb.selected=idOf(pickedEl)||null;wbRefresh();return;}
  // The picked element may sit under a transparent overlay: start inline text editing on it directly.
  const b=bindings.get(idOf(hit.el)||'');
  if(editing&&b?.kind==='text'&&valid(hit.el,b)&&!hit.el.contains(e.target)){e.preventDefault();e.stopImmediatePropagation();selected=hit.el;send('selected',{selection:info(hit.el)});beginInline(hit.el,e);}
 },true);
 addEventListener('mousemove',e=>{if(wb.mode==='off'||wbGesture||wbPanning){wbMark('data-wb-hover',null);return;}const hit=wbPick(e);let el=hit?(wb.mode==='comment'&&hit.addressed?hit.addressed:hit.el):null;if(el&&wb.direct&&wb.mode==='select'){el=wbTarget(hit.el);if(el===wbCurrent())el=null;}wbMark('data-wb-hover',el);if(wb.direct&&wb.mode==='select'&&!e.target.closest?.('#wb-sel>i,#wb-pins,[data-shuku-inline-editor]')){const target=hit?wbTarget(hit.el):null;if(!target)document.documentElement.dataset.wbPan='1';else delete document.documentElement.dataset.wbPan;}else delete document.documentElement.dataset.wbPan;},true);
 addEventListener('mouseleave',()=>{wbMark('data-wb-hover',null);if(!wbPanning)delete document.documentElement.dataset.wbPan;});
 addEventListener('message',e=>{
  const d=e.data;if(e.source!==parent||d?.channel!=='source-demo'||d.nonce!==nonce||!String(d.action).startsWith('wb-'))return;
  if(d.action==='wb-mode'){if(d.mode==='comment')finishInline();wb.mode=d.mode||'off';wb.direct=!!d.direct;if(wb.direct)document.documentElement.setAttribute('data-wb-direct','');else document.documentElement.removeAttribute('data-wb-direct');if(d.zoom)document.documentElement.style.setProperty('--wb-k',String(1/d.zoom));document.documentElement.dataset.wbMode=wb.mode;if(wb.mode==='off')wbMark('data-wb-hover',null);wbRefresh();}
  else if(d.action==='wb-select'){wbClearMulti();wb.selected=d.id||null;wb.selEl=d.id?wbFind(d.id):null;wbRefresh();const el=wbFind(d.id);if(d.id&&el&&d.report)send('wb-info',{requestId:d.requestId,element:wbInfo(el)});else if(d.report)send('wb-info',{requestId:d.requestId,element:null});}
  else if(d.action==='wb-select-all'){
   finishInline();wbClearMulti();
   let host=document.getElementById('root');
   while(host&&host.children.length===1&&host.firstElementChild?.children.length)host=host.firstElementChild;
   const list=host?[...host.children].filter(el=>{if(['SCRIPT','STYLE','TEMPLATE'].includes(el.tagName)||el.id==='wb-pins'||el.id==='wb-sel')return false;const r=el.getBoundingClientRect();return r.width>4&&r.height>4&&wbTarget(el);}):[];
   wb.multi=list;for(const n of list)n.setAttribute('data-wb-multi','');
   wb.selEl=list[0]||null;wb.selected=list[0]?idOf(list[0])||null:null;wbRefresh();
   send('wb-multi',{elements:list.map(wbInfo)});
  }
  else if(d.action==='wb-anchor'){wbMark('data-wb-anchor',wbFind(d.id));}
  else if(d.action==='wb-flash'){const el=wbFind(d.id);if(el){el.scrollIntoView?.({block:'nearest'});wbMark('data-wb-flash',el);setTimeout(()=>el.removeAttribute('data-wb-flash'),1200);}}
  else if(d.action==='wb-text'){const el=d.id?wbFind(d.id):wbAt(d.path);if(el&&!el.firstElementChild&&typeof d.text==='string')el.textContent=d.text;}
  else if(d.action==='wb-style'){for(const el of d.id?byId(d.id):[wbAt(d.path)].filter(Boolean)){for(const [k,v] of Object.entries(d.style||{})){const prop=k.replace(/[A-Z]/g,c=>'-'+c.toLowerCase());if(v===null||v==='')el.style.removeProperty(prop);else el.style.setProperty(prop,String(v));}}wbPins();wbSel();}
  else if(d.action==='wb-pins'){wb.pins=d.pins||[];wbPins();}
  else if(d.action==='wb-layer'){
   // Layer order among the element's siblings: every sibling that draws gets an explicit z-index in the new order
   // (static ones become position:relative so z-index applies). Returns the style patches; the host writes them to source.
   const el=d.id?wbFind(d.id):wbAt(d.path),parent=el?.parentElement;
   if(!el||!parent){send('wb-layer',{requestId:d.requestId,patches:null});}
   else{
    const kids=[...parent.children].filter(n=>!['SCRIPT','STYLE','TEMPLATE'].includes(n.tagName)&&n.id!=='wb-pins'&&n.id!=='wb-sel'&&n.getBoundingClientRect().width>0);
    const z=n=>{const cs=getComputedStyle(n),layered=cs.position!=='static'||/flex|grid/.test(getComputedStyle(parent).display);return [layered?1:0,layered?(parseInt(cs.zIndex)||0):0];};
    const order=kids.map((n,i)=>({n,i,k:z(n)})).sort((a,b)=>a.k[0]-b.k[0]||a.k[1]-b.k[1]||a.i-b.i).map(x=>x.n);
    const at=order.indexOf(el),to=d.dir==='front'?order.length-1:d.dir==='back'?0:d.dir==='up'?Math.min(order.length-1,at+1):Math.max(0,at-1);
    if(at<0||to===at){send('wb-layer',{requestId:d.requestId,patches:[]});}
    else{
     order.splice(at,1);order.splice(to,0,el);
     const patches=[];order.forEach((n,i)=>{const cs=getComputedStyle(n),style={};if(String(i+1)!==cs.zIndex)style.zIndex=String(i+1);if(cs.position==='static'&&!/flex|grid/.test(getComputedStyle(parent).display))style.position='relative';if(Object.keys(style).length)patches.push({element:wbInfo(n),style});});
     send('wb-layer',{requestId:d.requestId,patches});
    }
   }
  }
  else if(d.action==='wb-hide'){
   // Live delete (and its undo): hidden by an attribute, so the element's own inline display is kept for a restore.
   for(const el of d.id?byId(d.id):[wbAt(d.path)].filter(Boolean)){if(d.hidden)el.setAttribute('data-wb-hidden','');else el.removeAttribute('data-wb-hidden');}
   if(d.hidden&&wb.selected===d.id){wb.selected=null;wb.selEl=null;}wbRefresh();
  }
  else if(d.action==='wb-restore'){
   // Live insert / undo of a delete: shows the element again, or inserts its HTML (keeping its source ids) where it was.
   let el=wbFind(d.id);
   if(el)el.removeAttribute('data-wb-hidden');
   else if(d.html){const t=document.createElement('template');t.innerHTML=d.html;el=t.content.firstElementChild;
    if(el){for(const a of ['data-wb-selected','data-wb-hover','data-wb-anchor','data-wb-flash','data-wb-hidden'])el.removeAttribute(a);
     const after=d.after?wbFind(d.after):null,into=(d.into?wbFind(d.into):null)||document.querySelector('#root')?.firstElementChild;
     if(after)after.after(el);else if(into){if(d.first)into.prepend(el);else into.append(el);}}}
   if(el?.isConnected&&d.select){wb.selEl=el;wb.selected=d.id;}
   wbRefresh();
   if(d.requestId)send('wb-info',{requestId:d.requestId,element:el?.isConnected?wbInfo(el):null});
  }
  else if(d.action==='wb-clone'&&d.newId&&wbFind(d.newId)){
   // Replayed (fresh frame, redo): the copy is already there, so it is only shown again.
   const el=wbFind(d.newId);el.removeAttribute('data-wb-hidden');if(d.select){wb.selEl=el;wb.selected=d.newId;}wbRefresh();
   if(d.requestId)send('wb-info',{requestId:d.requestId,element:wbInfo(el)});
  }
  else if(d.action==='wb-clone'){
   // Live preview of a duplicate / paste: a copy next to the original (or at the end of a container), with the new source ids.
   const source=d.html?null:wbFind(d.from);let copy=null;
   if(d.html){const t=document.createElement('template');t.innerHTML=d.html;copy=t.content.firstElementChild;}else if(source)copy=source.cloneNode(true);
   if(copy){
    for(const a of ['data-wb-selected','data-wb-hover','data-wb-anchor','data-wb-flash'])copy.removeAttribute(a);
    let n=0;copy.setAttribute('shuku-edit-id',d.newId);for(const inner of copy.querySelectorAll('[shuku-edit-id]'))inner.setAttribute('shuku-edit-id',d.newId+'_'+(++n));
    for(const [k,v] of Object.entries(d.style||{})){const prop=k.replace(/[A-Z]/g,c=>'-'+c.toLowerCase());if(v===null||v==='')copy.style.removeProperty(prop);else copy.style.setProperty(prop,String(v));}
    const after=d.after?wbFind(d.after):null,into=d.into?wbFind(d.into):null;
    if(after)after.after(copy);else if(into)into.append(copy);else if(source)source.after(copy);
    if(copy.isConnected&&d.select){wb.selEl=copy;wb.selected=d.newId;wbRefresh();}
   }
   if(d.requestId)send('wb-info',{requestId:d.requestId,element:copy?.isConnected?wbInfo(copy):null});
  }
  else if(d.action==='wb-outer'){const el=wbFind(d.id);let prev=el?.previousElementSibling;while(prev&&!idOf(prev))prev=prev.previousElementSibling;
   send('wb-info',{requestId:d.requestId,element:el?{html:el.outerHTML,prev:prev?idOf(prev):null,parent:el.parentElement?idOf(el.parentElement.closest('[shuku-edit-id]')||el.parentElement)||null:null}:null});}
  else if(d.action==='wb-link'){
   // Live preview of a link: an <a data-wb-link style="display:contents"> around the element, as written to source.
   const el=wbFind(d.id);if(el){const wrap=el.parentElement?.matches('a[data-wb-link]')?el.parentElement:null;
    if(!d.href){if(wrap)wrap.replaceWith(el);}
    else if(wrap)wrap.setAttribute('href',d.href);
    else{const a=document.createElement('a');a.setAttribute('data-wb-link','');a.setAttribute('href',d.href);a.setAttribute('target','_blank');a.setAttribute('rel','noreferrer');a.style.display='contents';el.replaceWith(a);a.append(el);}
    wbRefresh();}
  }
  else if(d.action==='wb-colors'){
   // Colours the page actually uses (text, fills, borders), most frequent first: the colour popover's 主题 tab.
   const count=new Map();
   for(const n of document.querySelectorAll('#root *')){if(n.closest('#wb-sel,#wb-pins')||!n.getBoundingClientRect().width)continue;const cs=getComputedStyle(n);
    for(const v of [cs.color,cs.backgroundColor,parseFloat(cs.borderTopWidth)>0?cs.borderTopColor:'']){if(!v||/rgba\(.*,\s*0\)$/.test(v)||v==='transparent')continue;count.set(v,(count.get(v)||0)+1);}}
   send('wb-info',{requestId:d.requestId,element:[...count].sort((a,b)=>b[1]-a[1]).slice(0,18).map(x=>x[0])});
  }
  else if(d.action==='wb-painted'){requestAnimationFrame(()=>requestAnimationFrame(()=>send('wb-painted',{requestId:d.requestId})));}
  else if(d.action==='wb-cancel-capture'){captureController?.abort();}
  else if(d.action==='wb-capture'){captureController?.abort();captureController=new AbortController();const signal=captureController.signal;wbCapture(d.width||320,signal).then(src=>{if(!signal.aborted)send('wb-capture',{requestId:d.requestId,page:pageOf(),src});},()=>{if(!signal.aborted)send('wb-capture',{requestId:d.requestId,src:null});});}
  else if(d.action==='wb-peek'){const el=wbFind(d.id);send('wb-info',{requestId:d.requestId,element:el?wbInfo(el):null});}
  else if(d.action==='wb-resolve'){
   let el=wbAt(d.path);
   // A literal component title was materialized inside the original heading.
   // Only follow that explicit, unique slot; never guess among ordinary children.
   if(d.editable&&el&&!idOf(el)){
    const slots=el.querySelectorAll('[data-shuku-component-title][shuku-edit-id]');
    if(slots.length===1&&wbText(slots[0])===wbText(el))el=slots[0];
   }
   send('wb-info',{requestId:d.requestId,element:el?wbInfo(el):null});
  }
  else if(d.action==='wb-inline-style')formatSelection(d);
  else if(d.action==='wb-finish-inline')finishInline();
  else if(d.action==='wb-edit-text'){
   const el=wbFind(d.id),binding=bindings.get(d.id);
   if(wb.direct&&wb.mode==='select'&&editing&&el&&binding?.kind==='text'&&valid(el,binding)){
    selected=el;wb.selEl=el;wb.selected=d.id;beginInline(el);wbSel();
   }
  }
  else if(d.action==='wb-elements'){const listed=[...new Set([...elements(),...document.querySelectorAll('#root img')])];send('wb-elements',{requestId:d.requestId,items:listed.filter(el=>el.getBoundingClientRect().width>0).map(el=>{const r=el.getBoundingClientRect();return {id:idOf(el),tag:el.tagName.toLowerCase(),kind:wbKind(el),text:wbText(el).slice(0,80),alt:el.getAttribute('alt')||'',src:el.tagName==='IMG'?(el.currentSrc||el.src):undefined,path:wbPath(el),rect:{x:r.x,y:r.y,width:r.width,height:r.height}};})});}
 });
 addEventListener('resize',()=>{wbPins();wbSel();});document.addEventListener('scroll',()=>{wbPins();wbSel();},true);
 // ---- Direct manipulation gestures.
 let wbGesture=null,wbPanning=null;
 const num=v=>parseFloat(v)||0;
 function wbGuides(xs,ys){
  let host=document.getElementById('wb-guides');
  if(!xs.length&&!ys.length){if(host)host.replaceChildren();return;}
  if(!host){host=document.createElement('div');host.id='wb-guides';document.body.append(host);}
  const els=[];
  for(const g of xs){const i=document.createElement('i');i.dataset.axis='x';i.style.left=Math.round(g.pos)+'px';i.style.top=Math.round(g.min)+'px';i.style.height=Math.max(1,Math.round(g.max-g.min))+'px';els.push(i);}
  for(const g of ys){const i=document.createElement('i');i.dataset.axis='y';i.style.top=Math.round(g.pos)+'px';i.style.left=Math.round(g.min)+'px';i.style.width=Math.max(1,Math.round(g.max-g.min))+'px';els.push(i);}
  host.replaceChildren(...els);
 }
 function wbSnapTargets(exclude){
  const xs=[],ys=[],root=document.getElementById('root'),rr=root?.getBoundingClientRect();
  if(rr&&rr.width){xs.push({v:rr.left,min:rr.top,max:rr.bottom},{v:rr.left+rr.width/2,min:rr.top,max:rr.bottom},{v:rr.right,min:rr.top,max:rr.bottom});
   ys.push({v:rr.top,min:rr.left,max:rr.right},{v:rr.top+rr.height/2,min:rr.left,max:rr.right},{v:rr.bottom,min:rr.left,max:rr.right});}
  let host=root;while(host&&host.children.length===1&&host.firstElementChild?.children.length)host=host.firstElementChild;
  for(const n of host?[...host.children]:[]){
   if(exclude.has(n)||['SCRIPT','STYLE','TEMPLATE'].includes(n.tagName)||n.id==='wb-pins'||n.id==='wb-sel'||n.id==='wb-guides')continue;
   const r=n.getBoundingClientRect();if(r.width<4||r.height<4)continue;
   xs.push({v:r.left,min:r.top,max:r.bottom},{v:r.left+r.width/2,min:r.top,max:r.bottom},{v:r.right,min:r.top,max:r.bottom});
   ys.push({v:r.top,min:r.left,max:r.right},{v:r.top+r.height/2,min:r.left,max:r.right},{v:r.bottom,min:r.left,max:r.right});
  }
  return {xs,ys};
 }
 addEventListener('pointerdown',e=>{
  if(!wb.direct||wb.mode!=='select'||e.button!==0)return;
  const handle=e.target.closest?.('#wb-sel>i');let el=null;
  if(handle)el=wbCurrent();
  else{
   if(e.target.closest?.('#wb-pins,[data-shuku-inline-editor]'))return;
   const hit=wbPick(e);el=hit?wbTarget(hit.el):null;
   if(!el){
    e.preventDefault();finishInline();window.focus();
    try{e.target.setPointerCapture?.(e.pointerId);}catch{}
    wbPanning={x:e.screenX,y:e.screenY,moved:false};
    document.documentElement.dataset.wbPan='grabbing';
    return;
   }
  }
  if(!el||!editing)return;
  if(handle){e.preventDefault();e.stopPropagation();}
  finishInline();send('wb-interacting',{active:true});
  const r=el.getBoundingClientRect(),cs=getComputedStyle(el),t=(el.style.translate||'').split(/\s+/);
  const group=!handle&&wb.multi.length>1&&wb.multi.includes(el)?wb.multi.map(node=>{const nr=node.getBoundingClientRect(),ncs=getComputedStyle(node),nt=(node.style.translate||'').split(/\s+/);return {el:node,tx:num(nt[0]),ty:num(nt[1]),rect:nr,inline:ncs.display==='inline',before:{translate:node.style.translate||'',display:node.style.display||''}};}):null;
  const gRect=group?group.reduce((a,b)=>({left:Math.min(a.left,b.rect.left),top:Math.min(a.top,b.rect.top),right:Math.max(a.right,b.rect.right),bottom:Math.max(a.bottom,b.rect.bottom)}),{left:Infinity,top:Infinity,right:-Infinity,bottom:-Infinity}):r;
  const snap=!handle?wbSnapTargets(new Set(group?group.map(i=>i.el):[el])):null;
  wbGesture={el,handle:handle?.dataset.h||'',x:e.clientX,y:e.clientY,tx:num(t[0]),ty:num(t[1]),w:r.width,h:r.height,dw:r.width-num(cs.width),dh:r.height-num(cs.height),rect:gRect,inline:cs.display==='inline',group,snap,moved:false,
   before:{translate:el.style.translate||'',width:el.style.width||'',height:el.style.height||'',display:el.style.display||''}};
 },true);
 addEventListener('pointermove',e=>{
  if(wbPanning){
   if(!(e.buttons&1)){wbEndGesture();return;}
   const dx=e.screenX-wbPanning.x,dy=e.screenY-wbPanning.y;
   wbPanning.x=e.screenX;wbPanning.y=e.screenY;
   if(dx||dy){wbPanning.moved=true;parent.postMessage({channel:'shuku-canvas-viewport',action:'pan',dx,dy},'*');}
   return;
  }
  const g=wbGesture;if(!g)return;
  if(!(e.buttons&1)){wbEndGesture();return;}
  let dx=e.clientX-g.x,dy=e.clientY-g.y;
  if(!g.moved){if(Math.hypot(dx,dy)<4)return;g.moved=true;finishInline();if(g.group){for(const item of g.group)if(item.inline)item.el.style.display='inline-block';}else{wbClearMulti();if(g.inline)g.el.style.display='inline-block';}document.documentElement.setAttribute('data-wb-gesture','');wb.selEl=g.el;wb.selected=idOf(g.el)||null;wbMark('data-wb-hover',null);wbRefresh();}
  e.preventDefault();
  let tx=g.tx,ty=g.ty;
  if(!g.handle){
   const pad=16,minDx=pad-g.rect.left,maxDx=Math.max(minDx,innerWidth-pad-g.rect.right),minDy=pad-g.rect.top,maxDy=Math.max(minDy,innerHeight-pad-g.rect.bottom);
   dx=Math.max(minDx,Math.min(maxDx,dx));dy=Math.max(minDy,Math.min(maxDy,dy));
   const gxs=[],gys=[];
   if(g.snap&&!e.altKey){
    const T=6,l=g.rect.left+dx,r2=g.rect.right+dx,cx=(l+r2)/2,t2=g.rect.top+dy,b2=g.rect.bottom+dy,cy=(t2+b2)/2;
    let bx=null,by=null;
    for(const a of [l,cx,r2])for(const s of g.snap.xs){const d=s.v-a;if(Math.abs(d)<=T&&(!bx||Math.abs(d)<Math.abs(bx.d)))bx={d,s};}
    if(bx){dx=Math.max(minDx,Math.min(maxDx,dx+bx.d));gxs.push({pos:bx.s.v,min:Math.min(bx.s.min,g.rect.top+dy),max:Math.max(bx.s.max,g.rect.bottom+dy)});}
    for(const a of [t2,cy,b2])for(const s of g.snap.ys){const d=s.v-a;if(Math.abs(d)<=T&&(!by||Math.abs(d)<Math.abs(by.d)))by={d,s};}
    if(by){dy=Math.max(minDy,Math.min(maxDy,dy+by.d));gys.push({pos:by.s.v,min:Math.min(by.s.min,g.rect.left+dx),max:Math.max(by.s.max,g.rect.right+dx)});}
   }
   wbGuides(gxs,gys);
   if(g.group){for(const item of g.group){item.el.style.translate=Math.round(item.tx+dx)+'px '+Math.round(item.ty+dy)+'px';}wbSel();return;}
   tx+=dx;ty+=dy;
  }
  else{
   const h=g.handle;let w=g.w,hh=g.h;
   if(h.includes('e'))w=Math.max(8,g.w+dx);if(h.includes('s'))hh=Math.max(8,g.h+dy);
   if(h.includes('w')){w=Math.max(8,g.w-dx);tx=g.tx+(g.w-w);}if(h.includes('n')){hh=Math.max(8,g.h-dy);ty=g.ty+(g.h-hh);}
   if(e.shiftKey&&h.length===2){hh=w*g.h/g.w;if(h.includes('n'))ty=g.ty+(g.h-hh);}
   if(h!=='n'&&h!=='s')g.el.style.width=Math.round(w-g.dw)+'px';if(h!=='e'&&h!=='w')g.el.style.height=Math.round(hh-g.dh)+'px';
  }
  if(tx!==g.tx||ty!==g.ty||g.el.style.translate)g.el.style.translate=Math.round(tx)+'px '+Math.round(ty)+'px';
  wbSel();
  if(!g.live){g.live=true;requestAnimationFrame(()=>{g.live=false;send('wb-live',{id:idOf(g.el),path:wbPath(g.el),style:{translate:g.el.style.translate||null,width:g.el.style.width||null,height:g.el.style.height||null}});});}
 },true);
 const wbEndGesture=()=>{
  if(wbPanning){const moved=wbPanning.moved;wbPanning=null;document.documentElement.dataset.wbPan='1';if(moved){wb.suppress=true;setTimeout(()=>{wb.suppress=false;},0);}return;}
  const g=wbGesture;wbGesture=null;wbGuides([],[]);if(!g)return;document.documentElement.removeAttribute('data-wb-gesture');wbSel();
  if(!g.moved){send('wb-interacting',{active:!!inline});return;}
  wb.suppress=true;setTimeout(()=>{wb.suppress=false;},0);
  if(g.group){
   const items=g.group.map(item=>{const style={};for(const key of ['translate','display']){const value=item.el.style[key]||'';if(value!==item.before[key])style[key]=value||null;}return Object.keys(style).length?{element:wbInfo(item.el),style,before:item.before}:null;}).filter(Boolean);
   if(items.length)send('wb-transform-multi',{items});
  }else{
   const style={};for(const key of ['translate','width','height','display']){const value=g.el.style[key]||'';if(value!==g.before[key])style[key]=value||null;}
   if(Object.keys(style).length)send('wb-transform',{element:wbInfo(g.el),style,before:g.before});
  }
  send('wb-interacting',{active:!!inline});
 };
 addEventListener('pointerup',wbEndGesture,true);
 addEventListener('blur',wbEndGesture);
 // Right-click selects the element under the pointer (same rule as a click) and asks the host for its context menu.
 addEventListener('contextmenu',e=>{
  if(!wb.direct||wb.mode!=='select')return;
  if(e.target.closest?.('[data-shuku-inline-editor]'))return;
  e.preventDefault();e.stopImmediatePropagation();
  const current=wbCurrent(),r=current?.getBoundingClientRect();
  let el=current&&r&&e.clientX>=r.left&&e.clientX<=r.right&&e.clientY>=r.top&&e.clientY<=r.bottom?current:null;
  if(!el){const hit=wbPick(e);el=hit?wbTarget(hit.el):null;}
  finishInline();wb.selEl=el;wb.selected=el?idOf(el)||null:null;wbRefresh();
  send('wb-context',{element:el?wbInfo(el):null,x:e.clientX,y:e.clientY});
 },true);
 const wbTextInput=e=>e.target?.closest?.('[data-shuku-inline-editor],input,textarea,select,[contenteditable]:not([contenteditable="false"])');
 // Clipboard/drop events stay inside the sandbox. Read their files synchronously before forwarding to the host.
 for(const type of ['paste','dragover','drop'])addEventListener(type,e=>{
  if(!wb.direct||e.defaultPrevented||wbTextInput(e))return;
  const paste=type==='paste',data=paste?e.clipboardData:e.dataTransfer;
  if(!data||!paste&&!data.types.includes('Files'))return;
  if(!paste)e.preventDefault();
  const allowed=wb.mode==='select'&&editing&&!inline;
  if(type==='dragover'){data.dropEffect=allowed?'copy':'none';return;}
  if(!allowed)return;
  const files=[...data.files].filter(file=>file.type.startsWith('image/'));
  if(!files.length&&(!paste||data.files.length))return;
  if(files.length)e.preventDefault();
  send('wb-transfer',{files,point:paste?undefined:{x:e.clientX/innerWidth,y:e.clientY/innerHeight}});
 },true);
 // Editing shortcuts typed while the canvas frame has focus go to the host (never while typing in the inline editor).
 addEventListener('keydown',e=>{
  if(!wb.direct||wb.mode==='off'||e.defaultPrevented||wbTextInput(e))return;
  const mod=e.ctrlKey||e.metaKey,letter=/^Key[A-Z]$/.test(e.code)?e.code.slice(3).toLowerCase():e.key.toLowerCase();
  const wanted=mod?(e.altKey?['l','c','v'].includes(letter):e.shiftKey?['l','g','z'].includes(letter):['x','c','a','d','z','y','g','=','+','-','0','[',']'].includes(letter)||['BracketLeft','BracketRight'].includes(e.code))
   :['Delete','Backspace','Escape','[',']'].includes(e.key)||(!e.altKey&&letter==='c');
  if(!wanted)return;
  e.preventDefault();e.stopPropagation();
  send('wb-key',{key:e.key,code:e.code,ctrl:e.ctrlKey,meta:e.metaKey,shift:e.shiftKey,alt:e.altKey});
 },true);
 addEventListener('pointerdown',e=>{if(wb.mode!=='off'&&!e.target.closest?.('#wb-pins'))send('wb-down');},true);addEventListener('pointercancel',wbEndGesture,true);
 addEventListener('dblclick',e=>{
  if(!wb.direct||wb.mode!=='select'||!editing)return;
  const hit=wbPick(e);if(!hit)return;
  let el=hit.el;while(el&&!(bindings.get(idOf(el)||'')?.kind==='text'&&valid(el,bindings.get(idOf(el)))))el=el.parentElement?.closest('[shuku-edit-id]');
  if(!el){
   if(wbKind(hit.el)==='text'){
    e.preventDefault();e.stopImmediatePropagation();send('wb-edit-text-request',{element:wbInfo(hit.el)});
   }
   return;
  }
  e.preventDefault();e.stopImmediatePropagation();selected=el;wb.selEl=el;wb.selected=idOf(el);send('selected',{selection:info(el)});beginInline(el,e);wbSel();
 },true);
 // ---- Thumbnail capture: the rendered page drawn into an image (SVG foreignObject), without editor overlays.
 async function wbCapture(width,signal){
  try{await document.fonts?.ready;}catch{}
  signal.throwIfAborted();
  const clone=document.documentElement.cloneNode(true);
  clone.querySelectorAll('script,#wb-sel,#wb-pins,[data-shuku-inline-editor],[data-shuku-canvas-controls],style[data-wb],[data-wb-hidden]').forEach(n=>n.remove());
  for(const n of clone.querySelectorAll('[data-wb-hover],[data-wb-selected],[data-wb-anchor],[data-wb-flash]'))for(const a of ['data-wb-hover','data-wb-selected','data-wb-anchor','data-wb-flash'])n.removeAttribute(a);
  const live=[...document.querySelectorAll('canvas')];[...clone.querySelectorAll('canvas')].forEach((c,i)=>{try{const img=document.createElement('img');img.src=live[i].toDataURL();img.setAttribute('style',live[i].getAttribute('style')||'');img.className=live[i].className;img.width=live[i].width;img.height=live[i].height;c.replaceWith(img);}catch{}});
  const pasteboard=document.documentElement.hasAttribute('data-wb-pasteboard'),w=pasteboard?1600:innerWidth,h=pasteboard?900:innerHeight;
  clone.style.width=w+'px';clone.style.height=h+'px';clone.style.overflow='hidden';
  if(pasteboard){const cr=clone.querySelector('#root');if(cr){cr.style.left='0';cr.style.top='0';}}
  const svg='<svg xmlns="http://www.w3.org/2000/svg" width="'+w+'" height="'+h+'"><foreignObject x="0" y="0" width="'+w+'" height="'+h+'">'+new XMLSerializer().serializeToString(clone)+'</foreignObject></svg>';
  const draw=async(src)=>{signal.throwIfAborted();const img=new Image();img.src=src;await img.decode();signal.throwIfAborted();
   const canvas=document.createElement('canvas');canvas.width=width;canvas.height=Math.round(width*h/w);
   const ctx=canvas.getContext('2d');ctx.fillStyle='#fff';ctx.fillRect(0,0,canvas.width,canvas.height);ctx.drawImage(img,0,0,canvas.width,canvas.height);
   return canvas.toDataURL('image/webp',.82);};
  // A blob URL avoids percent-encoding the whole document (the slow part); fall back to a data URL if it taints the canvas.
  const url=URL.createObjectURL(new Blob([svg],{type:'image/svg+xml'}));
  try{return await draw(url);}catch{return await draw('data:image/svg+xml;charset=utf-8,'+encodeURIComponent(svg));}finally{URL.revokeObjectURL(url);}
 }
 new MutationObserver(()=>{if(wb.pins.length||wb.selected||wb.selEl){clearTimeout(wb.t);wb.t=setTimeout(wbRefresh,80);}}).observe(document.getElementById('root')||document.documentElement,{subtree:true,childList:true});
 send('bridge-ready');schedule();
})();
