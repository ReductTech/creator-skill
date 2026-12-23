// ../Shuku/frontend/src/features/authoring/visual-editor/preview/LocalCoursePreview.tsx
import { forwardRef, useMemo, useEffect, useRef, useCallback } from "react";

// ../Shuku/frontend/src/features/authoring/visual-editor/pdf-layout/authoringFonts.ts
var AUTHORING_FONTS_BASE = "/authoring-fonts/";
var listed;
var bytes = /* @__PURE__ */ new Map();
var valid = (face) => !!face && typeof face.family === "string" && Number.isInteger(face.weight) && typeof face.file === "string" && /^[\w.-]+\.woff2$/.test(face.file) && typeof face.sha256 === "string" && /^[0-9a-f]{64}$/.test(face.sha256) && typeof face.unicode_range === "string" && /^U\+[0-9A-F]/.test(face.unicode_range);
function authoringFontList(fetcher = (url) => fetch(url)) {
  if (listed) return listed;
  const pending = (async () => {
    const response = await fetcher(AUTHORING_FONTS_BASE + "fonts.json");
    if (!response.ok) return [];
    let value;
    try {
      value = await response.json();
    } catch {
      return [];
    }
    return value?.schema === 1 && Array.isArray(value.faces) ? value.faces.filter(valid) : [];
  })();
  listed = pending;
  pending.catch(() => {
    if (listed === pending) listed = void 0;
  });
  return pending;
}
var hex = (buffer) => [...new Uint8Array(buffer)].map((b) => b.toString(16).padStart(2, "0")).join("");
function authoringFontBytes(face, fetcher = (url) => fetch(url)) {
  let value = bytes.get(face.sha256);
  if (!value) {
    value = (async () => {
      const response = await fetcher(AUTHORING_FONTS_BASE + face.file);
      if (!response.ok) throw new Error("authoring font unavailable: " + face.file);
      const data2 = await response.arrayBuffer();
      if (hex(await crypto.subtle.digest("SHA-256", data2)) !== face.sha256) throw new Error("authoring font differs from its list: " + face.file);
      return data2;
    })();
    bytes.set(face.sha256, value);
    value.catch(() => {
      if (bytes.get(face.sha256) === value) bytes.delete(face.sha256);
    });
  }
  return value;
}
function authoringFontRanges(range) {
  return range.split(",").flatMap((part) => {
    const m = part.trim().match(/^U\+([0-9A-F]+)(?:-([0-9A-F]+))?$/i);
    return m ? [[parseInt(m[1], 16), parseInt(m[2] ?? m[1], 16)]] : [];
  });
}
var covers = (ranges, code) => {
  let lo = 0, hi = ranges.length - 1;
  while (lo <= hi) {
    const mid = lo + hi >> 1;
    if (code < ranges[mid][0]) hi = mid - 1;
    else if (code > ranges[mid][1]) lo = mid + 1;
    else return true;
  }
  return false;
};
var rangeCache = /* @__PURE__ */ new Map();
var rangesOf = (face) => {
  let value = rangeCache.get(face.unicode_range);
  if (!value) {
    value = authoringFontRanges(face.unicode_range).sort((a, b) => a[0] - b[0]);
    rangeCache.set(face.unicode_range, value);
  }
  return value;
};
function authoringFontUsage(cssTexts, families) {
  const used = /* @__PURE__ */ new Map();
  const declared = (block) => {
    const items = [];
    for (const match of block.matchAll(/(?:^|[{;\s])font(?:-family)?\s*:\s*([^;{}]+)/gi)) for (const item of match[1].split(",")) items.push(item.replace(/["']/g, "").replace(/!important/i, "").trim().replace(/\s+/g, " ").toLowerCase());
    return items;
  };
  for (const css of cssTexts) {
    for (const block of css.split("}")) {
      const items = declared(block);
      if (!items.length) continue;
      const named = families.filter((family) => {
        const want = family.toLowerCase();
        return items.some((item) => item === want || item.endsWith(" " + want));
      });
      if (!named.length) continue;
      const weights = /* @__PURE__ */ new Set();
      for (const match of block.matchAll(/font(?:-weight)?\s*:\s*(?:italic\s+|normal\s+)?(\d{3})\b/g)) weights.add(Number(match[1]));
      if (!weights.size) weights.add(400);
      for (const family of named) {
        const set = used.get(family) ?? /* @__PURE__ */ new Set();
        for (const w of weights) set.add(w);
        used.set(family, set);
      }
    }
    if ([...used.keys()].length && /font-weight\s*:\s*700/.test(css)) for (const set of used.values()) set.add(700);
  }
  return used;
}
function authoringFontsFor(list, usage, text) {
  const codes = /* @__PURE__ */ new Set([32]);
  for (const ch of text) codes.add(ch.codePointAt(0));
  const chosen = [];
  for (const [family, weights] of usage) {
    const faces = list.filter((face) => face.family === family);
    if (!faces.length) continue;
    const available = [...new Set(faces.map((face) => face.weight))].sort((a, b) => a - b);
    for (const weight of new Set([...weights].map((w) => available.reduce((best, a) => Math.abs(a - w) < Math.abs(best - w) ? a : best, available[0])))) {
      for (const face of faces) if (face.weight === weight && !chosen.includes(face)) {
        const ranges = rangesOf(face);
        for (const code of codes) if (covers(ranges, code)) {
          chosen.push(face);
          break;
        }
      }
    }
  }
  return chosen;
}
var decoder = new TextDecoder();
async function authoringPageFonts(files, page, fetcher) {
  const list = await authoringFontList(fetcher);
  if (!list.length) return [];
  const own = Object.entries(files).filter(([path]) => path.includes("/pages/" + page + "/") && /\.(?:[jt]sx?|css)$/.test(path)).map(([path, value]) => [path, typeof value === "string" ? value : decoder.decode(value)]);
  const css = own.filter(([path]) => path.endsWith(".css")).map(([, text]) => text);
  return authoringFontsFor(list, authoringFontUsage(css, authoringFontFamilies(list)), own.map(([, text]) => text).join(""));
}
async function authoringFontData(faces, fetcher) {
  return Promise.all(faces.map(async (face) => ({ family: face.family, weight: face.weight, unicodeRange: face.unicode_range, bytes: await authoringFontBytes(face, fetcher) })));
}
var authoringFontFamilies = (list) => [...new Set(list.map((face) => face.family))];

// ../Shuku/frontend/src/features/authoring/visual-editor/preview/LocalCoursePreview.tsx
import { jsx } from "react/jsx-runtime";
async function previewFonts(build, page, persistentPlayback) {
  try {
    if (!persistentPlayback) return await authoringFontData(await authoringPageFonts(build.files, page));
    const list = await authoringFontList(), decoder2 = new TextDecoder();
    const source = Object.entries(build.files).filter(([path]) => /\.(?:[cm]?[jt]sx?|json|css)$/.test(path)).map(([, bytes2]) => decoder2.decode(bytes2)).join("\n");
    return await authoringFontData(authoringFontsFor(list, authoringFontUsage([build.css, source], authoringFontFamilies(list)), source));
  } catch {
    return null;
  }
}
var script = (source) => source.replace(/<\/script/gi, "<\\/script");
var data = (value) => JSON.stringify(value).replace(/</g, "\\u003c");
function base64(bytes2) {
  let text = "";
  for (let i = 0; i < bytes2.length; i += 16384) text += String.fromCharCode(...bytes2.subarray(i, i + 16384));
  return btoa(text);
}
var dataUrls = /* @__PURE__ */ new Map();
function fingerprint(bytes2) {
  let h1 = 2166136261, h2 = bytes2.length;
  const words = Math.floor(bytes2.length / 4), view = new DataView(bytes2.buffer, bytes2.byteOffset, bytes2.byteLength);
  for (let i = 0; i < words; i++) {
    const w = view.getUint32(i * 4, true);
    h1 = Math.imul(h1 ^ w, 16777619);
    h2 = Math.imul(h2 + w, 1540483477) ^ h2 >>> 13;
  }
  for (let i = words * 4; i < bytes2.length; i++) h1 = Math.imul(h1 ^ bytes2[i], 16777619);
  return bytes2.length + ":" + (h1 >>> 0).toString(36) + ":" + (h2 >>> 0).toString(36);
}
var sharedCache = /* @__PURE__ */ new WeakMap();
function sharedParts(build) {
  const hit = sharedCache.get(build);
  if (hit) return hit;
  const assets = {}, uuid = build.root.split("/").pop(), prefix = build.root.slice(1) + "/assets/";
  for (const [path, bytes2] of Object.entries(build.files)) if (path.startsWith(prefix)) assets["assets/" + uuid + "/" + path.slice(prefix.length)] = assetUrl(path, bytes2);
  const parts = { assets: data(assets), tailwind: script(build.tailwind), css: build.css.replace(/<\/style/gi, "<\\/style"), runtime: script(build.runtime), bridge: script(build.bridge), code: script(build.code) };
  sharedCache.set(build, parts);
  return parts;
}
function assetUrl(path, bytes2) {
  const print = fingerprint(bytes2), hit = dataUrls.get(path);
  if (hit?.fingerprint === print) return hit.url;
  const url = "data:" + mime(path) + ";base64," + base64(bytes2);
  dataUrls.set(path, { fingerprint: print, url });
  return url;
}
var mime = (path) => ({ svg: "image/svg+xml", webp: "image/webp", png: "image/png", jpg: "image/jpeg", jpeg: "image/jpeg", gif: "image/gif", mp4: "video/mp4", mp3: "audio/mpeg", woff2: "font/woff2" })[path.split(".").pop()] || "application/octet-stream";
var LocalCoursePreview = forwardRef(function LocalCoursePreview2({ build, page, nonce, onLoad, onState, viewportInteractive = false, capturePixels = false, persistentPlayback = false, reportFailure = false, inspect }, ref) {
  const inner = useRef(null), callback = useRef(onState);
  callback.current = onState;
  const token = useMemo(() => crypto.randomUUID(), [build, page, nonce]);
  const attach = useCallback((node) => {
    inner.current = node;
    if (typeof ref === "function") ref(node);
    else if (ref) ref.current = node;
  }, [ref]);
  useEffect(() => {
    const receive = (event) => {
      if (event.source !== inner.current?.contentWindow) return;
      const message = event.data;
      if (message?.channel === "shuku-local-preview" && message.token === token && message.nonce === nonce && ["ready", "error"].includes(message.status)) callback.current?.(message.status, message.report);
      else if (message?.channel === "shuku-runtime-diagnostic-v1" && message.kind === "render-error") {
        callback.current?.("error", reportFailure || persistentPlayback ? message : void 0);
      }
    };
    window.addEventListener("message", receive);
    return () => window.removeEventListener("message", receive);
  }, [token, nonce, reportFailure, persistentPlayback]);
  const loaded = useCallback(() => {
    const frame = inner.current?.contentWindow;
    if (frame) void previewFonts(build, page, persistentPlayback).then((faces) => {
      if (inner.current?.contentWindow === frame) frame.postMessage({ channel: "shuku-local-fonts", token, faces }, "*");
    });
    onLoad?.();
  }, [build, page, token, onLoad, persistentPlayback]);
  const html = useMemo(() => {
    const uuid = build.root.split("/").pop(), shared = sharedParts(build);
    const captureSetup = capturePixels ? "(()=>{globalThis.__SHUKU_CAPTURE_PIXELS__=true;const original=HTMLCanvasElement.prototype.getContext;HTMLCanvasElement.prototype.getContext=function(type,options){return original.call(this,type,/^(webgl2?|experimental-webgl)$/.test(type)?{...options,preserveDrawingBuffer:true}:options)}})();" : "";
    const boot = `globalThis.__SHUKU_VISUAL_BOOT__={nonce:${data(nonce)}};globalThis.__SHUKU_LOCAL_SEARCH__=${data("?" + new URLSearchParams({ page, mode: build.mode, scenedeckCapture: "1", shukuViewer: "1" }))};globalThis.__SHUKU_COURSE_ID__=${data(uuid)};globalThis.__SHUKU_ASSET_URLS__=${shared.assets};globalThis.__SHUKU_OFFLINE_ASSET__=key=>{if(!globalThis.__SHUKU_ASSET_URLS__[key])throw Error('\u672C\u5730\u7D20\u6750\u7F3A\u5931');return globalThis.__SHUKU_ASSET_URLS__[key]};`;
    const settle = inspect ? `fonts.then(()=>(${script(inspect.source)})(document,${data(inspect.argument)})).then(report=>sendReady(report),()=>sendReady(null))` : `fonts.then(()=>sendReady(${persistentPlayback ? "{page:scene}" : "undefined"}))`;
    const observe = `(()=>{
   let failed=false,styleFailed=false,readyPage=null,requestedPage=${persistentPlayback ? data(page) : "null"};
   const send=(status,report)=>parent.postMessage({channel:'shuku-local-preview',token:${data(token)},nonce:${data(nonce)},status,report},'*');
   const stylesReady=()=>!globalThis.__SHUKU_STYLE_STATE__||globalThis.__SHUKU_STYLE_STATE__.status==='ready';
   let failedScene=null;
   const sendReady=report=>{
    if(failed||styleFailed||!stylesReady()){readyPage=null;return;}
    if(failedScene||(${persistentPlayback ? "true" : "false"}&&requestedPage!==readyPage))return;
    send('ready',report);
   };
   const sceneError=scene=>{
    if(scene===failedScene||scene!==requestedPage)return;
    failedScene=scene;readyPage=null;
    send('error',{kind:'render-error',page:scene});
   };
   const error=report=>{if(!failed){failed=true;send('error',report)}};
   ${reportFailure ? `const report=(kind,value)=>({kind,name:value?.name,message:String(value?.message??value??'').slice(0,2000)});
   addEventListener('error',event=>{
    const resource=event.target?.getAttribute?.('src')||event.target?.getAttribute?.('href');
    if(resource&&!failed&&document.getElementById('root')?.childElementCount)return;
    error(resource?report('resource-error',resource):report('uncaught-error',event.error||event.message));
   },true);
   addEventListener('unhandledrejection',event=>error(report('unhandled-rejection',event.reason)));` : `const runtimeError=()=>{
       const scene=${persistentPlayback ? "document.querySelector('#root [data-scene-id]')?.getAttribute('data-scene-id')" : "null"};
       if(scene)sceneError(scene);else error();
      };
      addEventListener('error',runtimeError);addEventListener('unhandledrejection',runtimeError);`}
   let received=false;
   const fonts=new Promise(resolve=>{addEventListener('message',event=>{
    const m=event.data;
    if(event.source!==parent||m?.channel!=='shuku-local-fonts'||m.token!==${data(token)})return;
    if(!Array.isArray(m.faces)){error(${reportFailure ? "{kind:'font-error',message:'\u672A\u80FD\u8BFB\u53D6\u8BFE\u4EF6\u4F7F\u7528\u7684\u5B57\u4F53\u6587\u4EF6\u3002'}" : ""});return;}
    if(received)return;received=true;
    Promise.all(m.faces.map(f=>new FontFace(f.family,f.bytes,{weight:String(f.weight),style:'normal',unicodeRange:f.unicodeRange}).load().then(face=>document.fonts.add(face)))).then(resolve,${reportFailure ? "cause=>error(report('font-error',cause))" : "()=>error()"});
   })});
   const root=document.getElementById('root');
   const sceneId=()=>root.querySelector('[data-scene-id]')?.getAttribute('data-scene-id');
   const check=()=>{
    if(!stylesReady())return;
    const scene=sceneId();
    const expected=${persistentPlayback ? "requestedPage" : data(page)};
    if(${data(build.mode)}==='ppt'&&(!scene||(expected&&scene!==expected)))return;
    // The React boundary is keyed by scene. Only a frame-level failure is
    // permanent. Ignore the outgoing DOM until the selected scene is mounted.
    if(root.querySelector('[data-course-error]')){
     ${persistentPlayback ? "sceneError(scene);" : `error(${reportFailure ? "{kind:'render-error'}" : ""});`}
     return;
    }
    const readyKey=${persistentPlayback ? "scene" : "'initial'"};
    if(failed||failedScene||readyPage===readyKey||!root.children.length||root.querySelector('[data-capture-ready="false"]'))return;
    readyPage=readyKey;let settled=false;
    const go=()=>{if(settled)return;settled=true;if(failed||styleFailed||readyPage!==readyKey${persistentPlayback ? "||sceneId()!==scene" : ""})return;${settle}};
    requestAnimationFrame(go);setTimeout(go,100);
   };
   ${persistentPlayback ? `addEventListener('message',event=>{
    const m=event.data;
    if(event.source!==parent||m?.channel!=='shuku-player-v1'||m.action!=='navigate')return;
    if(m.page!==requestedPage)failedScene=null;
    requestedPage=m.page;readyPage=null;setTimeout(check,0);
   });` : ""}
   addEventListener('shuku:styles',event=>{
    if(event.detail?.status==='error'){styleFailed=true;readyPage=null;send('error',${reportFailure ? "{kind:'style-error',message:event.detail.message}" : "undefined"});}
    if(event.detail?.status==='ready'){styleFailed=false;check();}
   });
   new MutationObserver(check).observe(root,{subtree:true,childList:true,attributes:true});setTimeout(check,0);
  })();`;
    const viewport = viewportInteractive ? `(()=>{
   const send=m=>parent.postMessage({channel:'shuku-canvas-viewport',...m},'*');
   const canScroll=(target,x,y)=>{
    for(let node=target instanceof Element?target:null;node&&node!==document.body&&node!==document.documentElement;node=node.parentElement){
     const style=getComputedStyle(node);
     if(/auto|scroll|overlay/.test(style.overflowY)&&((y<0&&node.scrollTop>0)||(y>0&&node.scrollTop+node.clientHeight<node.scrollHeight-1)))return true;
     if(/auto|scroll|overlay/.test(style.overflowX)&&((x<0&&node.scrollLeft>0)||(x>0&&node.scrollLeft+node.clientWidth<node.scrollWidth-1)))return true;
    }
    return false;
   };
   addEventListener('wheel',e=>{
    if(e.defaultPrevented)return;
    const factor=e.deltaMode===1?16:e.deltaMode===2?innerHeight:1;
    if(e.ctrlKey||e.metaKey){e.preventDefault();send({action:'zoom',x:e.clientX,y:e.clientY,delta:e.deltaY*factor});return;}
    let x=e.deltaX*factor,y=e.deltaY*factor;if(e.shiftKey&&!x){x=y;y=0;}
    if(canScroll(e.target,x,y))return;
    e.preventDefault();send({action:'scroll',x,y});
   },{passive:false});
  })();` : "";
    const stageCss = "html,body,#root{margin:0;width:100%;height:100%}";
    return `<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="Content-Security-Policy" content="default-src 'none';script-src 'unsafe-inline';style-src 'unsafe-inline' data:;img-src data: blob: https:;font-src data:;media-src data: blob:;connect-src data:"><style type="text/tailwindcss">@import "tailwindcss";${stageCss}${shared.css}</style></head><body><div id="root"></div><script>${script(boot + captureSetup + observe + viewport)}<\/script><script>${shared.tailwind}<\/script><script>${shared.runtime}<\/script><script>${shared.bridge}<\/script><script>${shared.code}<\/script></body></html>`;
  }, [build, page, nonce, token, viewportInteractive, capturePixels, inspect, persistentPlayback, reportFailure]);
  return /* @__PURE__ */ jsx("iframe", { ref: attach, title: "\u672C\u5730\u6F14\u793A\u9884\u89C8", width: capturePixels ? 1600 : void 0, height: capturePixels ? 900 : void 0, sandbox: "allow-scripts", srcDoc: html, onLoad: loaded }, token);
});
export {
  LocalCoursePreview
};
