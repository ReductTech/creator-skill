import {C} from './scene';

// Each SVG gets a shadow tree: no page CSS or sibling CSS/IDs can alter it.
// FontFace must live on document.fonts; names are unique per asset and subset.
const fonts = new Map<string, Promise<FontFace>>();
function familyName(value: string) {return value.trim().replace(/^['"]|['"]$/g,'');}
function rewriteFamilies(value: string, names: Map<string,string>) {
  return value.split(',').map(part => names.has(familyName(part)) ? `"${names.get(familyName(part))}"` : part).join(',');
}
export async function mountSVG(host: HTMLElement, source: string, assetId: string, instanceId: string, sourceId: string) {
  const text=C.namespaceSVG(source,instanceId,sourceId);
  const root=new DOMParser().parseFromString(text,'image/svg+xml').documentElement;
  const original=new DOMParser().parseFromString(source,'image/svg+xml').documentElement;
  const originalNodes=[original,...original.querySelectorAll('*')],displayNodes=[root,...root.querySelectorAll('*')];
  originalNodes.forEach((el,i)=>{if(el.id)displayNodes[i]?.setAttribute('data-pf-source-element-id',el.id);});
  const names=new Map<string,string>(), pending: Promise<FontFace>[]=[];
  const sheets=[...root.querySelectorAll('style')].map(el=>{
    const sheet=new CSSStyleSheet(); sheet.replaceSync(el.textContent||''); return {el,sheet};
  });
  for(const {sheet} of sheets) for(const rule of [...sheet.cssRules]) if(rule instanceof CSSFontFaceRule) {
    const old=familyName(rule.style.getPropertyValue('font-family'));
    const name=names.get(old)||`pf-${assetId}-${names.size}`; names.set(old,name);
    const src=rule.style.getPropertyValue('src');
    const descriptors: FontFaceDescriptors={};
    for(const [css,key] of [['font-weight','weight'],['font-style','style'],['font-stretch','stretch'],['unicode-range','unicodeRange']] as const) {
      const value=rule.style.getPropertyValue(css); if(value) descriptors[key]=value;
    }
    const key=JSON.stringify([name,src,descriptors]);
    if(!fonts.has(key)) {
      const face=new FontFace(name,src,descriptors);
      const ready=face.load().then(loaded=>{document.fonts.add(loaded); return loaded;}).catch(error=>{fonts.delete(key);throw error;});
      fonts.set(key,ready);
    }
    pending.push(fonts.get(key)!);
  }
  for(const el of [root,...root.querySelectorAll('*')]) {
    if(el.hasAttribute('font-family')) el.setAttribute('font-family',rewriteFamilies(el.getAttribute('font-family')!,names));
    const style=(el as SVGElement).style;
    if(style?.fontFamily) style.fontFamily=rewriteFamilies(style.fontFamily,names);
  }
  for(const {el,sheet} of sheets) {
    const visit=(rules: CSSRuleList) => {for(const rule of [...rules]) {
      const styled=rule as CSSStyleRule;
      if(styled.style?.fontFamily) styled.style.fontFamily=rewriteFamilies(styled.style.fontFamily,names);
      const nested=rule as CSSGroupingRule; if(nested.cssRules) visit(nested.cssRules);
    }};
    visit(sheet.cssRules); el.textContent=[...sheet.cssRules].map(r=>r.cssText).join('\n');
  }
  const shadow=host.shadowRoot || host.attachShadow({mode:'open'});
  const style=document.createElement('style');
  // Preserve explicit source overflow; a standalone SVG defaults to visible.
  if(!root.hasAttribute('overflow') && !(root as unknown as SVGElement).style.overflow)root.setAttribute('overflow','visible');
  style.textContent=':host{display:block;pointer-events:none}:host>svg{display:block!important;width:100%!important;height:100%!important;max-width:none!important;pointer-events:none}path,rect,circle,ellipse,line,polyline,polygon,text,tspan,image,use{pointer-events:visiblePainted}';
  // HTML layout rounds fractional component sizes. Keep source coordinates in
  // an inner SVG viewport so that rounding cannot rescale the artwork. The
  // outer viewport maps its actual content box to one CSS pixel per source unit.
  const box=C.validateSVG(source).box;
  root.setAttribute('x','0');root.setAttribute('y','0');
  root.setAttribute('width',String(box[2]));root.setAttribute('height',String(box[3]));
  const rootStyle=(root as unknown as SVGElement).style;
  rootStyle.setProperty('width',`${box[2]}px`,'important');
  rootStyle.setProperty('height',`${box[3]}px`,'important');
  rootStyle.setProperty('max-width','none','important');
  const displayViewport=document.createElementNS('http://www.w3.org/2000/svg','svg');
  displayViewport.setAttribute('data-pf-display-viewport','source-units');
  displayViewport.setAttribute('viewBox',`0 0 ${box[2]} ${box[3]}`);
  displayViewport.setAttribute('overflow','visible');
  displayViewport.append(document.importNode(root,true));
  shadow.replaceChildren(style,displayViewport);
  const viewportReady=new Promise<void>(resolve=>{
    const observer=new ResizeObserver(entries=>{
      const {width,height}=entries[0].contentRect;
      if(width>0&&height>0){
        displayViewport.setAttribute('viewBox',`0 0 ${width} ${height}`);
        observer.disconnect();resolve();
      }else if(!host.isConnected){observer.disconnect();resolve();}
    });
    observer.observe(host);
  });
  await Promise.all([...pending,viewportReady]);
  await Promise.all([...shadow.querySelectorAll('image')].map(async node=>{
    const image=new Image(); image.src=node.getAttribute('href')||node.getAttributeNS('http://www.w3.org/1999/xlink','href')||'';
    await image.decode();
  }));
}
