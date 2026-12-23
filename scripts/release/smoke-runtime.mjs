import fs from 'node:fs/promises';
import path from 'node:path';
import os from 'node:os';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import assert from 'node:assert/strict';

const cli=path.resolve(process.argv[3] ?? fileURLToPath(new URL('../../bin/creator.mjs',import.meta.url)));
const runtime=process.argv[2] && process.argv[2]!=='-' ? path.resolve(process.argv[2]) : undefined;
const work=await fs.mkdtemp(path.join(os.tmpdir(),'creator-runtime-smoke-'));
const env={...process.env,PYTHONNOUSERSITE:'1',PYTHONDONTWRITEBYTECODE:'1',
  CREATOR_SKILL_LOCAL_STATE:path.join(work,'state'),SHUKU_ROOT:path.join(work,'no-shuku'),
  PATH:[path.dirname(process.execPath),...(process.platform==='win32'?
    [path.join(process.env.SystemRoot??'C:/Windows','System32'),process.env.SystemRoot??'C:/Windows']:['/usr/bin','/bin'])].join(path.delimiter)};
for(const key of ['CREATOR_PYTHON','CREATOR_RUNTIME_DIR','CREATOR_RUNTIME_PYTHON','CREATOR_RUNTIME_ROOT',
  'CREATOR_SKILL_PROJECT_ROOT','CREATOR_SKILL_PACK_MODULE','CREATOR_SKILL_CHECK_MODE','PYTHONPATH','PYTHONHOME',
  'PLAYWRIGHT_BROWSERS_PATH','CREATOR_SKILL_TEST_SHUKU_ROOT','CREATOR_TEST_SHUKU_ROOT']) delete env[key];
if(runtime)env.CREATOR_RUNTIME_DIR=runtime;
async function execute(exe,args,childEnv=env) {
  return await new Promise((resolve,reject)=>{
    const child=spawn(exe,args,{cwd:work,env:childEnv,windowsHide:true});
    let stdout='',stderr='';
    child.stdout.on('data',b=>stdout+=b);child.stderr.on('data',b=>stderr+=b);
    const timer=setTimeout(()=>child.kill(),240000);
    child.on('error',error=>{clearTimeout(timer);reject(error);});
    child.on('exit',code=>{clearTimeout(timer);code===0?resolve(stdout):reject(Error(args.join(' ')+'\n'+stderr+'\n'+stdout));});
  });
}
async function command(...args) {
  return JSON.parse(await execute(process.execPath,[cli,...args]));
}
assert.equal((await command('check','docs')).status,'passed');
const index=await command('guide','--list');
assert.equal((await command('agent')).stage,'start');
await fs.writeFile(path.join(work,'plan.json'),JSON.stringify({title:'Demo',pages:[{title:'Demo page'}]}));
const draft=await command('init','draft','--outline','plan.json','--mode','draft');
const task=await command('agent','--project',draft.project,'--scaffold');
assert.equal(task.stage,'implement');
assert.ok(task.created && task.source);
await fs.access(task.source);
assert.equal((await command('agent','--project',draft.project,'--scaffold')).id,task.id);
assert.equal((await command('screenshot','1','--project',draft.project)).pages[0].id,task.id);
for(const file of Object.values(index.guides)) await fs.access(path.join(index.root,file));
await fs.access(index.trackingExample);
await fs.access(path.join(index.guideDir,'CreatorGuide.tsx'));
assert.ok((await fs.readdir(index.examples)).length>=10);
assert.ok((await command('skill','--search','submitPresentationData')).matches.some(m=>m.reference==='tracking'));
const runtimeStatus=await command('runtime','status');
assert.equal(runtimeStatus.bundled,true);
assert.equal((await command('runtime','verify')).ok,true);
for(const group of ['preview','capture','media','skill','upload']) {
  assert.equal((await command('doctor','--group',group)).status,'passed',group);
}
const course=await command('init',path.join(work,'lesson'));
const assets=path.join(course.modulePath,'assets');
await fs.mkdir(assets);
await execute(runtimeStatus.python,['-c',`
from PIL import Image
import pathlib,sys,wave
root=pathlib.Path(sys.argv[1])
Image.new('RGB',(2000,1125),'teal').save(root/'image.png')
with wave.open(str(root/'tone.wav'),'wb') as f:
 f.setnchannels(1);f.setsampwidth(2);f.setframerate(8000);f.writeframes(b'\\x00\\x00'*4000)
`,assets]);
const ffmpeg=path.join(runtimeStatus.root,'bin','ffmpeg'+(process.platform==='win32'?'.exe':''));
await execute(ffmpeg,['-hide_banner','-loglevel','error','-f','lavfi','-i','color=c=blue:s=320x180:d=0.5',
  '-c:v','mpeg4',path.join(assets,'clip.avi')]);
await fs.writeFile(path.join(course.modulePath,'media.json'),JSON.stringify({
 image:'assets/image.png',audio:'assets/tone.wav',video:'assets/clip.avi',
}));
const compressed=await command('compress','all',course.project,'--apply','--output',path.join(work,'compressed'));
assert.equal(compressed.status,'passed');
assert.equal(compressed.counts.imageConverted,1);assert.equal(compressed.counts.audioConverted,1);assert.equal(compressed.counts.videoConverted,1);
const screenshot=await command('screenshot','--all','--contact-sheet','--project',course.project);
assert.equal(screenshot.ok,true);
assert.equal(screenshot.pages.length,2);
for(const page of screenshot.pages) {
 const png=await fs.readFile(page.screenshot);
 assert.equal(png.readUInt32BE(16),1600);assert.equal(png.readUInt32BE(20),900);
}
const pack=await command('prepare',course.project);
assert.equal(pack.submissionReady,true);
assert.equal(pack.outputCreated,true);
assert.equal(pack.uploadAuthorized??false,false);
console.log(JSON.stringify({ok:true,platform:runtimeStatus.platform,work,screenshot:screenshot.contactSheet,
  output:pack.output,notes:'No user Python, pip or FFmpeg is required. Offline system libraries remain OS-specific.'},null,2));

