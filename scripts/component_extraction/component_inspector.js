"use strict";
const data = JSON.parse(document.getElementById("source-data").textContent);
const byId = id => document.getElementById(id);
const ns = "http://www.w3.org/2000/svg";
const surface = byId("surface");
const primitive = new Map(data.primitives.map(p => [p.id, p]));
const sourceTitle = data.source.file.split(/[/\\]/).at(-1);
const figure = data.figure.normalization.reference_bbox_pt;
const localKey = "paperfigure-review-v1:" + data.source.figure_id;
let components = structuredClone(data.grouping.components);
let selected = new Set();
let hidden = new Set();
let active = components[0]?.component_id || "";
let focusId = "";
let preserveStoredReview = false;
const statuses = {proposed:"候选",confirmed:"已确认",rejected:"已拒绝",uncertain:"不确定"};
const live = () => components.filter(c => c.status !== "rejected");
const children = key => live().filter(c => c.parent_id === key);
const branch = key => [key, ...children(key).flatMap(c => branch(c.component_id))];
const members = component => component ? branch(component.component_id).flatMap(key =>
  components.find(c => c.component_id === key).primitive_ids) : [];
const current = () => live().find(c => c.component_id === active);
const bounds = ids => ids.length ? ids.map(id => primitive.get(id).bbox)
  .reduce((a,b) => [Math.min(a[0],b[0]),Math.min(a[1],b[1]),Math.max(a[2],b[2]),Math.max(a[3],b[3])]) : null;
