(function(){
 'use strict';
 const canvas=window.reuseCanvas,root=document.querySelector('#canvas'),G=PaperFigureGroups;
 const tools=document.createElement('div');tools.className='pf-group-tools';
 tools.innerHTML='<button data-op="select-all">全选</button><button data-op="clear">清空选择</button><button data-op="group">临时组合</button><button data-op="ungroup">取消组合</button><button data-op="enter">进入组合</button><button data-op="exit">退出组合</button><button data-op="reset">恢复原始布局</button><button data-op="copy">复制选中</button><input id="group-name" aria-label="组合名称" placeholder="组合名称"><button data-op="save">保存为组合素材</button><button data-op="export">导出组合素材 JSON</button><button data-op="export-scene">导出画布 JSON</button><label><span>导入素材/画布 JSON </span><input id="group-import" type="file" accept="application/json" style="max-width:200px"></label>';
 root.parentElement.before(tools);
 const sidebar=document.createElement('div');sidebar.className='pf-group-sidebar';sidebar.innerHTML='<section class="pf-group-panel"><h2>组合层级与选择范围</h2><p id="group-scope"></p><div class="pf-tree" id="group-tree"></div></section><section class="pf-group-panel"><h2>可复用的组合素材</h2><div id="group-saved"></div></section>';root.parentElement.after(sidebar);
 const status=(kind,message)=>{const s=document.querySelector('#status');s.dataset.kind=kind;s.textContent=message;};
 let signature='',destroyPreviews=()=>{};
 function materials(){const data=canvas.readCatalogue(),next=JSON.stringify(data);if(signature===next)return;signature=next;destroyPreviews();destroyPreviews=PaperFigureGroupMaterials.render(document.querySelector('#group-saved'),data,{onStatus:status,onLoad:d=>canvas.execute('group_load',{definition:d})});}
 function refresh(){const state=canvas.exportState(),tree=document.querySelector('#group-tree');tree.replaceChildren();
  document.querySelector('#group-scope').textContent='当前范围：'+(state.nodes[state.editing_root]?.name||'画布')+'；已选 '+state.selection.length+' 项。Shift/Ctrl 切换多选，空白处拖动框选，Alt+点击选择内部子组件。';
  function rows(parent,depth){for(const n of G.children(state,parent)){const b=document.createElement('button');b.type='button';b.dataset.nodeId=n.id;b.style.marginLeft=depth*14+'px';b.textContent=(state.selection.includes(n.id)?'✓ ':'')+(n.kind==='group'?'组合 · ':'组件 · ')+n.name;
    b.addEventListener('click',async()=>{try{if(n.parent_id)await canvas.execute('enter_group',{id:n.parent_id});else while(canvas.exportState().editing_root)await canvas.execute('exit_group');await canvas.select(n.id);root.focus();}catch(e){status('error',e.message);}});tree.append(b);rows(n.id,depth+1);}}
  rows(null,0);materials();
 }
 tools.addEventListener('click',async e=>{const button=e.target.closest('[data-op]');if(!button)return;try{
  await canvas.whenReady();const state=canvas.exportState(),id=canvas.getSelectedId();
  switch(button.dataset.op){
   case 'select-all':await canvas.execute('select',{ids:G.children(state,state.editing_root).map(n=>n.id)});break;
   case 'clear':await canvas.execute('select',{ids:[]});break;
   case 'group':await canvas.execute('group',{name:document.querySelector('#group-name').value||'新组合'});break;
   case 'ungroup':await canvas.execute('ungroup',{id});break;
   case 'enter':await canvas.execute('enter_group',{id});break;
   case 'exit':await canvas.execute('exit_group');break;
   case 'reset':await canvas.execute('group_reset',{id});break;
   case 'copy':await canvas.copySelected();break;
   case 'save':await canvas.saveSelected(document.querySelector('#group-name').value||undefined);break;
   case 'export':PaperFigureGroupMaterials.download('paperfigure-group-catalogue.json',canvas.readCatalogue());break;
   case 'export-scene':PaperFigureGroupMaterials.download('paperfigure-scene.json',canvas.exportState());break;
  }
  if(!['copy','save'].includes(button.dataset.op))status('success','操作完成。');root.focus();
 }catch(error){status('error',(error.code?error.code+'：':'')+error.message);}});
 document.querySelector('#group-import').addEventListener('change',async e=>{try{const value=JSON.parse(await e.target.files[0].text());
  if(value.protocol==='paperfigure-scene-v1')await canvas.importState(value);
  else if(value.protocol==='paperfigure-group-v1'&&value.definitions){const existing=canvas.readCatalogue();for(const d of Object.values(value.definitions)){await G.verifyDefinition(d);for(const a of Object.values(d.bundle.assets))PaperFigureClipboard.validateSVG(a.svg);existing.definitions[d.definition_id]=d;}await canvas.execute('catalogue_import',{catalogue:existing});localStorage.setItem(PaperFigureGroupCanvas.catalogueStorageKey,JSON.stringify(existing));signature='';materials();}
  else throw Error('不是支持的画布或组合素材 JSON');status('success','JSON 已导入。');
 }catch(error){status('error',error.message);}finally{e.target.value='';}});
 root.addEventListener('pf:change',refresh);window.addEventListener('storage',materials);window.addEventListener('pf:group-catalogue',materials);refresh();
})();
