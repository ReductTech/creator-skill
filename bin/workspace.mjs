import fs from 'node:fs';
import path from 'node:path';
import {check,inside} from './page-history.mjs';
import {localFolder} from './feedback.mjs';

export function timing(pages,options){
 const rate=Number(options.rate??240),pause=Number(options.pause??0);
 check(rate>0&&Number.isFinite(rate)&&pause>=0&&Number.isFinite(pause),'--rate 每分钟字数须为正数，--pause 每页停顿秒数不能为负');
 const rows=pages.map(({id,title,snippet=''})=>{
  const units=(snippet.match(/[a-zA-Z0-9]+|[\p{L}\p{N}]/gu)||[]).length;
  return {id,title,units,seconds:Math.ceil(units*60/rate)+pause};
 });
 const totalSeconds=rows.reduce((t,row)=>t+row.seconds,0);
 const target=options.target;
 if(target)check(/^\d+(\.\d+)?[ms]$/.test(target),'--target 例如 5m 或 300s');
 return {rate,pause,totalSeconds,...(target?{overBySeconds:totalSeconds-parseFloat(target)*(target.endsWith('m')?60:1)}:{}),pages:rows};
}

export function lock(project,course,action,page,owner){
 const root=localFolder(project,'locks',course.id);
 const file=id=>inside(root,id+'.json');
 if(action==='list')return fs.existsSync(root)?fs.readdirSync(root).filter(n=>/^[a-f0-9-]{36}\.json$/.test(n)).map(n=>JSON.parse(fs.readFileSync(inside(root,n),'utf8'))):[];
 check(page&&['acquire','release'].includes(action)&&owner?.trim(),'lock acquire|release <页面UUID> --owner 名称');
 const target=file(page.id);
 if(action==='release'){
  check(JSON.parse(fs.readFileSync(target,'utf8')).owner===owner,'占用者不匹配');
  fs.unlinkSync(target);return {released:page.id};
 }
 fs.mkdirSync(root,{recursive:true});
 const record={page:page.id,owner,at:new Date().toISOString()};
 try{fs.writeFileSync(target,JSON.stringify(record),{flag:'wx'});}
 catch(e){if(e.code==='EEXIST')throw Error('页面已占用 '+fs.readFileSync(target,'utf8'));throw e;}
 return record;
}

export function wiki(root,guides,args,options){
 const [op='list',term]=args,custom=options.dir&&path.resolve(options.dir);
 const entries=new Map(Object.entries(guides).map(([id,f])=>[id,path.join(root,f)]));
 for(const dir of [path.join(root,'references','wiki'),custom].filter(Boolean)){
  if(!fs.existsSync(dir))continue;
  check(fs.lstatSync(dir).isDirectory(),'Wiki 目录必须是普通目录');
  for(const name of fs.readdirSync(dir)){
   if(!name.endsWith('.md')||!fs.lstatSync(path.join(dir,name)).isFile())continue;
   const id=name.slice(0,-3);
   if(entries.has(id))continue;
   entries.set(id,path.join(dir,name));
  }
 }
 if(op==='add'){
  check(custom&&term&&/^[\p{L}\d_-]+$/u.test(term)&&options.from&&!entries.has(term),'wiki add <名称> --from 词条.md --dir 本地目录，名称需唯一');
  fs.mkdirSync(custom,{recursive:true});
  const file=path.join(custom,term+'.md');
  fs.copyFileSync(options.from,file,fs.constants.COPYFILE_EXCL);
  return {id:term,file};
 }
 if(op==='show'||op==='source'){
  check(entries.has(term),'找不到词条');
  return {id:term,file:entries.get(term),...(op==='show'?{content:fs.readFileSync(entries.get(term),'utf8')}:{})};
 }
 check(op==='list'||op==='search'&&term,'wiki list | search 关键词 | show 词条');
 const hits=[];
 for(const [id,file] of entries){
  const lines=fs.readFileSync(file,'utf8').split(/\r?\n/);
  const title=lines.find(l=>l.startsWith('# '))?.slice(2)??id;
  const excerpt=term&&[id,...lines].find(l=>l.toLowerCase().includes(term.toLowerCase()));
  if(!term||excerpt)hits.push({id,title,file,excerpt:excerpt?.slice(0,200)});
 }
 return {articles:hits};
}

