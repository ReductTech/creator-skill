import {instance,active,openBrowser,reserve,resolveTarget} from '../../bin/instances.mjs';
import {feedbackRequest} from '../../bin/feedback.mjs';
import {snapshot} from '../../bin/snapshot.mjs';
import http from 'node:http';
import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {parseArgs,parseEnv} from 'node:util';
import {build} from 'esbuild';
import {posters} from './posters.mjs';
import {readCourses} from './courses.mjs';
import {publishOrigin,publishPackage} from './publish-package.mjs';

// A background CLI returns only after the service has bound its port.
if(process.send)process.once('uncaughtExceptionMonitor',error=>{if(process.connected)process.send({error:error.message});});
async function announce(url){
 if(!process.send)return;
 await new Promise(resolve=>process.send({url},resolve));
 process.disconnect();
}
const root=fileURLToPath(new URL('../',import.meta.url));
const {values}=parseArgs({options:{project:{type:'string'},page:{type:'string'},module:{type:'string'},port:{type:'string'},demo:{type:'boolean'},standalone:{type:'boolean'},'ready-file':{type:'string'}}});
if(values.project&&values.demo)throw Error('请选择 --project 或 --demo。');
let env={...process.env};try{env={...parseEnv(await fs.readFile(path.join(root,'.env.local'),'utf8')),...env};}catch(e){if(e.code!=='ENOENT')throw e;}
const {project:target,module:chosen}=resolveTarget(values.demo?path.join(root,'../starter'):values.project||env.CREATOR_SKILL_PROJECT_ROOT||path.join(root,'../starter'));
if(chosen&&values.module&&values.module!==chosen)throw Error('目录和 --module 不匹配');
values.module??=chosen;
const courseRoot=await fs.stat(path.join(target,'modules')).then(()=>path.join(target,'modules'),()=>target);
let courses=readCourses(courseRoot);
const origin=publishOrigin(env.CREATOR_SKILL_SHUKU_ORIGIN);
if(process.send && (values.port==='0'||values.standalone||values['ready-file']))throw Error('后台预览需要可管理的固定或自动端口');
if(process.send && courses.length===1)values.module??=courses[0].id;
const query=new URLSearchParams();
if (values.page!==undefined || values.module!==undefined) {
 const matches=courses.filter(c=>!values.module || [c.id,c.alias,c.moduleIdentity?.alias].includes(values.module));
 if(matches.length!==1)throw Error('请指定唯一课程 --module UUID');
 const course=matches[0];
 if(values.module)courses=matches;
 query.set('course',course.id);
 if(values.page!==undefined){
  const page=course.pages.find((p,i)=>String(i+1)===values.page || p.id===values.page.toLowerCase());
  if(!page||!course.ppt?.entry)throw Error('找不到指定的演示页面');
  query.set('view','ppt');query.set('page',page.id);
 }
}
const managed=!values.demo&&!values.standalone&&!values['ready-file']&&values.port!=='0';
const canonical=await fs.realpath(target);
const scope=courses.length===1?courses[0].id:null;
const release=managed?await reserve(canonical,values.port,scope):null;
if(managed){
 const [live]=await active(canonical,values.port,scope);
 if(live){
  const url=live.url+(query.size?'?'+query:'');
  console.log('已复用播放器 '+url);
  if(env.CREATOR_SKILL_OPEN==='1')await live.open(query.toString());
  release();
  await announce(url);
  process.exit(0);
 }
}
const platform=path.join(root,'platform'),provenance=JSON.parse(await fs.readFile(path.join(platform,'provenance.json'),'utf8').catch(()=>{throw Error('缺少官网编译器快照；请先执行 npm run sync:platform -- <Shuku目录>。');}));
for(const [name,digest] of Object.entries(provenance.files)){const file=path.resolve(platform,name);if(!file.startsWith(platform+path.sep)||crypto.createHash('sha256').update(await fs.readFile(file)).digest('hex')!==digest)throw Error('官网工具链快照损坏：'+name);}
const platformStyle=path.join(root,'runtime/default-style');
const alias={'@shuku/course-runtime':path.join(root,'runtime/course-runtime'),'@shuku/course-style':platformStyle,'@shuku/player':path.join(root,'src/index.ts'),'@preview/survey-template':path.join(platformStyle,'react/learning/SurveyTemplate.tsx'),'@preview/survey-example':path.join(platformStyle,'examples/survey/SurveyExample.tsx')};
const shell=await build({absWorkingDir:root,entryPoints:['preview/main.tsx'],bundle:true,write:false,format:'esm',platform:'browser',jsx:'automatic',outdir:'dist',loader:{'.woff2':'dataurl','.woff':'dataurl','.svg':'dataurl','.png':'dataurl'},alias,define:{'process.env.NODE_ENV':'"production"'},plugins:[{name:'preview-shell-only',setup(b){b.onResolve({filter:/^virtual:/},args=>({path:args.path,namespace:'preview'}));b.onLoad({filter:/.*/,namespace:'preview'},args=>({contents:args.path==='virtual:preview-catalog'?`export default ${JSON.stringify(courses.map(({directory,...course})=>course))};export const shukuPublishOrigin=${JSON.stringify(origin)};`:args.path==='virtual:preview-survey-template'?`export {SurveyTemplateDemo} from ${JSON.stringify(path.join(root,'preview/survey-template-demo.tsx'))};`:'export default []',loader:'js',resolveDir:root}));b.onLoad({filter:/preview[\\/]styles\.css$/},async args=>({contents:(await fs.readFile(args.path,'utf8')).replace(/^@(?:import|source).*$/gm,''),loader:'css'}));}}]});
const assets=new Map(shell.outputFiles.map(file=>['/shell/'+path.basename(file.path),file.contents]));
const capture=await build({absWorkingDir:root,entryPoints:['preview/feedback-frame.js'],bundle:true,write:false,format:'iife',minify:true});
assets.set('/shell/feedback.js',capture.outputFiles[0].contents);
const mime={'.js':'text/javascript','.mjs':'text/javascript','.css':'text/css','.json':'application/json','.wasm':'application/wasm','.woff2':'font/woff2','.svg':'image/svg+xml','.png':'image/png','.webp':'image/webp'};
const json=(res,data,status=200)=>{res.writeHead(status,{'Content-Type':'application/json;charset=utf-8','Cache-Control':'no-store'});res.end(JSON.stringify(data));};
const publish=publishPackage(courses,env);
const poster=posters(courses);
let control;
const server=http.createServer((req,res)=>{void (async()=>{
 const url=new URL(req.url||'/','http://127.0.0.1');const name=url.pathname;
 if(control&&await control.route(req,res,url))return;
 if(name==='/__creator/feedback')return feedbackRequest(req,res,url,{project:target,course:courses.find(c=>c.id===url.searchParams.get('course')),json,snapshot});
 if(name==='/__creator/publish-package')return publish(req,res,()=>{res.writeHead(404);res.end();});
 if(req.method!=='GET'&&req.method!=='HEAD'){res.writeHead(405);res.end();return;}
 if(name==='/__creator/snapshot'||name==='/__creator/revision'){
  const course=courses.find(c=>c.id===url.searchParams.get('course'));if(!course)return json(res,{error:'Unknown course'},404);
  return json(res,await snapshot(course,name==='/__creator/snapshot'));
 }
 if(name==='/__creator/poster')return poster(req,res,url);
 if(name==='/__creator/wiki'){
  if(req.headers.host!=='127.0.0.1:'+server.address().port||req.headers['sec-fetch-site']!=='same-origin')return json(res,[],403);
  const {guides}=await import('../../bin/author.mjs');
  const {wiki}=await import('../../bin/workspace.mjs');
  const entries=wiki(path.dirname(root.replace(/[\\/]$/,'')),guides,['list'],{dir:path.join(target,'wiki')}).articles;
  const docs=await Promise.all(entries.map(async ({id,title,file})=>({id,title,path:Object.hasOwn(guides,id)?guides[id]:'wiki/'+path.basename(file),content:await fs.readFile(file,'utf8')})));
  return json(res,docs);
 }
 if(name==='/__creator/toolchain')return json(res,{engine:provenance.engine,format:provenance.format,profile:provenance.profile,identity:crypto.createHash('sha256').update(JSON.stringify(provenance)).digest('hex')});
 if(name==='/'){res.writeHead(200,{'Content-Type':'text/html;charset=utf-8','Cache-Control':'no-store'});res.end('<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>术库 · 课件预览</title><link rel="stylesheet" href="/shell/main.css"><div id="root"'+(managed?' data-managed':'')+'></div><script type="module" src="/shell/main.js"></script></html>');return;}
 if(assets.has(name)){res.setHeader('Content-Type',mime[path.extname(name)]||'application/octet-stream');res.end(assets.get(name));return;}
 const fileName=name.slice(1);if(provenance.files[fileName]){res.setHeader('Content-Type',mime[path.extname(name)]||'application/octet-stream');res.end(await fs.readFile(path.join(platform,fileName)));return;}
 res.writeHead(404);res.end('Not Found');
 })().catch(error=>{console.error(error);if(!res.headersSent)json(res,{error:'本地预览请求失败，请检查终端。'},500);else res.destroy();});});
