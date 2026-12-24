import fs from 'node:fs';
import path from 'node:path';
import {randomUUID} from 'node:crypto';

export function localFolder(project,...parts) {
  let dir=project;
  for (const part of ['.creator',...parts]) {
    if (part!=='.creator' && !/^[a-z0-9-]+$/i.test(part)) throw Error('无效的本地记录目录');
    dir=path.join(dir,part);
    const stat=fs.lstatSync(dir,{throwIfNoEntry:false});
    if (stat && !stat.isDirectory()) throw Error('本地记录目录不能是链接或文件');
  }
  return dir;
}

function file(dir,name) {
  const dest=path.join(dir,name);
  const stat=fs.lstatSync(dest,{throwIfNoEntry:false});
  if (stat && !stat.isFile()) throw Error('本地记录格式错误');
  return dest;
}

export function feedbackStore(project,course) {
  const folder=()=>localFolder(project,'feedback',course);
  const item=id=>{
    if (!/^[1-9]\d*$/.test(String(id))) throw Error('请指定有效的批注编号');
    return localFolder(project,'feedback',course,String(id));
  };
  function read(id) {
    const source=file(item(id),'note.json');
    if (!fs.existsSync(source)) throw Error('未找到批注 '+id);
    const note=JSON.parse(fs.readFileSync(source,'utf8'));
    if (note.id!==Number(id) || note.course!==course) throw Error('批注身份不一致');
    return note;
  }
  function save(note) {
    const dir=item(note.id);
    const temp=path.join(dir,randomUUID()+'.tmp');
    fs.writeFileSync(temp,JSON.stringify(note,null,2)+'\n',{flag:'wx'});
    fs.renameSync(temp,file(dir,'note.json'));
  }
  function list() {
    return fs.existsSync(folder()) ? fs.readdirSync(folder()).filter(id=>/^[1-9]\d*$/.test(id) &&
      fs.existsSync(file(item(id),'note.json'))).map(read).sort((a,b)=>a.id-b.id) : [];
  }
  function create({page,revision,marks,comment,screenshot,marked,live}) {
    if (typeof comment!=='string'||!comment.trim()||comment.length>2000||
        !Array.isArray(marks)||(!live&&!marks.length)||marks.length>32) throw Error('请标记区域并填写修改意见');
    const clean=marks.map(({type,x,y,x2,y2})=>{
      if (!['rect','arrow'].includes(type)||![x,y,x2,y2].every(Number.isInteger)||
        Math.min(x,x2,y,y2)<0||Math.max(x,x2)>1600||Math.max(y,y2)>900||
        (type==='rect' ? x>=x2||y>=y2 : x===x2&&y===y2)) throw Error('批注坐标无效');
      return {type,x,y,x2,y2};
    });
    function png(input) {
      if (typeof input!=='string'||!input.startsWith('data:image/png;base64,')) throw Error('未取得页面截图');
      const bytes=Buffer.from(input.slice(22),'base64');
      if (bytes.length<45||bytes.subarray(0,8).toString('hex')!=='89504e470d0a1a0a'||
        bytes.readUInt32BE(16)!==1600||bytes.readUInt32BE(20)!==900) throw Error('需要 1600×900 的 PNG 截图');
      return bytes;
    }
    const before=png(screenshot),overlay=png(marked);
    fs.mkdirSync(folder(),{recursive:true});
    const id=fs.readdirSync(folder()).reduce((n,k)=>/^[1-9]\d*$/.test(k)?Math.max(n,Number(k)):n,0)+1;
    fs.mkdirSync(item(id));
    const note={id,course,page,revision,createdAt:new Date().toISOString(),status:'open',
      ...(live?{live}:{}),canvas:{width:1600,height:900},marks:clean,comment:comment.trim()};
    fs.writeFileSync(file(item(id),'before.png'),before,{flag:'wx'});
    fs.writeFileSync(file(item(id),'marked.png'),overlay,{flag:'wx'});
    save(note);
    return note;
  }
  function image(id,side) {
    if (!['before','marked','after'].includes(side)) throw Error('未知图像');
    return file(item(id),side+'.png');
  }
  function show(id) {
    const note=read(id);
    return {...note,before:image(id,'before'),marked:fs.existsSync(image(id,'marked'))?image(id,'marked'):undefined,...(note.status==='resolved'?{after:image(id,'after')}:{})};
  }
  function resolve(id,after,revision,afterActions) {
    const note=read(id);
    if (note.status!=='open') throw Error('该批注已处理');
    fs.copyFileSync(after,image(id,'after'),fs.constants.COPYFILE_EXCL);
    try { save({...note,status:'resolved',resolvedAt:new Date().toISOString(),afterRevision:revision,afterActions}); }
    catch(error) { fs.unlinkSync(image(id,'after'));throw error; }
    return show(id);
  }
  function reopen(id) {
    const note=read(id);
    if(note.status!=='resolved')throw Error('只能重开已处理的批注');
    const old=image(id,'after'),saved=file(item(id),'after-'+randomUUID()+'.png');
    fs.renameSync(old,saved);
    try {save({...note,status:'open',resolvedAt:undefined,afterRevision:undefined,afterActions:undefined,
      rounds:[...(note.rounds||[]),{image:path.basename(saved),resolvedAt:note.resolvedAt,revision:note.afterRevision}]});}
    catch(e){fs.renameSync(saved,old);throw e;}
    return show(id);
  }
  function exportNotes(dest){
    fs.mkdirSync(dest);
    const notes=list();
    for(const note of notes){
      const target=path.join(dest,String(note.id));
      fs.mkdirSync(target);
      for(const name of fs.readdirSync(item(note.id))){
        if(/^(?:before|marked|after(?:-[a-f0-9-]+)?)\.png$/.test(name))
          fs.copyFileSync(file(item(note.id),name),path.join(target,name));
      }
    }
    fs.writeFileSync(path.join(dest,'feedback.json'),JSON.stringify(notes,null,2));
    return {directory:dest,count:notes.length};
  }
  return {list,create,read,show,image,resolve,reopen,exportNotes};
}

