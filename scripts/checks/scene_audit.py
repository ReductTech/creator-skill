"""Observe a rendered page without activating any controls."""
AUDIT = r"""kind => {
 const root=document.querySelector('[data-scene-id]')||document.body;
 const visible=e=>e.getClientRects().length&&getComputedStyle(e).visibility==='visible';
 const nodes=[...root.querySelectorAll('*')].filter(visible);
 const text=nodes.filter(e=>[...e.childNodes].some(n=>n.nodeType===3&&n.textContent.trim()));
 const controls=nodes.filter(e=>e.matches('input,button,textarea,select,[role=button],[role=slider],a[href]'));
 const name=e=>e.getAttribute('aria-label')||e.getAttribute('title')||e.innerText?.trim()||
   [...e.labels||[]].map(x=>x.innerText).join('')||
   (e.getAttribute('aria-labelledby')||'').split(' ').map(id=>document.getElementById(id)?.textContent).join('');
 const brief=e=>({tag:e.tagName.toLowerCase(),name:(name(e)||'').slice(0,60)});
 if(kind==='consistency'){
   const h=nodes.find(e=>e.matches('h1,h2,[role=heading]'));
   const rect=h?.getBoundingClientRect(), base=root.getBoundingClientRect();
   return {heading:h?{size:getComputedStyle(h).fontSize,x:Math.round(rect.left-base.left),y:Math.round(rect.top-base.top)}:null,
     fonts:[...new Set(text.map(e=>getComputedStyle(e).fontFamily))],
     sizes:[...new Set(text.map(e=>getComputedStyle(e).fontSize))],controls:controls.length};
 }
 const issues=[];
 for(const el of controls){
  if(!name(el))issues.push({...brief(el),issue:'missing-name'});
  if(!el.disabled&&el.tabIndex<0)issues.push({...brief(el),issue:'check-keyboard'});
 }
 for(const img of nodes.filter(n=>n.matches('img:not([alt])')))issues.push({...brief(img),issue:'missing-alt'});
 const rgb=s=>s.match(/^rgb\((\d+), (\d+), (\d+)\)$/)?.slice(1).map(Number);
 const light=c=>c.reduce((t,v,i)=>{const n=v/255;return t+[.2126,.7152,.0722][i]*(n<=.04045?n/12.92:((n+.055)/1.055)**2.4)},0);
 for(const el of text){
  const style=getComputedStyle(el), fg=rgb(style.color);let bg;
  for(let p=el;p;p=p.parentElement){
   const s=getComputedStyle(p);
   if(s.backgroundImage!=='none'||s.opacity!=='1')break;
   if(s.backgroundColor==='rgba(0, 0, 0, 0)')continue;
   bg=rgb(s.backgroundColor);break;
  }
  if(!bg||!fg)continue;
  const a=light(fg),b=light(bg),ratio=(Math.max(a,b)+.05)/(Math.min(a,b)+.05);
  const large=parseFloat(style.fontSize)>=(+style.fontWeight>=700?18.66:24);
  if(ratio<(large?3:4.5))issues.push({...brief(el),issue:'check-contrast',ratio:+ratio.toFixed(2)});
 }
 return {issues,controls:controls.length};
}"""

