import fs from 'node:fs/promises';
import {createReadStream} from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
import {createHash} from 'node:crypto';
import {createRequire} from 'node:module';

const repo=fileURLToPath(new URL('../../',import.meta.url));
const sources=JSON.parse(await fs.readFile(new URL('python-sources.json',import.meta.url),'utf8'));
const pkg=JSON.parse(await fs.readFile(path.join(repo,'package.json'),'utf8'));
const key=process.platform+'-'+process.arch, source=sources.platforms[key];
if (!source) throw Error('暂不支持构建平台 '+key);
const output=path.resolve(process.argv[2] ?? path.join(repo,'release-build',key));
const inside=(parent,file)=>file.startsWith(parent+path.sep);
if ([repo,path.parse(output).root].includes(output) || inside(output,repo)) throw Error('无效输出目录');
try { await fs.mkdir(output,{recursive:false}); } catch(e) {
  if(e.code==='ENOENT') {await fs.mkdir(path.dirname(output),{recursive:true});await fs.mkdir(output);}
  else throw Error('输出目录必须尚不存在：'+output,{cause:e});
}
function run(exe,args,env=process.env) {
  return new Promise((resolve,reject)=>{
    console.error('+',exe,args.join(' '));
    const child=spawn(exe,args,{cwd:output,stdio:'inherit',windowsHide:true,env});
    child.on('error',reject);
    child.on('exit',code=>code===0?resolve():reject(Error('命令失败，退出码 '+code)));
  });
}
const archive=path.join(output,'python.tar.gz');
const filename='cpython-'+sources.version+'+'+sources.release+'-'+source.target+'-install_only_stripped.tar.gz';
const url='https://github.com/astral-sh/python-build-standalone/releases/download/'+sources.release+'/'+encodeURIComponent(filename);
await run(process.platform==='win32'?'curl.exe':'curl',[
  '--fail','--location','--retry','3','--connect-timeout','30','--max-time','600',
  '--output',archive,url,
]);
const hash=createHash('sha256');
for await (const chunk of createReadStream(archive)) hash.update(chunk);
if(hash.digest('hex')!==source.sha256) throw Error('Python SHA256 校验失败');
await run('tar',['-xf',archive,'-C',output]);
await fs.unlink(archive);
const python=path.join(output,'python',process.platform==='win32'?'python.exe':'bin/python3');
const env={...process.env,PYTHONNOUSERSITE:'1',PYTHONDONTWRITEBYTECODE:'1',
  PIP_INDEX_URL:'https://pypi.org/simple', PIP_CONFIG_FILE:process.platform==='win32'?'NUL':'/dev/null',
  PLAYWRIGHT_BROWSERS_PATH:path.resolve(process.env.CREATOR_BROWSER_CACHE ?? path.join(output,'browsers')),PYTHONIOENCODING:'utf-8'};
delete env.PYTHONHOME; delete env.PYTHONPATH;
await run(python,['-m','pip','install','--disable-pip-version-check','--report',path.join(output,'python-install-report.json'),'-r',fileURLToPath(new URL('requirements.txt',import.meta.url))],env);
await run(python,['-m','pip','check'],env);
await run(python,['-m','playwright','install','chromium','--only-shell'],env);
const browsers=path.join(output,'browsers');
if(env.PLAYWRIGHT_BROWSERS_PATH!==browsers) {
  await fs.mkdir(browsers);
  for(const entry of await fs.readdir(env.PLAYWRIGHT_BROWSERS_PATH)) {
    if (/^(chromium_headless_shell-|ffmpeg-|winldd-)/.test(entry)) {
      await fs.cp(path.join(env.PLAYWRIGHT_BROWSERS_PATH,entry),path.join(browsers,entry),{recursive:true,dereference:true});
    }
  }
}
await fs.rm(path.join(browsers,'.links'),{recursive:true,force:true});

