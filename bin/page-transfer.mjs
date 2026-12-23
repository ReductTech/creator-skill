import fs from 'node:fs';
import path from 'node:path';
import {randomUUID,createHash} from 'node:crypto';
import {fileURLToPath} from 'node:url';
import {spawnSync} from 'node:child_process';
import {readCourses} from '../player-preview/scripts/courses.mjs';
import {registry,pageFiles,emptyDeck} from './pages.mjs';
import {inside,check,text,history} from './page-history.mjs';
import {uuid,validate} from './outline.mjs';

function load(project,module){
 let dir=fs.realpathSync(project);
 if(fs.existsSync(path.join(dir,'outlines.json'))){module=path.basename(dir);dir=path.dirname(dir);}
 if(path.basename(dir)==='modules')dir=path.dirname(dir);
 const root=fs.existsSync(path.join(dir,'modules'))?inside(dir,'modules'):dir;
 const courses=readCourses(root).filter(c=>!module||[c.id,c.alias,c.moduleIdentity?.alias].includes(module));
 check(courses.length===1,'请用 --from-module 或 --to-module 选择唯一课程');
 const course=courses[0];
 const outline=JSON.parse(text(inside(course.directory,'outlines.json')).replace(/^\uFEFF/,''));
 validate(outline.pages);
 check(outline.id===course.id&&outline.moduleIdentity?.id===course.id,'课程身份不一致');
 const entry=outline.ppt?.entry;
 check(/^[\w-]+\.tsx$/.test(entry??''),'需要静态 PPT 入口');
 const src=text(inside(course.directory,entry));
 return {project:dir,course,outline,entry,src,deck:registry(src??emptyDeck,outline.pages)};
}

