import fs from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';

const repo=fileURLToPath(new URL('../../',import.meta.url));
if (!process.argv[2]) throw Error('指定已构建的平台包目录');
const runtime=path.resolve(process.argv[2]);
const release=path.join(repo,'release-build');
await fs.mkdir(release,{recursive:true});
const work=await fs.mkdtemp(path.join(release,'install-'));
const npm=process.env.npm_execpath ?? path.join(path.dirname(process.execPath),
  process.platform==='win32'?'.':'../lib','node_modules/npm/bin/npm-cli.js');
async function run(exe,args,cwd=repo,env=process.env) {
  return await new Promise((resolve,reject)=>{
    const child=spawn(exe,args,{cwd,env,windowsHide:true});
    let out='',err='';
    child.stdout.on('data',b=>{out+=b;});
    child.stderr.on('data',b=>{err+=b;});
    child.on('error',reject);
    child.on('exit',code=>code===0?resolve(out):reject(Error(args.join(' ')+'\n'+err+'\n'+out)));
  });
}
const pack=async folder=>{
 const out=await run(process.execPath,[npm,'pack',folder,'--ignore-scripts','--json','--pack-destination',release]);
 const [item]=JSON.parse(out);
 return {file:path.join(release,item.filename),size:item.size,unpackedSize:item.unpackedSize};
};
const platformPack=await pack(runtime), mainPack=await pack(repo);
await fs.writeFile(path.join(work,'package.json'),JSON.stringify({name:'creator-install-test',version:'0.0.0',private:true}));
await run(process.execPath,[npm,'install','--no-audit','--no-fund','--include=optional',
 '--registry=https://registry.npmjs.org',mainPack.file,platformPack.file],work);
const main=JSON.parse(await fs.readFile(path.join(repo,'package.json'),'utf8'));
const installed=path.join(work,'node_modules',...main.name.split('/'),'bin/creator.mjs');
const env={...process.env};
for(const key of ['CREATOR_RUNTIME_DIR','CREATOR_PYTHON','PYTHONPATH','PYTHONHOME']) delete env[key];
const result=JSON.parse(await run(process.execPath,[fileURLToPath(new URL('smoke-runtime.mjs',import.meta.url)),'-',installed],work,env));
await fs.writeFile(path.join(release,'install-test.json'),JSON.stringify({
 ...result,mainPackage:mainPack,runtimePackage:platformPack,installed,
},null,2));
console.log(JSON.stringify({ok:true,...result,mainPackage:mainPack,runtimePackage:platformPack},null,2));