function say(text) {
  byId("info").textContent = text;
}
function snapshot() {
  const rows = components.map(c => {
    const all = c.status === "rejected" ? c.primitive_ids : members(c);
    return {...c, all_primitive_ids: all, component_bbox: bounds(all),
      child_ids: children(c.component_id).map(child => child.component_id),
      source_object_ids: [...new Set(all.flatMap(id => primitive.get(id).source.object_xrefs))].sort((a,b) => a-b)};
  });
  const ids = new Set(live().flatMap(c => c.primitive_ids));
  return {schema_version:1, figure_id:data.source.figure_id,
    primitive_fingerprints:Object.fromEntries([...ids].sort().map(id => [id,primitive.get(id).fingerprint])),
    components:rows, hidden_primitive_ids:[...hidden].sort()};
}
function saveLocal() {
  if (preserveStoredReview) return false;
  try { localStorage.setItem(localKey, JSON.stringify(snapshot())); return true; }
  catch { say("浏览器本地存储不可写。请下载审核 JSON 保存。"); return false; }
}
function restore(saved) {
  if (saved.schema_version !== 1 || saved.figure_id !== data.source.figure_id ||
      !Array.isArray(saved.components)) throw Error("审核文件与当前 PDF Figure 不匹配");
  const map = new Map();
  const used = new Set();
  for (const c of saved.components) {
    const key=c.component_id;
    if (!/^component-[a-z0-9-]{8,80}$/.test(key) || map.has(key) || !Array.isArray(c.primitive_ids) ||
        typeof c.name !== "string" || !data.types.includes(c.component_type) || !Object.hasOwn(statuses,c.status))
      throw Error("组件记录无效");
    for (const id of c.primitive_ids) {
      if (!primitive.has(id)) throw Error("图元缺失 " + id);
      if (c.status === "rejected") continue;
      if (!primitive.get(id).eligible || saved.primitive_fingerprints?.[id] !== primitive.get(id).fingerprint || used.has(id))
        throw Error("图元已变化或重复归属 " + id);
      used.add(id);
    }
    map.set(key,c);
  }
  for (const c of map.values()) {
    const seen=new Set([c.component_id]);
    for (let key=c.parent_id;key;key=map.get(key).parent_id) {
      if (seen.has(key) || !map.has(key) || map.get(key).status==="rejected") throw Error("组件层级无效");
      seen.add(key);
    }
  }
  components=structuredClone(saved.components);
  hidden=new Set((saved.hidden_primitive_ids || []).filter(id => primitive.has(id)));
  active=live()[0]?.component_id || "";
  selected.clear();
}
function svg(tag, attributes) {
  const node=document.createElementNS(ns,tag);
  for (const [key,value] of Object.entries(attributes)) node.setAttribute(key,value);
  return node;
}
function rectangle(b, attributes) {
  return svg("rect",{x:b[0],y:b[1],width:Math.max(0.4,b[2]-b[0]),
      height:Math.max(0.4,b[3]-b[1]),...attributes});
}
function draw() {
  surface.replaceChildren();
  const [, , w,h]=figure;
  surface.setAttribute("viewBox",figure.join(" "));
  surface.setAttribute("width",w);
  surface.setAttribute("height",h);
  if (byId("original").checked) surface.append(svg("image",{width:w,height:h,href:data.image}));
  const numbered=[...live()].sort((a,b)=>a.component_id.localeCompare(b.component_id));
  if (byId("boxes").checked) for (const [index,entry] of numbered.entries()) {
    const box=bounds(members(entry));
    if (!box) continue;
    const highlight=entry.component_id===active;
    const node=rectangle(box,{fill:"none",stroke:highlight?"#087384":"#3799aa",
      "stroke-opacity":highlight?1:0.48,"stroke-width":highlight?2:0.8,"vector-effect":"non-scaling-stroke"});
    node.style.cursor="pointer";
    node.addEventListener("click",() => {active=entry.component_id;render();});
    surface.append(node);
    if (byId("box-labels").checked) {
      const label=svg("text",{x:box[0],y:Math.max(7,box[1]-1),fill:highlight?"#075a65":"#23465b","font-size":Math.max(5,w/120),"paint-order":"stroke","stroke":"white","stroke-width":0.6});
      label.textContent="C"+String(index+1).padStart(3,"0");
      label.style.cursor="pointer";label.addEventListener("click",()=>{active=entry.component_id;render();});surface.append(label);
    }
  }
  if (!byId("overlay").checked) return;
  for (const p of data.primitives) {
    if (hidden.has(p.id) || (!p.eligible && !byId("technical").checked)) continue;
    const focus=selected.has(p.id) || focusId===p.id;
    const attrs={fill:"none",stroke:focus?"#e3791a":p.eligible?"#4940a6":"#596579",
      "stroke-opacity":focus?1:0.42,"stroke-width":focus?2:0.75,"vector-effect":"non-scaling-stroke",
      "pointer-events":"stroke"};
    const node=p.outline?svg("path",{d:p.outline,...attrs}):rectangle(p.bbox,attrs);
    node.style.cursor="pointer";
    node.addEventListener("click",event => {
      event.stopPropagation();
      focusId=p.id;
      if (event.shiftKey) selected.has(p.id)?selected.delete(p.id):p.eligible&&selected.add(p.id);
      render();
    });
    surface.append(node);
  }
}
function memberRow(id) {
  const p=primitive.get(id);
  const row=document.createElement("div");
  row.className="member";
  const check=document.createElement("input");
  check.type="checkbox";check.checked=selected.has(id);check.disabled=!p.eligible;
  check.setAttribute("aria-label","选择 "+id);
  check.addEventListener("change",() => {check.checked?selected.add(id):selected.delete(id);draw();});
  const label=document.createElement("button");
  label.textContent=id+" · "+p.kind+(p.text?" · "+p.text:"");
  label.addEventListener("click",() => {focusId=id;render();});
  const toggle=document.createElement("button");
  toggle.textContent=hidden.has(id)?"显示":"隐藏";
  toggle.setAttribute("aria-label",toggle.textContent+" "+id);
  toggle.addEventListener("click",() => {
    hidden.has(id)?hidden.delete(id):hidden.add(id);
    saveLocal();render();
  });
  row.append(check,label,toggle);
  return row;
}
function render() {
  const entry=current();
  byId("component").replaceChildren(new Option("全部可分组图元",""),...live().map(c =>
    new Option(statuses[c.status]+" · "+c.name+" · "+c.component_id,c.component_id)));
  byId("component").value=active;
  byId("component-name").value=entry?.name||"";
  byId("component-name").disabled=!entry;
  byId("type").disabled=!entry;
  byId("type").value=entry?.component_type||"Other";
  byId("confirm").disabled=!entry;
  byId("reject").disabled=!entry;
  const family=byId("hierarchy");family.replaceChildren();
  if(entry) {
    const line=document.createElement("div");line.textContent="完整ID："+entry.component_id+"；直接成员："+entry.primitive_ids.length+"；含下级："+members(entry).length;family.append(line);
    const addLink=(prefix,key)=>{const node=document.createElement("button");const c=live().find(x=>x.component_id===key);node.textContent=prefix+(c?.name||key);node.addEventListener("click",()=>{active=key;render();});family.append(node);};
    if(entry.parent_id)addLink("父级：",entry.parent_id);
    for(const c of children(entry.component_id))addLink("子级：",c.component_id);
  }
  const query=byId("primitive-search").value.toLowerCase().trim();
  const ids=query?data.primitives.filter(p=>[p.id,p.kind,p.text].some(s=>s?.toLowerCase().includes(query))).map(p=>p.id):
    entry?members(entry):data.primitives.filter(p=>p.eligible).map(p=>p.id);
  const displayed=[...new Set([...ids,...selected])];
  byId("members").replaceChildren(...displayed.map(memberRow));
  byId("direct").replaceChildren(new Option("选择图元查看数据",""),...displayed.map(id=>new Option(id,id)));
  if (displayed.includes(focusId)) byId("direct").value=focusId;
  byId("primitive-detail").textContent=focusId?JSON.stringify(primitive.get(focusId),null,2):"";
  draw();
}
function cleanEmpty() {
  let empty;
  while ((empty=live().find(c=>!c.primitive_ids.length&&!children(c.component_id).length))) {
    components=components.filter(c=>c!==empty);
  }
}
function markForReview(component) {
  for (let c=component;c;c=live().find(p=>p.component_id===c.parent_id)) c.status="proposed";
}
function makeComponent(parts, template, parent=null) {
  const key=template && !components.some(c=>c.component_id===template.component_id)
    ?template.component_id:"component-"+crypto.randomUUID();
  for (const c of live()) {
    if (c.primitive_ids.some(id=>parts.includes(id))) {
      c.primitive_ids=c.primitive_ids.filter(id=>!parts.includes(id));
      markForReview(c);
    }
  }
  components.push({component_id:key,name:template?.name||"新组件",component_type:template?.component_type||"Other",
    primitive_ids:[...parts].sort(),parent_id:parent,status:"proposed",
    grouping_confidence:template?.grouping_confidence??null,
    grouping_evidence:template?.grouping_evidence||["manual_edit"]});
  cleanEmpty();
  active=key;selected.clear();saveLocal();render();
}
byId("identity").textContent=sourceTitle+" · 第 "+data.source.page+" 页 · "+figure[2].toFixed(1)+" × "+figure[3].toFixed(1)+" pt";
byId("type").append(...data.types.map(t=>new Option(t,t)));
byId("alternative").append(new Option("选择候选分组",""),...data.grouping.alternatives.map((c,index)=>
  new Option(c.name+" · "+c.primitive_ids.join(", "),String(index))));