let port=values.port===undefined?5174:Number(values.port);if(values.port===''||!Number.isInteger(port)||port<0||port>65535)throw Error('Invalid port');
for(;;){try{await new Promise((resolve,reject)=>{const fail=e=>reject(e);server.once('error',fail);server.listen(port,'127.0.0.1',()=>{server.off('error',fail);resolve();});});break;}catch(e){if(e.code==='EADDRINUSE'&&values.port===undefined){port++;continue;}throw e;}}
if(managed){control=instance(server,canonical,courses,json);control.register();}
const address=server.address(),url='http://127.0.0.1:'+address.port+'/'+(query.size?'?'+query:'');
if(values['ready-file'])await fs.writeFile(values['ready-file'],JSON.stringify({port:address.port}),{flag:'wx'});
console.log('Shuku esbuild-wasm / '+provenance.profile+' / '+provenance.format+'\n  '+url+'\n课程源码只在浏览器的官网编译器中执行；没有源码直跑或静态图片兜底。');
if(env.CREATOR_SKILL_OPEN==='1'){
 if(control)control.show(query.toString());
 else openBrowser(url);
}
release?.();
await announce(url);
function shutdown(){
 server.close(()=>process.exit());
 server.closeAllConnections();
}
process.on('SIGINT',shutdown);
process.on('SIGTERM',shutdown);