// Only the local preview shell may submit notes. The sandboxed course has an opaque origin.
export async function feedbackRequest(req,res,url,{project,course,json,snapshot}) {
  const fail=(message,status=400)=>json(res,{error:message},status);
  const host='127.0.0.1:'+req.socket.localPort;
  if (!course || req.headers.host!==host) return fail('未找到本地课程',404);
  const store=feedbackStore(project,course.id);
  try {
    if (req.method==='GET') {
      const side=url.searchParams.get('image');
      if (!side) return json(res,store.list());
      const id=url.searchParams.get('id');
      const note=store.read(id);
      if (side==='after' && note.status!=='resolved') return fail('尚未处理',404);
      const data=fs.readFileSync(store.image(id,side));
      res.writeHead(200,{'Content-Type':'image/png','Cache-Control':'no-store','X-Content-Type-Options':'nosniff'});
      return res.end(data);
    }
    if (req.method!=='POST' || req.headers.origin!=='http://'+host ||
      req.headers['content-type']!=='application/json') return fail('仅支持本地播放器提交',403);
    let length=0;
    const chunks=[];
    for await (const chunk of req) {
      if ((length+=chunk.length)>16*1024*1024) return fail('截图过大',413);
      chunks.push(chunk);
    }
    const body=JSON.parse(Buffer.concat(chunks).toString('utf8'));
    const {sourceHash:revision}=await snapshot(course,false,true);
    if (course.kind==='live') {
      if (body.revision!==revision) return fail('演播已更新，请重新标注。',409);
      const doc=JSON.parse(fs.readFileSync(path.join(course.directory,'live.json'),'utf8').replace(/^\uFEFF/,''));
      const {startMs,endMs}=body.live||{};
      let offset=0,scene;
      for(const item of doc.scenes){
        if(startMs>=offset)scene=item;
        offset+=item.durationMs;
      }
      if (!scene || !Number.isSafeInteger(startMs)||!Number.isSafeInteger(endMs)||
          startMs<0||endMs<startMs||endMs>offset) return fail('批注时间超出范围');
      body.page=scene.id;
      body.live={startMs,endMs,scene:scene.title,entry:scene.entry};
      return json(res,store.create(body),201);
    }
    delete body.live;
    const outline=JSON.parse(fs.readFileSync(path.join(course.directory,'outlines.json'),'utf8').replace(/^\uFEFF/,''));
    if (body.revision!==revision || !outline.pages.some(p=>p.id===body.page))
      return fail('课件已变化，请在最新页面重新标记。',409);
    return json(res,store.create(body),201);
  } catch (e) { return fail(e.code||e instanceof SyntaxError?'无法读取或保存批注':e.message); }
}