try {
  const saved=localStorage.getItem(localKey);
  if (saved) {restore(JSON.parse(saved));say("已恢复本地审核");}
} catch (error) {preserveStoredReview=true;say(error.message+"，原审核记录仍保留。请下载本次审核 JSON。");}
for (const key of ["original","overlay","boxes","box-labels","technical"]) byId(key).addEventListener("change",draw);
byId("clear-hidden").addEventListener("click",() => {hidden.clear();saveLocal();render();});
byId("clear-selection").addEventListener("click",() => {selected.clear();render();});
byId("component").addEventListener("change",event=>{active=event.target.value;render();});
byId("direct").addEventListener("change",event=>{focusId=event.target.value;render();});
byId("primitive-search").addEventListener("input",render);
byId("component-name").addEventListener("change",event=>{
  if (current()) current().name=event.target.value||"未命名组件";
  saveLocal();render();
});
byId("type").addEventListener("change",event=>{
  if (current()) current().component_type=event.target.value;
  saveLocal();render();
});
byId("confirm").addEventListener("click",()=>{
  if (!current()) return;
  for (const c of live()) if (branch(active).includes(c.component_id)) c.status="confirmed";
  saveLocal();render();say("已确认当前组件及下级");
});
byId("reject").addEventListener("click",()=>{
  const c=current();
  if (!c) return;
  for (const child of children(active)) child.parent_id=c.parent_id;
  markForReview(live().find(p=>p.component_id===c.parent_id));
  c.status="rejected";active="";saveLocal();render();say("已拒绝分组");
});
byId("merge").addEventListener("click",()=>{
  if (selected.size<2) return say("请勾选至少两个图元");
  makeComponent([...selected]);say("已合并所选图元");
});
byId("split").addEventListener("click",()=>{
  const c=current();
  const parts=c?.primitive_ids.filter(id=>selected.has(id))||[];
  if (!parts.length || parts.length===c.primitive_ids.length) return say("请勾选当前组件直接所属图元的一个子集");
  makeComponent(parts,{name:c.name+" · 拆分",component_type:c.component_type},c.parent_id);
  say("已拆出独立组件");
});
byId("apply").addEventListener("click",()=>{
  const value=byId("alternative").value;
  if (value==="") return;
  const candidate=data.grouping.alternatives[Number(value)];
  makeComponent(candidate.primitive_ids,candidate);say("候选已应用，待确认");
});
byId("save").addEventListener("click",()=>{
  saveLocal();
  const url=URL.createObjectURL(new Blob([JSON.stringify(snapshot(),null,2)],{type:"application/json"}));
  const link=document.createElement("a");link.href=url;link.download="component-review.json";link.click();
  setTimeout(()=>URL.revokeObjectURL(url),1000);say("已下载审核 JSON");
});
byId("load").addEventListener("change",async event=>{
  try {
    if (event.target.files.length) {
      restore(JSON.parse(await event.target.files[0].text()));saveLocal();render();say("已恢复审核 JSON");
    }
  } catch (error) {say(error.message);}
  event.target.value="";
});
render();
