import test from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import {createRequire} from 'node:module';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const require=createRequire(import.meta.url),G=require('../component_extraction/web/component-groups.js');
const compile=async(name,plugins=[])=>{
  const built=await build({entryPoints:[path.join(root,'assets/shuku-react',name)],bundle:true,write:false,format:'esm',platform:'node',plugins});
  return import('data:text/javascript;base64,'+Buffer.from(built.outputFiles[0].text).toString('base64'));
};
const {selectionState,viewOperation}=await compile('selection.ts');
function fixture(){
  const s=G.scene(),matrix=[1,0,0,1,0,0];
  s.assets.asset={svg:'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 10 10"/>',viewBox:[0,0,10,10]};
  s.nodes.outer={id:'outer',kind:'group',parent_id:null,name:'outer',matrix};
  s.nodes.inner={id:'inner',kind:'group',parent_id:'outer',name:'inner',matrix};
  for(const [id,parent_id,paint_rank]of [['first','inner',0],['second','inner',1],['third',null,2]])s.nodes[id]={id,kind:'component',name:id,parent_id,matrix,local_bbox:[0,0,10,10],asset_ref:'asset',source_component_id:'source-'+id,paint_rank};
  return s;
}
test('lightweight navigation matches frozen Groups semantics and retains artwork references',async()=>{
  let s=fixture();
  for(const [action,parameters]of [['select',{ids:['first','second']}],['enter_group',{id:'outer'}],['enter_group',{id:'inner'}],['select',{ids:['second']}],['exit_group',{}],['exit_group',{}],['exit_group',{}]]){
    const core=await G.operate(s,action,parameters);assert.equal(core.status,'success');
    const next=viewOperation(s,action,parameters);assert.deepEqual(next,core.state);
    assert.equal(next.nodes,s.nodes);assert.equal(next.assets,s.assets);assert.equal(next.catalogue,s.catalogue);s=next;
  }
  const atomic=selectionState(s,['first'],'inner');assert.deepEqual(atomic.selection,['first']);assert.equal(atomic.editing_root,'inner');
  assert.equal(viewOperation(s,'node_update',{id:'first'}),null);
});
test('invalid selections and scopes fail without touching state or serializing assets',()=>{
  const s=fixture(),before=JSON.stringify(s);
  for(const fn of [()=>selectionState(s,['first','first']),()=>selectionState(s,['missing']),()=>selectionState(s,['first'],'first'),()=>viewOperation(s,'enter_group',{id:'missing'})])assert.throws(fn);
  assert.equal(JSON.stringify(s),before);
  Object.defineProperty(s.assets.asset,'svg',{get(){throw Error('Selection must not read or clone SVG bytes');}});
  assert.deepEqual(selectionState(s,['first'],'inner').selection,['first']);
});
test('view revisions reject stale queued actions without changing content revisions',async()=>{
  const oldWindow=globalThis.window;globalThis.window={PaperFigureGroups:G};
  const {createFigureStore}=await compile('scene.ts',[{name:'engine-globals',setup(b){b.onResolve({filter:/\.\/engine\//},a=>({path:a.path,namespace:'engine'}));b.onLoad({filter:/.*/,namespace:'engine'},()=>({contents:''}));}}]);
  globalThis.window=oldWindow;
  const store=createFigureStore(),original=store.getSnapshot();
  const first=store.select([],null,0),stale=store.command('select',{ids:[]},0);
  await first;await assert.rejects(stale,/STALE_SELECTION/);
  assert.equal(store.getRevision(),1);assert.equal(store.getContentRevision(),0);
  assert.equal(store.getSnapshot().assets,original.assets);assert.equal(store.getSnapshot().nodes,original.nodes);
});
