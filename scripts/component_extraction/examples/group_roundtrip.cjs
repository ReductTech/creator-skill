/* JavaScript counterpart: same fixture and same shared core, no duplicate math. */
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
vm.runInThisContext(fs.readFileSync(path.join(__dirname,'../web/component-groups.js'),'utf8'));
(async()=>{
 const fixture=path.resolve(process.argv[2]),output=path.resolve(process.argv[3]);
 const data=JSON.parse(fs.readFileSync(fixture,'utf8'));let state=PaperFigureGroups.scene();const trace=[];
 async function op(action,parameters={}){const r=await PaperFigureGroups.operate(state,action,parameters);if(r.status!=='success')throw Error(JSON.stringify(r.error));state=r.state;trace.push({action,status:r.status});return r.result;}
 const ids=[];for(const c of data.components){const p={...c,svg:fs.readFileSync(path.resolve(path.dirname(fixture),c.svg_file),'utf8')};delete p.svg_file;ids.push((await op('component_add',p)).component_id);}
 const assets=JSON.stringify(state.assets);await op('select',{ids:ids.slice(0,2)});const g=(await op('group',{name:'共享素材组合'})).group_id;
 await op('group_update',{id:g,translate:[20,15]});await op('group_update',{id:g,scale:1.25});
 const payload=(await op('group_copy',{id:g})).payload,pasted=(await op('group_paste',{payload,offset:[140,20]})).group_id;
 await op('ungroup',{id:pasted});const definition=(await op('group_save',{id:g,name:'共享素材组合'})).definition;
 await op('group_load',{definition,offset:[220,120]});await op('group_validate');if(JSON.stringify(state.assets)!==assets)throw Error('Original assets changed');
 fs.mkdirSync(output,{recursive:false});fs.writeFileSync(path.join(output,'result.json'),JSON.stringify({status:'success',scope:'data_interface_only_no_OS_clipboard',trace,state,payload,definition,original_assets_unchanged:true},null,2));
 console.log(JSON.stringify({status:'success',trace,original_assets_unchanged:true}));
})().catch(e=>{console.error(e.message);process.exitCode=2;});
