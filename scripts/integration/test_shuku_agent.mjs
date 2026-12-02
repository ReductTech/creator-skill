import test from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import http from 'node:http';
import crypto from 'node:crypto';
import {paperfigureAgentPlugin} from './shuku-agent.mjs';
import {createRequire} from 'node:module';
const require=createRequire(import.meta.url);
const G=require('../component_extraction/web/component-groups.js');

test('Agent bridge selects the clicked session, rejects stale requests and checkpoints acknowledged edits',async()=>{
  const root=fs.mkdtempSync(path.join(os.tmpdir(),'paperfigure-agent-test-'));
  let handler;paperfigureAgentPlugin(root).configureServer({middlewares:{use(fn){handler=fn;}}});
  const server=http.createServer((req,res)=>handler(req,res,()=>{res.statusCode=404;res.end();}));
  await new Promise(resolve=>server.listen(0,'127.0.0.1',resolve));
  const base='http://127.0.0.1:'+server.address().port+'/__paperfigure_agent';
  const request=async(route,value,headers={})=>{
    const res=await fetch(base+route,{method:value?'POST':'GET',headers:{'Content-Type':'application/json',...headers},body:value?JSON.stringify(value):undefined});
    return {status:res.status,value:await res.json()};
  };
  try{
    const added=await G.operate(G.scene(),'component_add',{svg:'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 10"><path d="M0 0H20V10H0Z" fill="red"/></svg>',viewBox:[0,0,20,10],source_component_id:'generic-source'});
    const scene=added.state,id=added.result.component_id,seed=crypto.createHash('sha256').update(JSON.stringify(scene)).digest('hex');
    const instance='pf-session-'+crypto.randomUUID(),context={revision:1,selected_ids:[id],editing_root:null};
    assert.equal((await request('/join',{instance,seed,document:'generic-document',title:'Generic',scene,context})).status,200);
    const second='pf-session-'+crypto.randomUUID();await request('/join',{instance:second,seed,document:'other-document',scene,context:{...context,selected_ids:[]}});
    await request('/focus',{instance:second});assert.equal((await request('/selection')).value.instance,second);
    await request('/focus',{instance});assert.deepEqual((await request('/selection')).value.selected_ids,[id]);
    const denied=await request('/run',{instance,request:{action:'operate',expected_revision:0}});assert.equal(denied.status,409);
    const running=request('/run',{instance,request:{action:'operate',parameters:{operation:'selection_transform',parameters:{translate:[3,5]}},expected_revision:1}});
    let jobs=[];for(let i=0;i<20&&!jobs.length;i++)jobs=(await request('/poll?instance='+instance)).value;
    assert.equal(jobs.length,1);
    const changed=await G.operate(scene,'selection_transform',{translate:[3,5]});assert.equal(changed.status,'success');
    await request('/state',{instance,context:{...context,revision:2},scene:changed.state});
    await request('/reply',{instance,id:jobs[0].id,result:{status:'success',revision:2}});
    assert.equal((await running).value.revision,2);
    const resumed='pf-session-'+crypto.randomUUID();
    const restore=await request('/join',{instance:resumed,replaces:instance,seed,document:'generic-document',title:'Generic',scene,context});
    assert.equal((await request('/selection')).value.instance,resumed);
    assert.deepEqual(restore.value.scene.nodes[id].matrix,[1,0,0,1,3,5]);
    assert.deepEqual(restore.value.scene.assets,scene.assets);
    assert.ok(fs.existsSync(path.join(root,'_scratchpad/agent-preview')));
    assert.equal((await request('/focus',{instance},{Origin:'https://unrelated.example'})).status,403);
  }finally{await new Promise(resolve=>server.close(resolve));}
});
