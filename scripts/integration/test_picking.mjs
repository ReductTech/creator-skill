import test from 'node:test';
import assert from 'node:assert/strict';
import {build} from 'esbuild';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
const root=path.resolve(path.dirname(fileURLToPath(import.meta.url)),'../..');
const compiled=await build({entryPoints:[path.join(root,'assets/shuku-react/picking.ts')],bundle:true,write:false,format:'esm',platform:'node'});
const {closestSegment,directTarget,normalTarget,overlapTargets}=await import('data:text/javascript;base64,'+Buffer.from(compiled.outputFiles[0].text).toString('base64'));
test('screen tolerance is independent of the source line scale or direction',()=>{
  for(const scale of [.5,1,1.4]){
    assert.equal(closestSegment({x:50*scale,y:5},{x:0,y:0},{x:100*scale,y:0}).distance,5);
    assert.equal(closestSegment({x:5,y:50*scale},{x:0,y:0},{x:0,y:100*scale}).distance,5);
  }
  assert.equal(closestSegment({x:3,y:4},{x:0,y:0},{x:0,y:0}).distance,5);
});
test('fine features remain leaf selections and nested blocks use the nearest semantic group',()=>{
  const scene={editing_root:null,nodes:{outer:{id:'outer',parent_id:null},inner:{id:'inner',parent_id:'outer'},small:{id:'small',parent_id:'inner'},block:{id:'block',parent_id:'inner'}}};
  const hit=(id,feature)=>({id,feature,distance:0,score:0,paint:1,area:20,element_id:null,reason:'paint'});
  assert.equal(normalTarget(scene,[hit('small',true)]).id,'small');
  assert.equal(directTarget(scene,[hit('block',false)]).id,'block');
  assert.equal(directTarget(scene,[hit('small',true)]).id,'small');
  assert.equal(normalTarget(scene,[hit('block',false)]).id,'inner');
  assert.equal(normalTarget({...scene,editing_root:'inner'},[hit('block',false)]).id,'block');
  assert.deepEqual(overlapTargets(scene,[hit('block',false),hit('small',true)]).map(t=>t.id),['block','small','inner','outer']);
});
