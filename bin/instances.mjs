import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {request} from 'node:http';
import {createHash,randomUUID} from 'node:crypto';
import {execFile,spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {promisify} from 'node:util';
import {setTimeout as sleep} from 'node:timers/promises';
import {readCourses} from '../player-preview/scripts/courses.mjs';

const dir=path.join(os.tmpdir(),'creator-preview-'+createHash('sha256').update(os.homedir()).digest('hex').slice(0,16));
const endpoint='/__creator/instance';
const key=p=>process.platform==='win32'?p.toLowerCase():p;
function registry(){
 fs.mkdirSync(dir,{mode:0o700,recursive:true});
 const st=fs.lstatSync(dir);
 if(!st.isDirectory() || (process.getuid && (st.uid!==process.getuid() || st.mode&0o077)))throw Error('无效的预览实例目录');
 return fs.readdirSync(dir).filter(n=>/^[a-f0-9-]{36}\.json$/.test(n)).map(n=>{
  try {const f=path.join(dir,n);if(fs.lstatSync(f).isFile())return JSON.parse(fs.readFileSync(f,'utf8'));}catch{}
 }).filter(Boolean);
}
async function contact({port,token},op='status'){
 if(!Number.isInteger(port)||port<=0||port>65535)return;
 try{
  return await new Promise(resolve=>{
   const req=request({hostname:'127.0.0.1',port,path:endpoint,agent:false,method:'POST',headers:{'x-creator-key':token}},res=>{
    let data='';res.setEncoding('utf8');
    res.on('data',chunk=>{data+=chunk;if(data.length>1000000)req.destroy();});
    res.on('error',()=>resolve());
    res.on('end',()=>{try{resolve(res.statusCode===200?JSON.parse(data):undefined)}catch{resolve()}});
   });
   req.setTimeout(1500,()=>req.destroy());req.on('error',()=>resolve());req.end(op);
  });
 }catch{}
}
export async function active(project,port,module){
 const rows=registry().filter(r=>(!project||key(r.project)===key(project))&&(!port||Number(port)===r.port));
 return (await Promise.all(rows.map(async r=>{
  const status=await contact(r);
  if(status?.project!==r.project||status.port!==r.port)return;
  const scope=status.courses.length===1?status.courses[0].id:null;
  if(module!==undefined && scope!==module)return;
  const url='http://127.0.0.1:'+r.port+'/';
  async function open(query){
   const reply=await contact(r,'open?'+query);
   if(!reply)throw Error('无法联系预览服务，请检查 preview status');
   // Older launchers expose live views but do not handle open requests.
   if(!reply.handled && !reply.views?.length)openBrowser(url+(query?'?'+query:''));
  }
  return {...status,open,url,stop:()=>contact(r,'stop')};
 }))).filter(Boolean);
}
export async function reserve(project,port,module){
 registry();
 const name=createHash('sha256').update(key(project)+'#'+(module??'')+'#'+(port??'auto')).digest('hex');
 const marker=path.join(dir,name+'.starting');
 for(let n=0;n<240;n++){
  try{
   fs.writeFileSync(marker,String(process.pid),{flag:'wx',mode:0o600});
   const release=()=>{try{if(fs.readFileSync(marker,'utf8')===String(process.pid))fs.unlinkSync(marker)}catch{}};
   process.once('exit',release);
   return ()=>{release();process.off('exit',release)};
  }catch(e){
   if(e.code!=='EEXIST')throw e;
   const st=fs.lstatSync(marker,{throwIfNoEntry:false});
   if(st?.isFile()&&Date.now()-st.mtimeMs>60000)fs.rmSync(marker,{force:true});
   await sleep(100);
  }
 }
 throw Error('另一个窗口正在启动此工程，请稍后检查 preview status');
}
export function openBrowser(url){
 const [cmd,...args]=process.platform==='win32'?['rundll32','url.dll,FileProtocolHandler']: [process.platform==='darwin'?'open':'xdg-open'];
 const child=spawn(cmd,[...args,url],{windowsHide:true,detached:true,stdio:'ignore'});
 child.on('error',()=>console.error('请手动打开 '+url));child.unref();
}
export async function manage(action,project,port,module){
 if(module&&!/^[a-f0-9-]{36}$/.test(module)){
  const root=fs.existsSync(path.join(project,'modules'))?path.join(project,'modules'):project;
  module=readCourses(root).find(c=>[c.id,c.alias,c.moduleIdentity?.alias].includes(module))?.id??module;
 }
 const all=await active(action==='list'?null:project,port,module);
 if(action==='list')return {instances:all};
 if(all.length>1)throw Error('有多个实例，请指定 --module 或 --port');
 const current=all[0];
 if(!current)return {project,running:false};
 if(action==='status')return current;
 if(!await current.stop())throw Error('未能停止指定播放器');
 for(let i=0;i<40;i++){
  if(!(await active(project,current.port)).length)return {project,port:current.port,running:false};
  await sleep(75);
 }
 throw Error('预览服务尚未停止');
}
async function pick(){
 const [cmd,...args]=process.platform==='win32'?
  ['powershell.exe','-NoProfile','-STA','-Command',"[Console]::OutputEncoding=[Text.UTF8Encoding]::new(); Add-Type -AssemblyName System.Windows.Forms; $d=New-Object Windows.Forms.FolderBrowserDialog; $d.Description='选择 Creator 工程'; $d.ShowNewFolderButton=$false; if ($d.ShowDialog() -eq 'OK') {$d.SelectedPath}"]:
  process.platform==='darwin'?['osascript','-e','POSIX path of (choose folder with prompt "选择 Creator 工程")']:['zenity','--file-selection','--directory'];
 const {stdout}=await promisify(execFile)(cmd,args,{windowsHide:true,encoding:'utf8'});
 return stdout.trim();
}
export function resolveTarget(value){
 let project=fs.realpathSync(value);
 const module=['live.json','outlines.json'].some(name=>fs.existsSync(path.join(project,name)))&&/^[0-9a-f-]{36}$/.test(path.basename(project))?path.basename(project):undefined;
 if(module)project=path.dirname(project);
 if(path.basename(project)==='modules')project=path.dirname(project);
 return {project,module};
}
export function backgroundPreview(args,open=true){
 const script=fileURLToPath(new URL('../player-preview/scripts/start.mjs',import.meta.url));
 return new Promise((resolve,reject)=>{
  const child=spawn(process.execPath,[script,...args],{
   detached:true,windowsHide:true,stdio:['ignore','ignore','ignore','ipc'],
   env:{...process.env,CREATOR_SKILL_OPEN:open?'1':'0'}
  });
  const failed=()=>reject(Error('预览启动失败，请在前台运行以查看详情'));
  child.once('error',reject).once('exit',failed);
  child.once('message',({url,error})=>{
   child.off('exit',failed);
   child.unref();
   if(error)reject(Error(error));
   else resolve(url);
  });
 });
}
async function launch(){
 const chosen=await pick();
 if(!chosen)return {cancelled:true};
 const {project}=resolveTarget(chosen);
 const root=fs.existsSync(path.join(project,'modules'))?path.join(project,'modules'):project;
 if(!readCourses(root).length)throw Error('请选择含课程的 Creator 工程目录');
 return {url:await backgroundPreview(['--project',chosen])};
}
export function instance(server,project,courses,json){
 const token=randomUUID(),id=randomUUID(),tabs=new Map();
 const file=path.join(dir,id+'.json');
 let port,opening=false;
 // Track actual tabs, even when a background tab throttles its heartbeat.
 const windows=new Set();
 let openingUntil=0,pending='';
 function show(query){
  const target=query?'?'+query:'';
  const [view]=windows;
  if(view){
   if(target)view.write('data: '+target+'\n\n');
  }else if(Date.now()<openingUntil){
   if(target)pending=target;
  }else{
   pending='';openingUntil=Date.now()+10000;
   openBrowser('http://127.0.0.1:'+port+'/'+target);
  }
 }

 return {
  register(){
   registry();
   port=server.address().port;
   fs.writeFileSync(file,JSON.stringify({project,port,token}),{flag:'wx',mode:0o600});
   const clear=()=>{try{fs.unlinkSync(file)}catch{}};
   process.once('exit',clear);server.once('close',clear);
  },
  show,
  async route(req,res,url){
   const name=url.pathname;
   if(name==='/__creator/window' && req.method==='GET' && req.headers.host==='127.0.0.1:'+port && req.headers['sec-fetch-site']==='same-origin'){
    res.writeHead(200,{'Content-Type':'text/event-stream','Cache-Control':'no-store'});
    res.write(': connected\n\n');
    windows.add(res);openingUntil=0;
    res.on('close',()=>windows.delete(res));
    if(pending){res.write('data: '+pending+'\n\n');pending='';}
    return true;
   }
   if(![endpoint,'/__creator/folder','/__creator/view'].includes(name))return false;
   const host='127.0.0.1:'+port;
   if(req.method!=='POST'||req.headers.host!==host){json(res,{},403);return true;}
   if(name===endpoint){
    if(req.headers['x-creator-key']!==token){json(res,{},403);return true;}
    let op='';for await(const part of req)op+=part;
    if(op.startsWith('open?')){
     show(new URLSearchParams(op.slice(5)).toString());
     json(res,{handled:true});return true;
    }
    json(res,{project,port,pid:process.pid,running:true,url:'http://'+host+'/',courses:courses.map(({id,title})=>({id,title})),views:[...tabs.values()].filter(t=>Date.now()-t.time<20000)});
    if(op==='stop')setImmediate(()=>{server.close();server.closeAllConnections();});
   }else if(req.headers.origin!=='http://'+host||req.headers['sec-fetch-site']!=='same-origin'||req.headers['x-creator-ui']!=='1'){
    json(res,{},403);
   }else if(name.endsWith('/view')){
    const get=k=>url.searchParams.get(k),course=courses.find(c=>c.id===get('course'));
    if(course?.pages.some(p=>p.id===get('page'))&&/^[\da-f-]{36}$/.test(get('tab'))){
     if(tabs.size>=128)tabs.delete(tabs.keys().next().value);
     tabs.set(get('tab'),{course:course.id,page:get('page'),state:get('state')?.slice(0,12),time:Date.now()});
    }
    json(res,{});
   }else if(opening)json(res,{error:'已有文件夹选择窗口'},409);
   else{
    opening=true;
    try{json(res,await launch())}catch{json(res,{error:'无法打开该工程，可从终端运行 creator preview <工程路径>。'},400)}
    finally{opening=false;}
   }
   return true;
  }
 };
}

