/* Browser controller: all geometry/group operations use component-groups.js. */
(function(global){
 'use strict';
 const G=global.PaperFigureGroups,C=global.PaperFigureClipboard,STORE='paperfigure.group-catalogue.v1';
 const editable=n=>n&&n.closest&&n.closest('input,textarea,select,[contenteditable=true]');
 const cp=x=>JSON.parse(JSON.stringify(x));
 function createCanvas(element,options={}){
  element.classList.add('pf-canvas','pf-group-canvas');element.tabIndex=0;
  let state=G.scene(),queue=Promise.resolve(),pasteCount=0,point=null,destroyed=false;
  const frames=new Map(),plane=document.createElement('div'),outline=document.createElement('div'),rubber=document.createElement('div');
  plane.className='pf-group-plane';outline.className='pf-selection-boundary';rubber.className='pf-rubber-band';
  const handle=document.createElement('button');handle.type='button';handle.className='pf-selection-resize';handle.setAttribute('aria-label','等比缩放选择');outline.append(handle);element.append(plane,outline,rubber);
  const status=(kind,message)=>options.onStatus&&options.onStatus(kind,message);
  const bbox=ids=>G.bounds(state,ids);
  const viewport=n=>{const v=state.assets[n.asset_ref].viewBox;return G.mapBox([v[0],v[1],v[0]+v[2],v[1]+v[3]],G.world(state,n.id));};
  const records=()=>G.leaves(state,G.roots(state)).map(n=>{const b=viewport(n),r=frames.get(n.id);return {instanceId:n.id,sourceComponentId:n.source_component_id,sourceInstanceId:n.source_instance_id,parentId:n.parent_id,name:n.name,
    x:b[0],y:b[1],width:b[2]-b[0],height:b[3]-b[1],svg:r?.svg||'',sourceSvg:state.assets[n.asset_ref].svg,placement:cp(n.placement),paintOrder:cp(n.source_paint_order)};});
  function notify(){const data=records();if(options.onChange)options.onChange(data);element.dispatchEvent(new CustomEvent('pf:change',{detail:{instances:data,state:exportState()}}));}
  function feedback(error){status('error',(error.code?error.code+'：':'')+error.message);}
  async function op(action,parameters={}){const result=await G.operate(state,action,parameters);if(result.status!=='success'){const e=new Error(result.error.message);e.code=result.error.code;throw e;}
    const previous=state;state=result.state;try{await render();}catch(e){state=previous;await render();throw e;}notify();return result;}
  function enqueue(task){const result=queue.then(task);queue=result.catch(feedback);return result;}
  const execute=(action,parameters)=>enqueue(()=>op(action,parameters));
  function exportState(){return cp(state);}
  function selectedId(){return state.selection.length===1?state.selection[0]:null;}
  function promote(key){let n=state.nodes[key];while(n&&n.parent_id!==state.editing_root){if(!n.parent_id)return null;n=state.nodes[n.parent_id];}return n?.id||null;}
  async function prepare(n){
    const a=state.assets[n.asset_ref],svg=C.namespaceSVG(a.svg,n.id,n.source_component_id);
    const host=document.createElement('div');host.className='pf-instance';host.dataset.instanceId=n.id;host.dataset.sourceComponentId=n.source_component_id;host.tabIndex=0;
    const frame=document.createElement('iframe');frame.className='pf-instance-frame';frame.title=n.name;frame.setAttribute('sandbox','allow-same-origin');frame.tabIndex=-1;
    const resize=document.createElement('button');resize.type='button';resize.className='pf-resize pf-control';resize.setAttribute('aria-label','缩放组件');
    const del=document.createElement('button');del.type='button';del.className='pf-delete pf-control';del.textContent='×';del.setAttribute('aria-label','删除组件');
    host.append(frame,resize,del);plane.append(host);const r={host,frame,svg};frames.set(n.id,r);
    const ready=new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(Error('SVG 资源加载超时')),10000);
      frame.addEventListener('load',async()=>{try{
        const doc=frame.contentDocument,root=doc.querySelector('svg');if(!root)throw Error('SVG 未加载');root.getBoundingClientRect();await doc.fonts.ready;
        for(const text of doc.querySelectorAll('text'))if(text.textContent.trim()){
          const family=(text.getAttribute('font-family')||'').split(',')[0].replace(/^['"]|['"]$/g,'');
          if(!(await doc.fonts.load('14px "'+family+'"',text.textContent)).length)throw Error('嵌入字体未加载');
        }
        await Promise.all([...doc.querySelectorAll('image')].map(async node=>{const image=new frame.contentWindow.Image();image.src=node.getAttribute('href')||node.getAttributeNS('http://www.w3.org/1999/xlink','href');await image.decode();}));
        const b=root.getBBox();state.nodes[n.id].local_bbox=[b.x,b.y,b.x+b.width,b.y+b.height];
        state.nodes[n.id].bounds_evidence='actual SVG getBBox after embedded fonts/images loaded';clearTimeout(timer);resolve();
      }catch(e){clearTimeout(timer);reject(e);}},{once:true});});
    const vb=a.viewBox;Object.assign(host.style,{width:vb[2]+'px',height:vb[3]+'px'});
    frame.srcdoc='<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; font-src data:; img-src data:; base-uri \'none\'; form-action \'none\'"><style>html,body{margin:0;width:100%;height:100%;background:transparent;overflow:hidden}svg{display:block;width:100%;height:100%}</style>'+svg;
    await ready;return r;
  }
  async function render(){
    for(const [key,r]of frames)if(!state.nodes[key]){r.host.remove();frames.delete(key);}
    for(const n of G.leaves(state,G.roots(state))){let r=frames.get(n.id);if(!r)r=await prepare(n);
      const vb=state.assets[n.asset_ref].viewBox,m=G.mul(G.world(state,n.id),[1,0,0,1,vb[0],vb[1]]);
      Object.assign(r.host.style,{left:'0px',top:'0px',transformOrigin:'0 0',transform:'matrix('+m.join(',')+')',zIndex:String(n.paint_rank+1)});
      if(m[1]===0&&m[2]===0&&m[0]>0&&m[3]>0)Object.assign(r.host.style,{left:m[4]+'px',top:m[5]+'px',width:vb[2]*m[0]+'px',height:vb[3]*m[3]+'px',transform:'none'});
      else Object.assign(r.host.style,{width:vb[2]+'px',height:vb[3]+'px'});
      r.host.classList.toggle('pf-instance-selected',state.selection.length===1&&state.selection[0]===n.id);
      r.host.setAttribute('aria-selected',String(state.selection.includes(n.id)));
    }
    const b=bbox(state.selection);outline.style.display=b&&!options.readOnly?'block':'none';
    if(b)Object.assign(outline.style,{left:b[0]+'px',top:b[1]+'px',width:(b[2]-b[0])+'px',height:(b[3]-b[1])+'px'});
    handle.style.display=state.selection.length===1&&state.nodes[state.selection[0]]?.kind==='component'?'none':'';
    if(options.readOnly){const b=bbox(G.roots(state));if(b){const scale=Math.min((element.clientWidth-16)/Math.max(1,b[2]-b[0]),(element.clientHeight-16)/Math.max(1,b[3]-b[1]));plane.style.transformOrigin='0 0';plane.style.transform='translate(8px,8px) scale('+scale+') translate('+(-b[0])+'px,'+(-b[1])+'px)';}}
  }
  function select(key,mode='replace'){return enqueue(async()=>{let keys=state.selection.slice();if(!key)keys=[];else if(mode==='toggle')keys=keys.includes(key)?keys.filter(k=>k!==key):[...keys,key];else keys=[key];await op('select',{ids:keys});return key;});}
  async function add(value,pasteOptions={}){
    // The existing codec validates resources for both old and group payloads.
    value=C.decode(C.encode(value));
    if(value.version===2){const offset=pasteOptions.offset||[24+24*(pasteCount%8),24+24*(pasteCount%8)];pasteCount++;const result=await execute('group_paste',{payload:value,offset});status('success','已粘贴完整组合，可继续编辑子组件。');return result;}
    const checked=C.validateSVG(value.svg),vb=checked.box,ratio=vb[3]/vb[2];
    const width=value.suggestedSize?.[0]||options.initialWidth||Math.min(480,Math.max(120,vb[2]*4)),height=value.suggestedSize?.[1]||width*ratio;
    const x=point?.[0]??35+25*(pasteCount%8),y=point?.[1]??35+25*(pasteCount%8);pasteCount++;
    const result=await execute('component_add',{svg:value.svg,viewBox:vb,name:value.name,source_component_id:value.sourceComponentId,source_instance_id:value.sourceInstanceId,
      placement:value.placement,matrix:[width/vb[2],0,0,height/vb[3],x-vb[0]*width/vb[2],y-vb[1]*height/vb[3]]});
    frames.get(result.result.component_id).host.focus({preventScroll:true});status('success','已粘贴新实例。');return records().find(r=>r.instanceId===result.result.component_id);
  }
  function local(e){const r=element.getBoundingClientRect();return [e.clientX-r.left+element.scrollLeft,e.clientY-r.top+element.scrollTop];}
  function onPointer(e){
    if(e.button!==0||options.readOnly||editable(e.target))return;
    e.preventDefault();const host=e.target.closest('.pf-instance');(host||element).focus({preventScroll:true});
    if(e.target.closest('.pf-delete')){remove(host.dataset.instanceId);return;}
    const resizing=!!e.target.closest('.pf-resize,.pf-selection-resize'),start=local(e);let previous=start.slice(),oldFactor=1;
    const setup=enqueue(async()=>{
      if(host&&!resizing){let key=promote(host.dataset.instanceId);if(e.altKey){key=host.dataset.instanceId;state.editing_root=state.nodes[key].parent_id;}
        let ids=state.selection.slice();if(e.shiftKey||e.ctrlKey||e.metaKey)ids=ids.includes(key)?ids.filter(k=>k!==key):[...ids,key];else if(!ids.includes(key))ids=[key];await op('select',{ids:ids.filter(Boolean)});}
      if(!host&&!resizing){point=start;if(!(e.shiftKey||e.ctrlKey||e.metaKey))await op('select',{ids:[]});}
      return {box:bbox(state.selection),ids:state.selection.slice(),rubber:!host&&!resizing};
    });
    element.setPointerCapture(e.pointerId);
    async function drag(ev){const next=local(ev),dx=next[0]-previous[0],dy=next[1]-previous[1];previous=next;
      const initial=await setup;
      if(initial.rubber){const b=[Math.min(start[0],next[0]),Math.min(start[1],next[1]),Math.max(start[0],next[0]),Math.max(start[1],next[1])];rubber.style.display='block';Object.assign(rubber.style,{left:b[0]+'px',top:b[1]+'px',width:(b[2]-b[0])+'px',height:(b[3]-b[1])+'px'});return;}
      if(!initial.ids.length)return;
      if(resizing){const b=initial.box,w=Math.max(1e-9,b[2]-b[0]),h=Math.max(1e-9,b[3]-b[1]);const sx=(next[0]-start[0])/w,sy=(next[1]-start[1])/h;
        const factor=Math.max(.01,1+(Math.abs(sx)>=Math.abs(sy)?sx:sy)),relative=factor/oldFactor;oldFactor=factor;
        execute('selection_transform',{ids:initial.ids,scale:relative,pivot:b.slice(0,2)}).catch(()=>{});
      }else execute('selection_transform',{ids:initial.ids,translate:[dx,dy]}).catch(()=>{});
    }
    async function end(ev){element.removeEventListener('pointermove',drag);element.removeEventListener('pointerup',end);element.removeEventListener('pointercancel',end);
      const initial=await setup;if(initial.rubber){const end=local(ev),region=[Math.min(start[0],end[0]),Math.min(start[1],end[1]),Math.max(start[0],end[0]),Math.max(start[1],end[1])];
        if(Math.abs(region[2]-region[0])+Math.abs(region[3]-region[1])>3){const ids=G.children(state,state.editing_root).filter(n=>{const b=bbox([n.id]);return b&&b[0]>=region[0]&&b[1]>=region[1]&&b[2]<=region[2]&&b[3]<=region[3];}).map(n=>n.id);
          execute('select',{ids:[...new Set([...(e.shiftKey||e.ctrlKey||e.metaKey?initial.ids:[]),...ids])]}).catch(()=>{});}}
      rubber.style.display='none';
    }
    element.addEventListener('pointermove',drag);element.addEventListener('pointerup',end);element.addEventListener('pointercancel',end);
  }
  function copyValue(){const ids=state.selection;if(!ids.length)throw Error('请先选择组件或组合');
    if(ids.length===1&&state.nodes[ids[0]].kind==='component'){const r=records().find(n=>n.instanceId===ids[0]);return {svg:r.sourceSvg,sourceComponentId:r.sourceComponentId,sourceInstanceId:r.instanceId,name:r.name,suggestedSize:[r.width,r.height],placement:r.placement};}
    if(ids.length===1)return G.payload(state,ids[0]);
    throw Error('多选后请先建立临时组合再复制');
  }
  function onCopy(e){if(!e.isTrusted||editable(e.target))return;try{C.writeEvent(e,copyValue());status('success','已复制完整组件数据，可跨页面粘贴。');}catch(error){e.preventDefault();feedback(error);}}
  function onPaste(e){if(editable(e.target))return;e.preventDefault();try{add(C.readEvent(e)).catch(feedback);}catch(error){feedback(error);}}
  function onKey(e){if(editable(e.target))return;const control=e.ctrlKey||e.metaKey;
    if(control&&e.key.toLowerCase()==='a'){e.preventDefault();execute('select',{ids:G.children(state,state.editing_root).map(n=>n.id)}).catch(()=>{});}
    else if(control&&e.key.toLowerCase()==='g'){e.preventDefault();execute(e.shiftKey?'ungroup':'group',{id:selectedId()}).catch(()=>{});}
    else if(e.key==='Escape'){e.preventDefault();execute(state.editing_root?'exit_group':'select',state.editing_root?{}:{ids:[]}).catch(()=>{});}
    else if(['Delete','Backspace'].includes(e.key)){e.preventDefault();remove();}
  }
  function doubleClick(e){const host=e.target.closest('.pf-instance');if(!host)return;const key=promote(host.dataset.instanceId);if(state.nodes[key]?.kind==='group')execute('enter_group',{id:key}).catch(()=>{});}
  function remove(key){return execute('delete',{ids:key?[key]:state.selection});}
  function move(key,x,y){return enqueue(async()=>{const n=state.nodes[key];if(!n)return;const b=n.kind==='component'?viewport(n):bbox([key]);return op('node_update',{id:key,translate:[x-b[0],y-b[1]]});});}
  function resize(key,width,height){return enqueue(async()=>{const n=state.nodes[key];if(!n)return;const b=n.kind==='component'?viewport(n):bbox([key]),w=b[2]-b[0],h=b[3]-b[1];
    if(!(width>0&&height>0))throw Error('尺寸必须大于零');
    if(n.kind==='group'){if(Math.abs(width/w-height/h)>1e-8)throw Error('组合只支持等比缩放');return op('group_update',{id:key,scale:width/w});}
    const transform=G.mul([1,0,0,1,b[0],b[1]],G.mul([width/w,0,0,height/h,0,0],[1,0,0,1,-b[0],-b[1]]));
    const wnew=G.mul(transform,G.world(state,key)),m=n.parent_id?G.mul(G.inv(G.world(state,n.parent_id)),wnew):wnew;return op('component_update',{id:key,matrix:m});});}
  async function copySelected(){await queue;const value=copyValue();const result=await C.copy(value);status('success','已复制完整组件数据。');return result;}
  async function pasteFromClipboard(pasteOptions={}){try{return await add(C.decode(await navigator.clipboard.readText()),pasteOptions);}catch(e){feedback(e);throw e;}}
  function persist(){try{localStorage.setItem(STORE,JSON.stringify(state.catalogue));global.dispatchEvent(new CustomEvent('pf:group-catalogue'));}catch(e){const error=Error('当前会话已保存，但浏览器持久化失败；请导出组合素材 JSON：'+e.message);error.code='PERSISTENCE_FAILED';throw error;}}
  async function saveSelected(name){await execute('catalogue_import',{catalogue:readCatalogue()});const result=await execute('group_save',{id:selectedId(),name});persist();status('success','已保存为组合素材；原子素材未更改。');return result;}
  function readCatalogue(){try{const stored=JSON.parse(localStorage.getItem(STORE));return cp({...state.catalogue,definitions:{...(stored?.definitions||{}),...state.catalogue.definitions}});}catch(e){feedback(e);return cp(state.catalogue);}}
  function importState(value){return enqueue(async()=>{G.validate(value);await G.verifyAssets(value.assets);for(const a of Object.values(value.assets))C.validateSVG(a.svg);const previous=state;state=cp(value);try{await render();}catch(e){state=previous;await render();throw e;}notify();return exportState();});}
  if(!options.readOnly){element.addEventListener('pointerdown',onPointer);element.addEventListener('dblclick',doubleClick);element.addEventListener('copy',onCopy);element.addEventListener('paste',onPaste);element.addEventListener('keydown',onKey);}
  return {add,select,move,resize,remove,getInstances:records,getSelectedId:selectedId,getSelectedIds:()=>state.selection.slice(),execute,exportState,importState,
    copySelected,pasteFromClipboard,saveSelected,readCatalogue,whenReady:()=>queue,selectionBounds:()=>bbox(state.selection),
    destroy(){destroyed=true;for(const [event,fn]of [['pointerdown',onPointer],['dblclick',doubleClick],['copy',onCopy],['paste',onPaste],['keydown',onKey]])element.removeEventListener(event,fn);plane.remove();outline.remove();rubber.remove();frames.clear();}};
 }
 global.PaperFigureGroupCanvas={createCanvas,catalogueStorageKey:STORE};
})(window);