// Follow local static imports without executing the course. Keep their relative layout.
export function dependencies(root,initial){
 const files=new Map();
 function visit(rel){
  const name=inside(root,rel);
  if(files.has(rel))return;
  const bytes=fs.readFileSync(name);
  files.set(rel,bytes);
  if(!/\.(?:[tj]sx?|mjs|css)$/.test(rel))return;
  const code=bytes.toString('utf8');
  for(const [,spec] of code.matchAll(/(?:\bfrom\s*|\b(?:import|require)\s*\(?\s*|@import\s*)['"](\.[^'"]+)['"]/g)){
   const base=path.posix.join(path.posix.dirname(rel),spec);
   const dest=['','.tsx','.ts','.jsx','.js','.mjs','/index.ts','/index.tsx','/index.js'].map(s=>base+s).find(f=>fs.statSync(inside(root,f),{throwIfNoEntry:false})?.isFile());
   if(!dest)throw Object.assign(new Error('缺少本地依赖 '+spec),{code:'ENOENT'});
   visit(dest);
  }
 }
 visit(initial);
 return files;
}
function selection(project,module,id,source=load(project,module)){
 const page=uuid.test(id.toLowerCase())?source.outline.pages.find(p=>p.id===id.toLowerCase()):/^[1-9]\d*$/.test(id)&&source.outline.pages[Number(id)-1];
 check(page,'源课程中找不到指定页面 UUID 或页码');
 const scene=source.deck.entries.get(page.id);
 check(scene,'该页面尚未实现');
 const {folder,base}=pageFiles(source.course.directory,scene);
 const entry='pages/'+folder+'/'+base+'.tsx';
 const files=dependencies(source.course.directory,entry);
 const attrs=scene.render.openingElement.attributes;
 check(scene.render.openingElement.selfClosing&&attrs.every(a=>a.type==='JSXAttribute'&&(a.name.name==='title'||['StringLiteral','BooleanLiteral','NumericLiteral'].includes(a.value?.expression?.type??a.value?.type)||a.value==null)),'页面依赖自定义入口参数，无法安全迁移');
 const params=attrs.map(a=>a.name.name==='title'?'title={title}':source.src.slice(a.start,a.end)).join(' ');
 return {...source,page,entry,files,params,component:scene.imported.spec.imported.name};
}
function wrapper(s){
 return "import {"+s.component+" as Original} from './source/"+s.entry.slice(0,-4)+"';\n";
}
function identity(page,options){
 return {...page,id:randomUUID(),title:options.title??page.title,snippet:options.snippet??page.snippet??''};
}
export function transfer({project,course,args,options:v}){
 const [op,arg]=args;
 check(args.length<3&&Boolean(arg)!==Boolean(v.page),'请指定一次 --page UUID 或页码');
 if(op==='import')check(v.from&&!v.to,'请指定 --from 本地路径');
 else check(v.to&&!v.from,'请指定 --to 本地路径');
 const sel=selection(v.from||project,v.from? v['from-module']:course.id,arg||v.page);
 const page=identity(sel.page,v);
 const name=v.name??'Imported'+page.id.slice(0,8);
 check(/^[A-Z]\w{0,79}$/.test(name),'--name 需要大写字母开头的英文组件名');
 const payload=new Map(),assets=new Map(),namespace=randomUUID();
 for(const [rel,bytes] of sel.files){
  if(!/\.(?:[jt]sx?|json|css|mjs)$/.test(rel)){payload.set('source/'+rel,bytes);continue;}
  let code=bytes.toString('utf8');
  check(!/moduleAssetUrl\s*\(\s*[^'"\s]/.test(code),'动态素材路径需先改成静态引用');
  code=code.replace(/(moduleAssetUrl\s*\(\s*)(['"])([^'"]+)\2(\s*\))/g,(_,pre,q,ref,end)=>{
   const file=inside(sel.course.directory,'assets/'+ref);
   const dest='imports/'+namespace+'/'+ref.replace(/^imports\/[a-f0-9-]{36}\//,'');
   check(!assets.has(dest)||assets.get(dest).equals(fs.readFileSync(file)),'素材重名冲突 '+ref);
   assets.set(dest,fs.readFileSync(file));
   return pre+q+dest+q+end;
  });
  payload.set('source/'+rel,code.replaceAll(sel.page.id,page.id));
 }
 payload.set(name+'.tsx',wrapper(sel)+'export function '+name+'({title}:{title:string}){return <Original '+sel.params.replaceAll(sel.page.id,page.id)+'/>}\n');
 let target=v.to||project;
 if(op==='export'){
  check(!fs.existsSync(target),'导出目标必须是新目录');
  const init=spawnSync(process.execPath,[fileURLToPath(new URL('../scripts/new_project.mjs',import.meta.url)),target,'--blank'],{encoding:'utf8',windowsHide:true});
  check(init.status===0,init.stderr);
 }
 const dest=load(target,v.to?v['to-module']:course.id);
 const pages=[...dest.outline.pages,page];
 validate(pages);
 dest.deck.add(page.id,name,name,name);
 const updates={[dest.entry]:dest.deck.finish(pages),'outlines.json':JSON.stringify({...dest.outline,...(op==='export'?{title:page.title}:{}),pages},null,2)+'\n'};
 const created=[];
 try{
  for(const [rel,value] of assets){
   const file=inside(dest.course.directory,'assets/'+rel);
   fs.mkdirSync(path.dirname(file),{recursive:true});
   fs.writeFileSync(file,value,{flag:'wx'});created.push(file);
  }
  const result=history(dest.project,dest.course).commit({op,page,folder:name,contents:payload,updates});
  return {...result,project:dest.project,module:dest.course.id,original:sel.page.id,assets:[...assets.keys()],dependencies:[...sel.files.keys()]};
 }catch(error){for(const file of created)fs.unlinkSync(file);throw error;}
}

export function combine({course,project,outline,args,options:v,resolvePage,state}){
 const [op,arg,other]=args;
 const i=resolvePage(arg)-1;
 const pages=[...outline.pages],old=pages[i],updates={};
 const result={op,page:old,updates};
 if(op==='rename'){
  check(args.length<=3&&(other||v.title||v.snippet!==undefined),'请指定标题或 --snippet');
  result.page=pages[i]={...old,title:other??v.title??old.title,snippet:v.snippet??old.snippet};
 }else{
  const src=load(project,course.id);
  const a=selection(project,course.id,old.id);
  if(op==='split'){
   const chars=Array.from(old.snippet||''),at=Number(v.at);
   check(args.length===2&&Number.isInteger(at)&&at>0&&at<chars.length,'请用 --at 指定讲稿中的拆分字符位置');
   const next=identity(old,{title:v.title??old.title+'（续）',snippet:chars.slice(at).join('')});
   pages[i]={...old,snippet:chars.slice(0,at).join('')};
   pages.splice(i+1,0,next);
   result.page=next;
   result.folder='Split'+next.id.slice(0,8);
   const entry=src.deck.entries.get(old.id);
   const {dir,base}=pageFiles(course.directory,entry);
   result.contents=new Map();
   for(const item of fs.readdirSync(dir,{recursive:true,encoding:'utf8'})){
    const rel=item.split(path.sep).join('/');
    if(rel.split('/').includes('_scratchpad'))continue;
    const file=inside(dir,rel);
    if(fs.statSync(file).isFile())result.contents.set(rel,/\.(?:[tj]sx?|json|css)$/.test(rel)?text(file).replaceAll(old.id,next.id):fs.readFileSync(file));
   }
   src.deck.add(next.id,result.folder,result.folder,base,{...entry,id:old.id});
  }else{
   check(args.length===3&&resolvePage(other)===i+2,'合并需要按顺序指定相邻两页');
   const second=pages[i+1],b=selection(project,course.id,second.id);
   result.page=pages[i]={...old,title:v.title??old.title,snippet:[old.snippet,second.snippet].filter(Boolean).join('\n')};
   pages.splice(i+1,1);
   const name='Merged'+randomUUID().slice(0,8);
   const parts=[a,b].map((s,j)=>"import {"+s.component+" as Part"+j+"} from '../../"+s.entry.slice(0,-4)+"';");
   const views=[a,b].map((s,j)=>'<Part'+j+' '+s.params.replace('title={title}','title={'+JSON.stringify(s.page.title)+'}')+' />');
   const code=parts.join('\n')+"\nimport {useState} from 'react';\nexport function "+name+"({title}:{title:string}){const [part,set]=useState(0);return <div aria-label={title} style={{position:'relative',width:1600,height:900}}><div style={{transform:'scale(.93)',transformOrigin:'top center'}}>{part?"+views[1]+":"+views[0]+"}</div><div style={{position:'absolute',bottom:10,width:'100%',textAlign:'center'}}>{"+JSON.stringify([old.title,second.title])+".map((t,i)=><button key={i} style={{fontSize:22,padding:8}} aria-pressed={part===i} onClick={()=>set(i)}>{t}</button>)}</div></div>}\n";
   src.deck.remove(second.id);src.deck.remove(old.id);src.deck.add(old.id,name,name,name);
   result.folder=name;result.contents=new Map([[name+'.tsx',code]]);
   delete state.pages[second.id];
   if(state.samplePages){state.samplePages=state.samplePages.filter(id=>id!==second.id);if(!state.samplePages.length)delete state.samplePages;}
   updates.progress=JSON.stringify(state,null,2)+'\n';
  }
  updates[src.entry]=src.deck.finish(pages);
 }
 validate(pages);
 updates['outlines.json']=JSON.stringify({...outline,pages},null,2)+'\n';
 return history(project,course).commit(result);
}

// Parse the deck once per command. false means missing, null means a custom
// implementation we cannot reliably fingerprint.
export function pageSources(course,outline){
 const cache=new Map();
 const entry=outline.ppt?.entry ?? outline.entry;
 let source;
 function inspect(id){
  if(!entry)return false;
  if(!source){
   const src=text(inside(course.directory,entry));
   if(!src?.trim())return false;
   source={course,outline,src,deck:registry(src,outline.pages)};
  }
  if(!source.deck.entries.has(id))return false;
  const {entry:pageEntry,files,params}=selection(course.directory,course.id,id,source);
  const hash=createHash('sha256').update(pageEntry).update(params);
  for(const [name,data] of files){
   hash.update(name).update(data);
   for(const [,ref] of data.toString().matchAll(/moduleAssetUrl\s*\(\s*['"]([^'"]+)['"]/g)){
    hash.update(fs.readFileSync(inside(course.directory,'assets/'+ref)));
   }
  }
  return hash.digest('hex');
 }
 return id=>{
  if(!cache.has(id)){
   try{cache.set(id,inspect(id));}
   catch(error){cache.set(id,error.code==='ENOENT'?false:null);}
  }
  return cache.get(id);
 };
}

