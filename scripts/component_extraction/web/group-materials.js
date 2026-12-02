(function(global){
 'use strict';
 const key=PaperFigureGroupCanvas.catalogueStorageKey;
 function download(name,data){const a=document.createElement('a');a.download=name;a.href=URL.createObjectURL(new Blob([JSON.stringify(data,null,2)],{type:'application/json'}));a.click();setTimeout(()=>URL.revokeObjectURL(a.href),1000);}
 function renderMaterials(container,catalogue,options={}){
  container.replaceChildren();const previews=[];
  for(const d of Object.values(catalogue.definitions||{})){
   const card=document.createElement('article');card.className='pf-material-card';card.dataset.groupDefinitionId=d.definition_id;
   const title=document.createElement('h3');title.textContent=d.name;
   const info=document.createElement('small');info.textContent=d.component_count+' 个子组件 · 父级组合 '+d.definition_id;
   const origin=document.createElement('small');origin.textContent='来源组合 '+d.source_group_id+'；来源实例 '+(d.source_instance_ids||[]).join('、');
   const preview=document.createElement('div');preview.className='pf-material-preview';preview.setAttribute('aria-label',d.name+'组合预览');
   const list=document.createElement('ul');list.className='pf-material-list';
   for(const n of d.hierarchy){const li=document.createElement('li');let level=0,p=n.parent_id;while(p){level++;p=d.hierarchy.find(x=>x.id===p)?.parent_id;}
    li.textContent='层级 '+level+' · '+n.kind+' · '+n.name+(n.source_component_id?' · 来源 '+n.source_component_id:'');list.append(li);}
   const copy=document.createElement('button');copy.type='button';copy.textContent=options.onLoad?'创建独立实例':'复制组合';
   const canvas=PaperFigureClipboard.createCanvas(preview,{readOnly:true});previews.push(canvas);
   const ready=canvas.execute('group_load',{definition:d,offset:[0,0]});
   copy.addEventListener('click',async()=>{try{if(options.onLoad)await options.onLoad(d);else{await ready;const state=canvas.exportState(),root=PaperFigureGroups.roots(state)[0];await PaperFigureClipboard.copy(PaperFigureGroups.payload(state,root));}options.onStatus?.('success','已加载或复制组合，原子素材保持不变。');}catch(e){options.onStatus?.('error',e.message);}});
   ready.catch(e=>options.onStatus?.('error',e.message));card.append(title,info,origin,preview,list,copy);container.append(card);
  }
  if(!container.children.length)container.textContent='尚无组合素材。临时组合不会增加库条目。';
  return ()=>previews.forEach(c=>c.destroy());
 }
 function library(){const host=document.querySelector('#library');if(!host)return;
  const section=document.createElement('section');section.className='pf-group-panel';const heading=document.createElement('h2');heading.textContent='已保存的组合素材';
  const hint=document.createElement('p');hint.textContent='组合定义单独保存；原素材条目、来源实例与去重记录保持独立。';const cards=document.createElement('div');section.append(heading,hint,cards);host.after(section);
  let destroy=()=>{};function refresh(){destroy();try{const data=JSON.parse(localStorage.getItem(key))||{definitions:{}};destroy=renderMaterials(cards,data,{onStatus(kind,message){const s=document.querySelector('#copy-status');s.dataset.kind=kind;s.textContent=message;}});}catch(e){cards.textContent='组合素材读取失败：'+e.message;}}
  refresh();global.addEventListener('storage',e=>{if(e.key===key)refresh();});global.addEventListener('pf:group-catalogue',refresh);
 }
 global.PaperFigureGroupMaterials={render:renderMaterials,download};
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',library);else library();
})(window);
