/* PaperFigure component clipboard v1. Static SVGs, no dependency on an Agent or framework. */
(function (global) {
  'use strict';
  const TYPE = 'paperfigure.component', VERSION = 1, MAX = 20 * 1024 * 1024;
  const SVG_NS = 'http://www.w3.org/2000/svg';
  let programmaticCopy = false;
  class ComponentError extends Error {
    constructor(code, message) { super(message); this.code = code; }
  }
  const fail = (code, message) => { throw new ComponentError(code, message); };
  const editable = el => !!(el && el.closest && el.closest('input,textarea,select,[contenteditable="true"]'));
  const cssEscape = value => global.CSS && CSS.escape ? CSS.escape(value) : value.replace(/[^\w-]/g, '\\$&');
  const reEscape = value => value.replace(/[.*+?^${}()|[\]\\]/g, '\\$&');
  const primaryFamily = value => (value || '').split(',')[0].trim().replace(/^['"]|['"]$/g, '');
  function svgDocument(source) {
    if (typeof source !== 'string' || !source.trim() || source.length > MAX) fail('INVALID_SVG', 'SVG为空或超过20 MB限制。');
    if (/<!DOCTYPE|<!ENTITY/i.test(source)) fail('UNSUPPORTED_SVG', '组件含不支持的文档声明。');
    const doc = new DOMParser().parseFromString(source, 'image/svg+xml');
    if (doc.querySelector('parsererror') || doc.documentElement.localName !== 'svg' || doc.documentElement.namespaceURI !== SVG_NS)
      fail('INVALID_SVG', '组件不是有效的独立SVG。');
    return doc;
  }
  function urls(value) {
    return [...value.matchAll(/url\(\s*(['"]?)(.*?)\1\s*\)/g)].map(m => m[2].trim());
  }
  function validateSVG(source) {
    const doc = svgDocument(source), root = doc.documentElement;
    const box = (root.getAttribute('viewBox') || '').trim().split(/[\s,]+/).map(Number);
    if (box.length !== 4 || box.some(v => !Number.isFinite(v)) || box[2] <= 0 || box[3] <= 0)
      fail('INVALID_VIEWBOX', '独立SVG必须具有有效的viewBox。');
    const ids = new Set(), refs = [], faces = new Set();
    for (const el of [root, ...root.querySelectorAll('*')]) {
      if (['script','foreignObject','iframe','object','embed','link','animate','animateTransform','animateMotion','set'].includes(el.localName))
        fail('UNSUPPORTED_SVG', '组件含不支持的活动元素：' + el.localName);
      if (el.id) { if (ids.has(el.id)) fail('DUPLICATE_ID', '源SVG自身含重复ID：' + el.id); ids.add(el.id); }
      for (const attr of [...el.attributes]) {
        if (/^on/i.test(attr.name)) fail('UNSUPPORTED_SVG', '组件含事件处理属性。');
        if (attr.localName === 'href' && attr.value && !attr.value.startsWith('#') && !attr.value.startsWith('data:'))
          fail('EXTERNAL_RESOURCE', '组件资源未内嵌：' + attr.value.slice(0, 120));
        if (attr.localName === 'href' && attr.value.startsWith('#')) refs.push(attr.value.slice(1));
        for (const url of urls(attr.value)) {
          if (url.startsWith('#')) refs.push(url.slice(1));
          else if (!url.startsWith('data:')) fail('EXTERNAL_RESOURCE', '组件样式含未内嵌资源：' + url.slice(0, 120));
        }
      }
      if (el.localName === 'style') {
        const text = el.textContent;
        if (/@import/i.test(text)) fail('EXTERNAL_RESOURCE', '组件样式使用了外部import。');
        for (const url of urls(text)) {
          if (url.startsWith('#')) refs.push(url.slice(1));
          else if (!url.startsWith('data:')) fail('EXTERNAL_RESOURCE', '字体或图片资源尚未内嵌。');
        }
        for (const block of text.matchAll(/@font-face\s*\{([^}]+)\}/gi)) {
          const family = block[1].match(/font-family\s*:\s*([^;}]+)/i);
          if (family && /src\s*:\s*url\(\s*['"]?data:/i.test(block[1])) faces.add(primaryFamily(family[1]));
        }
      }
    }
    for (const ref of refs) if (!ids.has(ref) && !ids.has(decodeURIComponent(ref))) fail('MISSING_RESOURCE', 'SVG内部引用缺失：#' + ref);
    for (const text of root.querySelectorAll('text')) {
      if (!text.textContent.trim()) continue;
      const family = primaryFamily(text.getAttribute('font-family') || root.getAttribute('font-family'));
      if (!family || !faces.has(family)) fail('FONT_NOT_EMBEDDED', '组件的文字字体未完整内嵌：' + (family || '未声明字体'));
    }
    return {doc, root, box, faces};
  }
  function payload(component) {
    if(component && component.type===TYPE && component.version===2){
      if(!global.PaperFigureGroups)fail('GROUP_PROTOCOL_UNAVAILABLE','组合协议未加载，请接入 component-groups.js。');
      try{global.PaperFigureGroups.validatePayload(component);}catch(e){fail(e.code,e.message);}
      for(const asset of Object.values(component.bundle.assets))validateSVG(asset.svg);
      return JSON.parse(JSON.stringify(component));
    }
    if (!component || typeof component.sourceComponentId !== 'string' || !component.sourceComponentId.trim())
      fail('MISSING_SOURCE', '组件缺少来源组件ID。');
    validateSVG(component.svg);
    const result = {type: TYPE, version: VERSION, sourceComponentId: component.sourceComponentId,
      name: String(component.name || '组件'), svg: component.svg};
    if (component.sourceInstanceId) result.sourceInstanceId = String(component.sourceInstanceId);
    if (component.placement) result.placement=JSON.parse(JSON.stringify(component.placement));
    if (component.suggestedSize && component.suggestedSize.every(v => Number.isFinite(v) && v > 0)) result.suggestedSize = component.suggestedSize;
    return result;
  }
  function encode(component) { return JSON.stringify(payload(component)); }
  function decode(text) {
    let value;
    try { value = JSON.parse(text); } catch (_) { fail('NOT_COMPONENT', '剪贴板中不是本组件库的组件数据。'); }
    if (!value || value.type !== TYPE || ![VERSION,2].includes(value.version)) fail('NOT_COMPONENT', '剪贴板中不是受支持的组件数据。');
    return payload(value);
  }
  function clipboardHTML(value) {
    if(value.version===2){const holder=document.createElement('div');holder.setAttribute('data-pf-group',JSON.stringify(value));return holder.outerHTML;}
    const root = svgDocument(value.svg).documentElement;
    root.setAttribute('data-pf-source-component-id', value.sourceComponentId);
    return new XMLSerializer().serializeToString(root);
  }
  function writeEvent(event, value) {
    if (!event.clipboardData) fail('CLIPBOARD_UNAVAILABLE', '浏览器没有提供剪贴板写入接口。');
    event.clipboardData.setData('text/plain', JSON.stringify(value));
    event.clipboardData.setData('text/html', clipboardHTML(value));
    event.preventDefault();
  }
  function readEvent(event) {
    const plain = event.clipboardData && event.clipboardData.getData('text/plain');
    if (plain) { try { return decode(plain); } catch (error) { if (error.code !== 'NOT_COMPONENT') throw error; } }
    const html = event.clipboardData && event.clipboardData.getData('text/html');
    const group=html && new DOMParser().parseFromString(html,'text/html').querySelector('[data-pf-group]');
    if(group)return decode(group.getAttribute('data-pf-group'));
    const root = html && new DOMParser().parseFromString(html, 'text/html').querySelector('svg[data-pf-source-component-id]');
    if (root) return payload({svg: new XMLSerializer().serializeToString(root), sourceComponentId: root.getAttribute('data-pf-source-component-id')});
    fail('NOT_COMPONENT', '请先在组件库中选中并复制一个组件。');
  }
  async function copy(component, options = {}) {
    const value = payload(component), text = JSON.stringify(value), html = clipboardHTML(value);
    let reason = '';
    try {
      if (options.writeClipboard) await options.writeClipboard({text, html});
      else {
        if (!navigator.clipboard || !navigator.clipboard.write || !global.ClipboardItem) throw new Error('当前页面不支持Clipboard API');
        await navigator.clipboard.write([new ClipboardItem({'text/plain': new Blob([text], {type:'text/plain'}), 'text/html': new Blob([html], {type:'text/html'})})]);
      }
      return {method:'clipboard-api', sourceComponentId:value.sourceComponentId};
    } catch (error) { reason = error.name === 'NotAllowedError' ? '浏览器拒绝剪贴板写入权限' : error.message; }
    let received = false, accepted = false;
    const handler = event => { try { writeEvent(event, value); received = true; } catch (_) {} };
    const old = document.activeElement, area = document.createElement('textarea');
    area.value = text; area.style.cssText = 'position:fixed;left:-10000px;top:0'; document.body.append(area); area.select();
    document.addEventListener('copy', handler, true); programmaticCopy = true;
    try { accepted = options.legacyCopy ? options.legacyCopy() : document.execCommand('copy'); }
    catch (error) { reason += '；' + error.message; }
    finally { programmaticCopy = false; document.removeEventListener('copy', handler, true); area.remove(); if (old && old.focus) old.focus(); }
    if (accepted && received) return {method:'copy-event', sourceComponentId:value.sourceComponentId};
    fail('COPY_FAILED', '复制失败：' + reason + '；备用复制也未成功。请通过localhost/HTTPS打开，或选中组件后使用Ctrl+C。');
  }
  function uniqueId() {
    if (global.crypto && crypto.randomUUID) return 'pf-instance-' + crypto.randomUUID();
    const bytes = new Uint32Array(4); if (global.crypto) crypto.getRandomValues(bytes);
    else for (let i=0;i<4;i++) bytes[i]=Math.random()*0xffffffff;
    return 'pf-instance-' + [...bytes].map(v=>v.toString(16)).join('-');
  }
  function namespaceSVG(source, instanceId, sourceId) {
    const {doc, root} = validateSVG(source), map = new Map(); let count = 0;
    for (const el of [root, ...root.querySelectorAll('[id]')]) if (el.id) map.set(el.id, instanceId + '-id-' + count++);
    const fragment = id => map.get(id) || map.get(decodeURIComponent(id)) || id;
    const rewriteURLs = text => text.replace(/url\(\s*(['"]?)#([^)'"\s]+)\1\s*\)/g, (_,q,id)=>'url(#'+fragment(id)+')');
    function selector(text) {
      for (const [oldId,newId] of map) text=text.replace(new RegExp('#'+reEscape(cssEscape(oldId))+'(?![a-zA-Z0-9_-])','g'),'#'+cssEscape(newId));
      return text;
    }
    for (const el of [root, ...root.querySelectorAll('*')]) {
      if (el.id) el.id = map.get(el.id);
      for (const attr of [...el.attributes]) {
        if (attr.localName === 'id') continue;
        let value = rewriteURLs(attr.value);
        if (attr.localName === 'href' && value.startsWith('#')) value='#'+fragment(value.slice(1));
        if (['aria-labelledby','aria-describedby'].includes(attr.localName)) value=value.split(/\s+/).map(fragment).join(' ');
        if (value !== attr.value) el.setAttributeNS(attr.namespaceURI, attr.name, value);
      }
      if (el.localName === 'style') {
        if (!global.CSSStyleSheet || !CSSStyleSheet.prototype.replaceSync) fail('CSS_UNSUPPORTED', '浏览器不支持安全的SVG样式引用重写。');
        const sheet = new CSSStyleSheet(); sheet.replaceSync(el.textContent);
        function rules(list) {
          for (const rule of [...list]) {
            if (rule.selectorText) rule.selectorText=selector(rule.selectorText);
            if (rule.style) for (const name of [...rule.style]) {
              const value=rule.style.getPropertyValue(name), changed=rewriteURLs(value);
              if (changed!==value) rule.style.setProperty(name,changed,rule.style.getPropertyPriority(name));
            }
            if (rule.cssRules) rules(rule.cssRules);
          }
        }
        rules(sheet.cssRules); el.textContent=[...sheet.cssRules].map(r=>r.cssText).join('\n');
      }
    }
    if (!root.id) root.id=instanceId+'-svg';
    root.setAttribute('data-instance-id',instanceId); root.setAttribute('data-source-component-id',sourceId);
    return new XMLSerializer().serializeToString(doc.documentElement);
  }
  function bindLibrary(root, registry, options = {}) {
    const records = registry instanceof Map ? registry : new Map(registry.map(r=>[r.sourceComponentId,r]));
    let selected = null;
    const status = (kind,message) => options.onStatus && options.onStatus(kind,message);
    function select(id) {
      selected=records.get(id) || null;
      root.querySelectorAll('[data-clip-source]').forEach(el=>{ const on=el.dataset.clipSource===id; el.classList.toggle('pf-source-selected',on); el.setAttribute('aria-selected',String(on)); });
      if (options.copyButton) options.copyButton.disabled=!selected;
      status('info',selected ? '已选择：'+selected.name+'。可点击复制组件或按Ctrl+C。' : '请先选择组件。');
      return selected;
    }
    const click = event => { const el=event.target.closest('[data-clip-source]'); if (el && root.contains(el)) { select(el.dataset.clipSource); el.focus({preventScroll:true}); } };
    const onCopy = event => {
      if (programmaticCopy || !event.isTrusted || !selected || editable(event.target)) return;
      if (!root.contains(document.activeElement) && document.activeElement!==options.copyButton) return;
      if (global.getSelection && getSelection().toString()) return;
      try { writeEvent(event,payload(selected)); status('success','已复制组件，可切换到目标画布后按Ctrl+V。'); }
      catch(error) { event.preventDefault(); status('error',error.message); }
    };
    const button = async () => {
      if (!selected) { status('error','请先选择组件。'); return; }
      if (options.copyButton) options.copyButton.disabled=true; status('info','正在复制…');
      try { await copy(selected,options.clipboardOptions || {}); status('success','已复制组件，可切换到目标画布后按Ctrl+V。'); }
      catch(error) { status('error',error.message); }
      finally { if (options.copyButton) options.copyButton.disabled=!selected; }
    };
    root.addEventListener('click',click); document.addEventListener('copy',onCopy);
    if (options.copyButton) options.copyButton.addEventListener('click',button);
    return {select, getSelected:()=>selected, copySelected:button, destroy(){ root.removeEventListener('click',click); document.removeEventListener('copy',onCopy); if(options.copyButton)options.copyButton.removeEventListener('click',button); }};
  }
  function createLegacyCanvas(element, options = {}) {
    element.classList.add('pf-canvas');element.tabIndex=0;
    const instances=new Map();let selected=null,z=0,pasteCount=0,pointer=null;
    const status=(kind,message)=>options.onStatus && options.onStatus(kind,message);
    const change=()=>{ if(options.onChange)options.onChange(getInstances()); element.dispatchEvent(new CustomEvent('pf:change',{detail:getInstances()})); };
    const getInstances=()=>[...instances.values()].map(r=>({instanceId:r.instanceId,sourceComponentId:r.sourceComponentId,name:r.name,x:r.x,y:r.y,width:r.width,height:r.height,svg:r.svg,sourceSvg:r.sourceSvg}));
    function select(id) {
      selected=instances.has(id)?id:null;
      for (const r of instances.values()) r.host.classList.toggle('pf-instance-selected',r.instanceId===selected);
      if (selected) instances.get(selected).host.style.zIndex=++z;
      change();return selected;
    }
    function update(r) { Object.assign(r.host.style,{left:r.x+'px',top:r.y+'px',width:r.width+'px',height:r.height+'px'}); }
    function remove(id=selected) {
      const r=instances.get(id);if(!r)return false;r.host.remove();instances.delete(id);if(selected===id)selected=null;
      change();status('success','已删除实例。');element.focus({preventScroll:true});return true;
    }
    function move(id,x,y) { const r=instances.get(id);if(!r)return;r.x=Math.max(0,x);r.y=Math.max(0,y);update(r);change(); }
    function resize(id,width,height) { const r=instances.get(id);if(!r)return;r.width=Math.max(12,width);r.height=Math.max(8,height);update(r);change(); }
    async function ready(frame) {
      const doc=frame.contentDocument;if(!doc || !doc.querySelector('svg'))fail('PASTE_RENDER_FAILED','目标页没有成功加载SVG。');
      doc.querySelector('svg').getBoundingClientRect();await doc.fonts.ready;
      for (const text of doc.querySelectorAll('text')) if(text.textContent.trim()) {
        const family=primaryFamily(text.getAttribute('font-family'));
        const faces=await doc.fonts.load('14px "'+family+'"',text.textContent);
        if(!faces.length || faces.some(f=>f.status!=='loaded'))fail('FONT_LOAD_FAILED','粘贴字体加载失败，实例未保留。');
      }
      await Promise.all([...doc.querySelectorAll('image')].map(node=>new Promise((resolve,reject)=>{
        const image=new frame.contentWindow.Image();image.onload=resolve;image.onerror=()=>reject(new ComponentError('IMAGE_LOAD_FAILED','粘贴图片资源加载失败。'));
        image.src=node.getAttribute('href') || node.getAttributeNS('http://www.w3.org/1999/xlink','href');
      })));
    }
    async function add(component) {
      const value=payload(component), checked=validateSVG(value.svg), id=uniqueId(), svg=namespaceSVG(value.svg,id,value.sourceComponentId);
      const ratio=checked.box[3]/checked.box[2];let width=(value.suggestedSize || [])[0] || options.initialWidth || Math.min(480,Math.max(120,checked.box[2]*4));
      let height=(value.suggestedSize || [])[1] || width*ratio;
      const host=document.createElement('div');host.className='pf-instance';host.dataset.instanceId=id;host.dataset.sourceComponentId=value.sourceComponentId;
      host.setAttribute('aria-label',value.name+'实例');host.tabIndex=0;
      const frame=document.createElement('iframe');frame.className='pf-instance-frame';frame.title=value.name;frame.setAttribute('sandbox','allow-same-origin');frame.tabIndex=-1;
      const handle=document.createElement('button');handle.className='pf-resize pf-control';handle.type='button';handle.setAttribute('aria-label','缩放组件');
      const del=document.createElement('button');del.className='pf-delete pf-control';del.type='button';del.textContent='×';del.setAttribute('aria-label','删除组件');del.addEventListener('click',e=>{e.stopPropagation();remove(id);});
      host.append(frame,handle,del);element.append(host);
      const r={instanceId:id,sourceComponentId:value.sourceComponentId,name:value.name,sourceSvg:value.svg,svg,host,frame,
        x:pointer?pointer.x:35+(pasteCount%8)*25,y:pointer?pointer.y:35+(pasteCount%8)*25,width,height};pasteCount++;update(r);
      const loaded=new Promise((resolve,reject)=>{const timer=setTimeout(()=>reject(new ComponentError('PASTE_TIMEOUT','SVG资源加载超时，粘贴未成功。')),10000);
        frame.addEventListener('load',()=>{ready(frame).then(()=>{clearTimeout(timer);resolve();},error=>{clearTimeout(timer);reject(error);});},{once:true});});
      frame.srcdoc='<!doctype html><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; style-src \'unsafe-inline\'; font-src data:; img-src data:; base-uri \'none\'; form-action \'none\'"><style>html,body{margin:0;width:100%;height:100%;background:transparent;overflow:hidden}svg{display:block;width:100%;height:100%}</style>'+svg;
      try { await loaded; } catch(error) {host.remove();throw error;}
      instances.set(id,r);select(id);host.focus({preventScroll:true});
      host.addEventListener('pointerdown',event=>{
        if(event.button!==0 || event.target.closest('.pf-delete'))return;
        event.preventDefault();select(id);host.focus({preventScroll:true});host.setPointerCapture(event.pointerId);
        const resizing=!!event.target.closest('.pf-resize'),start={px:event.clientX,py:event.clientY,x:r.x,y:r.y,w:r.width,h:r.height};
        function drag(e){const dx=e.clientX-start.px,dy=e.clientY-start.py;
          if(resizing){const factor=Math.max(.05,1+(Math.abs(dx/start.w)>=Math.abs(dy/start.h)?dx/start.w:dy/start.h));resize(id,start.w*factor,start.h*factor);}
          else move(id,start.x+dx,start.y+dy);
        }
        function end(){host.removeEventListener('pointermove',drag);host.removeEventListener('pointerup',end);host.removeEventListener('pointercancel',end);}
        host.addEventListener('pointermove',drag);host.addEventListener('pointerup',end);host.addEventListener('pointercancel',end);
      });
      status('success','已粘贴新实例，可拖动、缩放或按Delete删除。');return getInstances().find(v=>v.instanceId===id);
    }
    const paste=event=>{if(editable(event.target))return;event.preventDefault();let value;
      try{value=readEvent(event);}catch(error){status('error',error.message);return;}
      status('info','正在加载组件资源…');add(value).catch(error=>status('error',error.message));};
    const key=event=>{if(editable(event.target))return;if((event.key==='Delete' || event.key==='Backspace')&&selected){event.preventDefault();remove();}};
    const onCopy=event=>{if(programmaticCopy || !event.isTrusted || !selected || editable(event.target))return;
      try{const r=instances.get(selected);writeEvent(event,payload({svg:r.sourceSvg,sourceComponentId:r.sourceComponentId,name:r.name,sourceInstanceId:r.instanceId,suggestedSize:[r.width,r.height]}));status('success','已复制选中实例。');}
      catch(error){event.preventDefault();status('error',error.message);}};
    element.addEventListener('paste',paste);element.addEventListener('keydown',key);element.addEventListener('copy',onCopy);
    element.addEventListener('pointerdown',event=>{if(!event.target.closest('.pf-instance')){const rect=element.getBoundingClientRect();pointer={x:event.clientX-rect.left,y:event.clientY-rect.top};select(null);element.focus({preventScroll:true});}});
    return {add,select,move,resize,remove,getInstances,getSelectedId:()=>selected,
      async pasteFromClipboard(){try{if(!navigator.clipboard || !navigator.clipboard.readText)fail('CLIPBOARD_UNAVAILABLE','请点击画布后使用Ctrl+V。');await add(decode(await navigator.clipboard.readText()));}catch(error){status('error',error.message);}},
      destroy(){element.removeEventListener('paste',paste);element.removeEventListener('keydown',key);element.removeEventListener('copy',onCopy);for(const r of instances.values())r.host.remove();instances.clear();}};
  }
  function createCanvas(element,options={}){
    return global.PaperFigureGroupCanvas && !options.legacy ? global.PaperFigureGroupCanvas.createCanvas(element,options) : createLegacyCanvas(element,options);
  }
  global.PaperFigureClipboard={version:VERSION,supportedVersions:[1,2],ComponentError,validateSVG,encode,decode,copy,namespaceSVG,bindLibrary,createCanvas,readEvent,writeEvent};
})(window);
