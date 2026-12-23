import fs from 'node:fs/promises';
import path from 'node:path';

// Only expose first-frame images for registered pages. Ignore paths stored in
// reports; a project may have been moved, or authored on another computer.
async function regular(dir,name,folder=false) {
  const file=path.join(dir,name);
  const stat=await fs.lstat(file).catch(()=>null);
  if(!stat || (folder?!stat.isDirectory():!stat.isFile()))return;
  return {file,stat};
}
async function child(dir,...names){
  for(const name of names){
    const part=await regular(dir,name,true);
    if(!part)return;
    dir=part.file;
  }
  return dir;
}
async function index(course){
  const images=new Map();
  const pages=new Set(course.pages.map(p=>p.id));
  const captures=await child(course.directory,'_scratchpad','screenshots');
  if(captures){
    const reports=await Promise.all((await fs.readdir(captures)).filter(n=>/^capture-[\w-]+$/.test(n)).map(async name=>{
      const dir=await child(captures,name);
      return dir&&regular(dir,'report.json');
    }));
    for(const report of reports.filter(Boolean).sort((a,b)=>b.stat.mtimeMs-a.stat.mtimeMs)){
      if(images.size===pages.size)break;
      if(report.stat.size>4*1024*1024)continue;
      try{
        const data=JSON.parse(await fs.readFile(report.file,'utf8'));
        for(const row of data.pages){
          if(!pages.has(row.id)||images.has(row.id)||row.mode!=='ppt')continue;
          const name=path.win32.basename(row.screenshot);
          if(!/^ppt-\d+\.png$/.test(name))continue;
          const found=await regular(path.dirname(report.file),name);
          if(found)images.set(row.id,found);
        }
      }catch{/* Ignore incomplete captures. */}
    }
  }
  const thumbs=await child(course.directory,'assets','shuku-thumbnails');
  if(thumbs)for(const id of pages){
    if(images.has(id)||!/^[a-f0-9-]{36}$/.test(id))continue;
    const found=await regular(thumbs,id+'.webp');
    if(found)images.set(id,found);
  }
  return images;
}
export function posters(courses){
  const cache=new Map();
  return async (req,res,url)=>{
    const course=courses.find(c=>c.id===url.searchParams.get('course'));
    if(!course||req.headers.host!=='127.0.0.1:'+req.socket.localPort||req.headers['sec-fetch-site']!=='same-origin'){
      res.writeHead(404);res.end();return;
    }
    let entry=cache.get(course.id);
    if(!entry||Date.now()-entry.time>3000){
      entry={time:Date.now(),result:index(course)};
      cache.set(course.id,entry);
    }
    const poster=(await entry.result).get(url.searchParams.get('page'));
    if(!poster||poster.stat.size>16*1024*1024){res.writeHead(204);res.end();return;}
    const type=poster.file.endsWith('.webp')?'image/webp':'image/png';
    const bytes=await fs.readFile(poster.file);
    res.writeHead(200,{'Content-Type':type,'X-Content-Type-Options':'nosniff','Cache-Control':'private, no-cache',
      'Last-Modified':poster.stat.mtime.toUTCString(),'Content-Length':bytes.length});
    res.end(bytes);
  };
}
