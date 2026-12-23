import fs from 'node:fs/promises';
import crypto from 'node:crypto';
import path from 'node:path';

const ignored=new Set(['node_modules','.git','.creator','_scratchpad','dist','__pycache__']);

// The player polls for filesystem changes. Only hash actual contents when
// compiling or recording a version, never read large media on every poll.
export async function snapshot(course,includeBytes,hashContents=includeBytes) {
  const files={},signature=[];
  const hash=crypto.createHash('sha256');
  async function walk(dir,prefix) {
    const children=await fs.readdir(dir,{withFileTypes:true});
    for(const item of children.sort((a,b)=>a.name.localeCompare(b.name))) {
      if(ignored.has(item.name)||item.name.startsWith('.env'))continue;
      if(item.isSymbolicLink())throw Error('课件不允许符号链接');
      const file=path.join(dir,item.name),name=prefix+'/'+item.name;
      if(item.isDirectory())await walk(file,name);
      else if(item.isFile()) {
        const stat=await fs.stat(file);
        signature.push([name,stat.size,stat.mtimeMs]);
        if(hashContents||includeBytes) {
          const data=await fs.readFile(file);
          hash.update(JSON.stringify([name,data.length]));
          hash.update(data);
          if(includeBytes)files[name]=data.toString('base64');
        }
      }
    }
  }
  await walk(course.directory,course.id);
  return {revision:crypto.createHash('sha256').update(JSON.stringify(signature)).digest('hex'),
    sourceHash:hashContents?hash.digest('hex'):undefined,files};
}
