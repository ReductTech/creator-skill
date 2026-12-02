/* stdin/stdout adapter only: no duplicate grouping or matrix implementation. */
const fs=require('node:fs'),vm=require('node:vm'),path=require('node:path');
globalThis.crypto ||= require('node:crypto').webcrypto;
vm.runInThisContext(fs.readFileSync(path.join(__dirname,'component-groups.js'),'utf8'));
(async()=>{
  let request;
  try{request=JSON.parse(fs.readFileSync(0,'utf8'));if(!request||request.schema_version!==1)throw Error('Expected schema_version=1 request');}
  catch(e){process.stdout.write(JSON.stringify({schema_version:1,status:'error',error:{code:'INVALID_GROUP_REQUEST',message:e.message}}));process.exitCode=2;return;}
  const core=globalThis.PaperFigureGroups;
  const result=await core.operate(request.state||core.scene(),request.action,request.parameters===undefined?{}:request.parameters);
  process.stdout.write(JSON.stringify(result));process.exitCode=result.status==='success'?0:2;
})().catch(e=>{process.stdout.write(JSON.stringify({schema_version:1,status:'error',error:{code:'GROUP_RUNTIME_FAILED',message:e.message}}));process.exitCode=2;});
