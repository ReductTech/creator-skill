import {cli} from './cli-name.mjs';
import fs from 'node:fs';
import path from 'node:path';
import {createHash,randomUUID} from 'node:crypto';
import {localFolder} from './feedback.mjs';

export function check(ok,message) {
  if (!ok) throw Error(message);
}
export function inside(root,name) {
  const parts=name.split('/');
  let file=root;
  for (const part of parts) {
    check(part && part!=='.' && part!=='..' && !/[\\:\0]/.test(part),'不安全的工程路径');
    file=path.join(file,part);
    check(!fs.lstatSync(file,{throwIfNoEntry:false})?.isSymbolicLink(),'不支持链接路径 '+name);
  }
  return file;
}
export function text(file) {
  return fs.existsSync(file)?fs.readFileSync(file,'utf8'):null;
}
export function replace(file,value) {
  if (value===null) return fs.unlinkSync(file);
  const temp=file+'.'+randomUUID()+'.tmp';
  fs.writeFileSync(temp,value,{flag:'wx'});
  try { fs.renameSync(temp,file); } finally { fs.rmSync(temp,{force:true}); }
}

function fingerprint(dir) {
  const hash=createHash('sha256');
  function walk(folder) {
    for (const item of fs.readdirSync(folder,{withFileTypes:true}).sort((a,b)=>a.name.localeCompare(b.name))) {
      check(item.isDirectory()||item.isFile(),'页面中存在链接或特殊文件');
      const file=path.join(folder,item.name);
      hash.update(JSON.stringify(path.relative(dir,file)));
      if(item.isDirectory()) walk(file);
      else hash.update(createHash('sha256').update(fs.readFileSync(file)).digest());
    }
  }
  walk(dir);
  return hash.digest('hex');
}