// Vendor already-packaged native media binaries at release time.
const media=path.join(output,'media-build');
await fs.mkdir(media);
await fs.writeFile(path.join(media,'package.json'),JSON.stringify({private:true,name:'creator-media-build',version:'0.0.0'}));
const npmScript=process.env.npm_execpath ?? path.join(path.dirname(process.execPath),'node_modules/npm/bin/npm-cli.js');
await run(process.execPath,[npmScript,'install','--prefix',media,'--no-audit','--no-fund','ffmpeg-ffprobe-static@6.1.1','--registry=https://registry.npmjs.org']);
const require=createRequire(path.join(media,'package.json'));
const mediaPackage=require('ffmpeg-ffprobe-static');
const ffmpeg={path:mediaPackage.ffmpegPath,version:'6.1.1'}, ffprobe={path:mediaPackage.ffprobePath,version:'6.1.1'};
for(const [label,binary] of Object.entries({ffmpeg:ffmpeg.path,ffprobe:ffprobe.path})) {
  if(!binary)throw Error('缺少 '+label+' 平台二进制');
  await run(binary,['-version']);
}
await fs.mkdir(path.join(output,'bin'));
const notices=path.join(output,'licenses');
await fs.mkdir(notices);
for(const [name,module] of Object.entries({ffmpeg,ffprobe})) {
  const dest=path.join(output,'bin',name+(process.platform==='win32'?'.exe':''));
  await fs.copyFile(module.path,dest);
  if(process.platform!=='win32') await fs.chmod(dest,0o755);
  const folder=path.dirname(module.path);
  for(const file of await fs.readdir(folder)) {
    if(/license|copying|readme|package.json/i.test(file)) await fs.copyFile(path.join(folder,file),path.join(notices,name+'-'+file));
  }
}
await fs.writeFile(path.join(output,'media-versions.json'),JSON.stringify({ffmpeg:ffmpeg.version,ffprobe:ffprobe.version},null,2));
await fs.cp(new URL('requirements.txt',import.meta.url),path.join(output,'requirements.txt'));
await fs.writeFile(path.join(output,'THIRD_PARTY_NOTICES.md'),`# Bundled runtime

Python comes from python-build-standalone release ${sources.release}, CPython ${sources.version}.
Python distribution license files are retained in python/.
Installed dependency licenses remain in their package and dist-info directories.

Chromium and Playwright are included for headless rendering. Their license files remain in browsers/ and Python packages.
Media binary package licenses, version and upstream source links are retained in licenses/ and media-versions.json.
FFmpeg licensing depends on the selected platform build and configured codecs. Review that build's corresponding source and redistribution obligations before publishing.
GPU model weights, PowerPoint and OSS credentials are not included.
`);
await fs.copyFile(path.join(media,'package-lock.json'),path.join(notices,'media-package-lock.json'));
await fs.rm(media,{recursive:true,force:true});
await fs.writeFile(path.join(output,'package.json'),JSON.stringify({
 name:'@creator-skill/runtime-'+key,version:pkg.version,private:false,os:[process.platform],cpu:[process.arch],
 ...(process.platform==='linux'?{libc:['glibc']}:{}),
 description:'Creator bundled Python, Chromium and media runtime for '+key,
 files:['python/','browsers/','bin/','licenses/','requirements.txt','python-install-report.json','media-versions.json','runtime.json','THIRD_PARTY_NOTICES.md'],
},null,2)+'\n');
const files={};
async function walk(folder) {
 for(const item of await fs.readdir(folder,{withFileTypes:true})) {
  const full=path.join(folder,item.name),relative=path.relative(output,full).replaceAll(path.sep,'/');
  if(item.isSymbolicLink()) {
    const target=await fs.realpath(full);
    if(!inside(output,target))throw Error('运行环境含越界链接 '+relative);
    const replacement=full+'.creator-copy';
    const stat=await fs.stat(full);
    await fs.cp(full,replacement,{recursive:stat.isDirectory(),dereference:true});
    await fs.unlink(full);
    await fs.rename(replacement,full);
    if(stat.isDirectory()) {await walk(full);continue;}
  }
  if(item.isDirectory()) await walk(full);
  else if(item.isFile() || item.isSymbolicLink()) {
   const h=createHash('sha256');for await(const chunk of createReadStream(full))h.update(chunk);
   files[relative]=h.digest('hex');
  }
 }
}
await walk(output);
await fs.writeFile(path.join(output,'runtime.json'),JSON.stringify({
 platform:key,python:path.relative(output,python).replaceAll(path.sep,'/'),pythonSource:{url,sha256:source.sha256},files,
},null,2));
console.error('运行包已构建',output);

