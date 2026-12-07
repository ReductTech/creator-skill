import http from 'node:http';
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {parseArgs,parseEnv} from 'node:util';
import {build} from 'esbuild';
import {readCourses} from './courses.mjs';
import {publishOrigin,publishPackage} from './publish-package.mjs';

const root=fileURLToPath(new URL('../',import.meta.url));
const {values}=parseArgs({options:{project:{type:'string'},port:{type:'string'},demo:{type:'boolean'},standalone:{type:'boolean'},'ready-file':{type:'string'}}});
if(values.project&&values.demo)throw Error('请选择 --project 或 --demo。');
let env={...process.env};try{env={...parseEnv(await fs.readFile(path.join(root,'.env.local'),'utf8')),...env};}catch(e){if(e.code!=='ENOENT')throw e;}
const target=path.resolve(values.demo?path.join(root,'../starter'):values.project||env.CREATOR_SKILL_PROJECT_ROOT||path.join(root,'../starter'));
const courseRoot=await fs.stat(path.join(target,'modules')).then(()=>path.join(target,'modules'),()=>target);
const courses=readCourses(courseRoot),origin=publishOrigin(env.CREATOR_SKILL_SHUKU_ORIGIN);
const platform=path.join(root,'platform'),provenance=JSON.parse(await fs.readFile(path.join(platform,'provenance.json'),'utf8').catch(()=>{throw Error('缺少官网编译器快照；请先执行 npm run sync:platform -- <Shuku目录>。');}));
for(const [name,digest] of Object.entries(provenance.files)){const file=path.resolve(platform,name);if(!file.startsWith(platform+path.sep)||crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex')!==digest)throw Error('官网工具链快照损坏：'+name);}
const platformStyle=path.join(root,'runtime/default-style');
const alias={'@shuku/course-runtime':path.join(root,'runtime/course-runtime'),'@shuku/course-style':platformStyle,'@shuku/player':path.join(root,'src/index.ts'),'@preview/survey-template':path.join(platformStyle,'react/learning/SurveyTemplate.tsx'),'@preview/survey-example':path.join(platformStyle,'examples/survey/SurveyExample.tsx')};
const shell=await build({absWorkingDir:root,entryPoints:['preview/main.tsx'],bundle:true,write:false,format:'esm',platform:'browser',jsx:'automatic',outdir:'dist',loader:{'.woff2':'dataurl','.woff':'dataurl','.svg':'dataurl','.png':'dataurl'},alias,define:{'process.env.NODE_ENV':'"production"'},plugins:[{name:'preview-shell-only',setup(b){b.onResolve({filter:/^virtual:/},args=>({path:args.path,namespace:'preview'}));b.onLoad({filter:/.*/,namespace:'preview'},args=>({contents:args.path==='virtual:preview-catalog'?`export default ${JSON.stringify(courses.map(({directory,...course})=>course))};export const shukuPublishOrigin=${JSON.stringify(origin)};`:args.path==='virtual:preview-survey-template'?`export {SurveyTemplateDemo} from ${JSON.stringify(path.join(root,'preview/survey-template-demo.tsx'))};`:'export default []',loader:'js',resolveDir:root}));b.onLoad({filter:/preview[\\/]styles\.css$/},async args=>({contents:(await fs.readFile(args.path,'utf8')).replace(/^@(?:import|source).*$/gm,''),loader:'css'}));}}]});
const assets=new Map(shell.outputFiles.map(file=>['/shell/'+path.basename(file.path),file.contents]));
const mime={'.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.json':'application/json','.wasm':'application/wasm','.woff2':'font/woff2','.svg':'image/svg+xml','.png':'image/png','.webp':'image/webp'};
const json=(res,data,status=200)=>{res.writeHead(status,{'Content-Type':'application/json;charset=utf-8','Cache-Control':'no-store'});res.end(JSON.stringify(data));};
async function snapshot(course,includeBytes){const files={},signature=[];async function walk(dir,prefix){for(const item of (await fs.readdir(dir,{withFileTypes:true})).sort((a,b)=>a.name.localeCompare(b.name))){if(['node_modules','.git','_scratchpad','dist','__pycache__'].includes(item.name)||item.name.startsWith('.env'))continue;if(item.isSymbolicLink())throw Error('课件不允许符号链接');const file=path.join(dir,item.name),name=prefix+'/'+item.name;if(item.isDirectory())await walk(file,name);else if(item.isFile()){const stat=await fs.stat(file);signature.push([name,stat.size,stat.mtimeMs]);if(includeBytes)files[name]=(await fs.readFile(file)).toString('base64');}}}await walk(course.directory,course.id);return {revision:crypto.createHash('sha256').update(JSON.stringify(signature)).digest('hex'),files};}
const publish=publishPackage(courses,env);
const server=http.createServer((req,res)=>{void (async()=>{
 const url=new URL(req.url||'/','http://127.0.0.1');const name=url.pathname;
 if(name==='/__creator/publish-package')return publish(req,res,()=>{res.writeHead(404);res.end();});
 if(req.method!=='GET'&&req.method!=='HEAD'){res.writeHead(405);res.end();return;}
 if(name==='/__creator/snapshot'||name==='/__creator/revision'){
  const course=courses.find(c=>c.id===url.searchParams.get('course'));if(!course)return json(res,{error:'Unknown course'},404);
  return json(res,await snapshot(course,name==='/__creator/snapshot'));
 }
 if(name==='/__creator/toolchain')return json(res,{engine:provenance.engine,format:provenance.format,profile:provenance.profile,identity:crypto.createHash('sha256').update(JSON.stringify(provenance)).digest('hex')});
 if(name==='/'){res.writeHead(200,{'Content-Type':'text/html;charset=utf-8','Cache-Control':'no-store'});res.end('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>术库 · 同款编译预览</title><link rel="stylesheet" href="/shell/main.css"><div id="root"></div><script type="module" src="/shell/main.js"></script></html>');return;}
 if(assets.has(name)){res.setHeader('Content-Type',mime[path.extname(name)]||'application/octet-stream');res.end(assets.get(name));return;}
 const fileName=name.slice(1);if(provenance.files[fileName]){res.setHeader('Content-Type',mime[path.extname(name)]||'application/octet-stream');res.end(await fs.readFile(path.join(platform,fileName)));return;}
 res.writeHead(404);res.end('Not Found');
 })().catch(error=>{console.error(error);if(!res.headersSent)json(res,{error:'本地预览请求失败，请检查终端。'},500);else res.destroy();});});
let port=values.port===undefined?5174:Number(values.port);if(values.port===''||!Number.isInteger(port)||port<0||port>65535)throw Error('Invalid port');
for(;;){try{await new Promise((resolve,reject)=>{const fail=e=>reject(e);server.once('error',fail);server.listen(port,'127.0.0.1',()=>{server.off('error',fail);resolve();});});break;}catch(e){if(e.code==='EADDRINUSE'&&values.port===undefined){port++;continue;}throw e;}}
const address=server.address(),url='http://127.0.0.1:'+address.port+'/';
if(values['ready-file'])await fs.writeFile(values['ready-file'],JSON.stringify({port:address.port}),{flag:'wx'});
console.log('Shuku esbuild-wasm / '+provenance.profile+' / '+provenance.format+'\n  '+url+'\n课程源码只在浏览器的官网编译器中执行；没有源码直跑或静态图片兜底。');
if(env.CREATOR_SKILL_OPEN==='1'){const {spawn}=await import('node:child_process');const child=process.platform==='win32'?spawn('rundll32',['url.dll,FileProtocolHandler',url],{windowsHide:true,detached:true,stdio:'ignore'}):spawn(process.platform==='darwin'?'open':'xdg-open',[url],{detached:true,stdio:'ignore'});child.on('error',()=>{});child.unref();}
process.on('SIGINT',()=>server.close(()=>process.exit()));process.on('SIGTERM',()=>server.close(()=>process.exit()));