export function history(project,course) {
  const base=localFolder(project,'history',course.id);
  const log=inside(base,'last.json');
  const source=name=>{
    if (name==='progress') return inside(project,'.creator/'+course.id+'.json');
    check(/^pages\/[A-Za-z][\w-]*\/.+\.(?:[jt]sx?|css|json|md|svg)$/.test(name)||name==='outlines.json'||(name===course.ppt?.entry && /^[\w.-]+\.tsx$/.test(name)),'记录中的入口无效');
    return inside(course.directory,name);
  };
  function previous() {
    const raw=text(log);
    return raw && JSON.parse(raw);
  }
  // Preflight every affected file before changing any of them. Move page folders
  // intact so assets and scratch files survive removal, undo and failed writes.
  function apply(change,undo) {
    const rollback=[];
    const {folder,op,slot,files}=change;
    const from=undo?'after':'before',to=undo?'before':'after';
    for (const f of files) {
      check(text(source(f.name))===f[from],'文件已变动，停止以免覆盖：'+f.name);
    }
    try {
      if (folder) {
        check(/^[A-Za-z][\w-]*$/.test(folder)&&/^[a-f0-9-]{36}$/.test(slot),'无效的页面记录');
        const live=inside(course.directory,'pages/'+folder);
        const archived=inside(base,slot);
        const adding=(op!=='remove')!==undo;
        const [a,b]=adding?[archived,live]:[live,archived];
        check(!fs.existsSync(b) && fs.existsSync(a) && fingerprint(a)===change.folderHash,
          '页面目录已变动，停止以免覆盖：'+folder);
        fs.mkdirSync(path.dirname(b),{recursive:true});
        fs.renameSync(a,b);
        rollback.push(()=>fs.renameSync(b,a));
      }
      for (const f of files) {
        if (f[to]!==null)fs.mkdirSync(path.dirname(source(f.name)),{recursive:true});
        replace(source(f.name),f[to]);
        rollback.push(()=>replace(source(f.name),f[from]));
      }
      replace(log,undo?null:JSON.stringify(change,null,2)+'\n');
    } catch(error) {
      for(const restore of rollback.reverse()) restore();
      throw error;
    }
  }
  function commit({op,page,folder,contents,updates}) {
    fs.mkdirSync(base,{recursive:true});
    const slot=randomUUID();
    const files=Object.entries(updates).map(([name,after])=>({name,before:text(source(name)),after}))
      .filter(f=>f.before!==f.after);
    const change={op,page,slot,folder,files};
    if (folder) {
      const dir=contents?inside(base,slot):inside(course.directory,'pages/'+folder);
      if(contents) {
        fs.mkdirSync(dir);
        for(const [name,bytes] of contents) {
          const file=inside(dir,name);
          fs.mkdirSync(path.dirname(file),{recursive:true});
          fs.writeFileSync(file,bytes,{flag:'wx'});
        }
      }
      change.folderHash=fingerprint(dir);
    }
    apply(change,false);
    return {ok:true,operation:op,page,folder,files:files.map(f=>f.name),undo:cli+' undo'};
  }
  function sources(folder) {
    const files=new Map();
    function walk(dir) {
      const root=inside(course.directory,dir);
      if (!fs.existsSync(root))return;
      for(const item of fs.readdirSync(root,{withFileTypes:true})){
        if(item.name==='_scratchpad')continue;
        const name=dir+'/'+item.name;
        if(item.isDirectory())walk(name);
        else if(item.isFile() && /\.(?:[jt]sx?|css|json|md|svg)$/.test(name))files.set(name,text(source(name)));
      }
    }
    walk('pages/'+folder);
    return files;
  }
  function beginEdit(page,dir,prior) {
    if (!dir)return;
    const last=previous();
    if(last?.pending && last.page.id===page.id)return;
    fs.mkdirSync(base,{recursive:true});
    const files=Array.from(sources(dir),([name,before])=>({name,before}));
    replace(log,JSON.stringify({op:'edit',pending:true,dir,page,prior,files}));
  }
  function changes(change) {
    const current=sources(change.dir);
    const old=new Map(change.files.map(f=>[f.name,f.before]));
    return [...new Set([...old.keys(),...current.keys()])].map(name=>({
      name,before:old.get(name)??null,after:current.get(name)??null
    })).filter(f=>f.before!==f.after);
  }
  function finishEdit(id) {
    const last=previous();
    if(!last?.pending || last.page.id!==id)return;
    last.files=changes(last);
    last.pending=false;
    const state=JSON.parse(text(source('progress')));
    last.record=state.pages[id];
    replace(log,JSON.stringify(last));
  }
  function undo() {
    const change=previous();
    check(change,'没有可撤回的页面操作');
    check(!change.pending,'当前页修改尚未自检完成，请先完成 checked 记录');
    if(change.op==='edit') {
      const after=text(source('progress'));
      const state=JSON.parse(after);
      const id=change.page.id;
      const record=state.pages[id];
      check(record?.key===change.record.key && (record.stage===change.record.stage ||
        (change.record.stage==='acceptance'&&record.stage==='accepted')),'页面进度已改变，无法撤回');
      if(change.prior)state.pages[id]=change.prior;
      else delete state.pages[id];
      change.files.push({name:'progress',before:JSON.stringify(state,null,2)+'\n',after});
    }
    apply(change,true);
    return {ok:true,undone:change.op,page:change.page};
  }
  function diff(id) {
    const change=previous();
    if(!change)return null;
    if(change.op==='edit'){
      if(change.page.id!==id)return null;
      const files=change.pending?changes(change):change.files;
      return {operation:'edit',page:id,pending:change.pending,files:files.map(({name,before,after})=>{
        const a=before?.split('\n')??[],b=after?.split('\n')??[];
        let first=0,last=0;
        while(first<a.length && first<b.length && a[first]===b[first])first++;
        while(last<Math.min(a.length,b.length)-first && a.at(-last-1)===b.at(-last-1))last++;
        return {name,line:first+1,before:a.slice(first,a.length-last).join('\n'),after:b.slice(first,b.length-last).join('\n')};
      })};
    }
    const outline=change.files.find(f=>f.name==='outlines.json');
    function info(key) {
      const pages=outline?JSON.parse(outline[key]).pages:course.pages;
      const index=pages.findIndex(p=>p.id===id);
      return index<0?null:{page:index+1,...pages[index]};
    }
    const before=info('before'),after=info('after');
    if(change.page.id!==id && before?.page===after?.page)return null;
    return {operation:change.op,page:id,before,after,folder:change.folder,files:change.files.map(f=>f.name)};
  }
  return {commit,undo,diff,beginEdit,finishEdit};
}
