import {toPng} from 'html-to-image';

// Run inside the existing opaque frame. Never grant the parent DOM access.
window.addEventListener('message',async event=>{
  const {channel,page}=event.data??{};
  const port=event.ports[0];
  if (event.source!==parent || channel!=='creator-capture' || !port) return;
  const current=()=>document.querySelector('[data-scene-id]')?.getAttribute('data-scene-id');
  try {
    if (page!==current()) throw Error();
    await document.fonts.ready;
    const screenshot=await toPng(document.getElementById('root'),{
      width:1600,height:900,pixelRatio:1,backgroundColor:'#fff',skipFonts:true
    });
    if (page!==current()) throw Error();
    port.postMessage({screenshot});
  } catch { port.postMessage({error:'无法捕获当前页面，请检查素材加载后重试。'}); }
  finally { port.close(); }
});
