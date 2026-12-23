import {test} from 'node:test';
import assert from 'node:assert/strict';
import fs from 'node:fs';
import path from 'node:path';
import os from 'node:os';
import {createHash} from 'node:crypto';
import {spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

const moduleURL=new URL('../../bin/runtime.mjs',import.meta.url).href;
const root=fileURLToPath(new URL('../../',import.meta.url));
const platform=process.platform+'-'+process.arch;
function fixture(t) {
 const dir=fs.mkdtempSync(path.join(os.tmpdir(),'creator-runtime-test-'));
 t.after(()=>fs.rmSync(dir,{recursive:true,force:true}));
 const ext=process.platform==='win32'?'.exe':'';
 const files={'python/test-python':'python', ['bin/ffmpeg'+ext]:'ffmpeg', ['bin/ffprobe'+ext]:'ffprobe','browsers/sample':'browser'};
 const hashes={};
 for(const [file,value] of Object.entries(files)) {
  fs.mkdirSync(path.dirname(path.join(dir,file)),{recursive:true});
  fs.writeFileSync(path.join(dir,file),value);
  hashes[file]=createHash('sha256').update(value).digest('hex');
 }
 const manifest={platform,python:'python/test-python',files:hashes};
 fs.writeFileSync(path.join(dir,'runtime.json'),JSON.stringify(manifest));
 return {dir,manifest};
}
function run(dir,script) {
 return spawnSync(process.execPath,['--input-type=module','-e',
  `import {setupRuntime,verifyRuntime} from ${JSON.stringify(moduleURL)}; `+script],
  {env:{...process.env,CREATOR_RUNTIME_DIR:dir},encoding:'utf8'});
}
test('bundled runtime paths are isolated and actual file hashes verified',t=>{
 const {dir}=fixture(t);
 const proc=run(dir,`const r=setupRuntime(); const v=await verifyRuntime(r); console.log(JSON.stringify({v,python:process.env.CREATOR_RUNTIME_PYTHON,home:process.env.PYTHONHOME}));`);
 assert.equal(proc.status,0,proc.stderr);
 const result=JSON.parse(proc.stdout);
 assert.equal(result.v.ok,true);
 assert.equal(result.python,path.join(dir,'python/test-python'));
 assert.equal(result.home,undefined);
 fs.appendFileSync(path.join(dir,'browsers/sample'),'tampered');
 const bad=run(dir,'console.log(JSON.stringify(await verifyRuntime(setupRuntime())));');
 assert.equal(JSON.parse(bad.stdout).ok,false);
});
test('rejects platform mismatch and paths outside package',t=>{
 const {dir,manifest}=fixture(t);
 manifest.platform='other-platform';
 fs.writeFileSync(path.join(dir,'runtime.json'),JSON.stringify(manifest));
 assert.notEqual(run(dir,'setupRuntime();').status,0);
 manifest.platform=platform;manifest.python='../package.json';
 fs.writeFileSync(path.join(dir,'runtime.json'),JSON.stringify(manifest));
 assert.notEqual(run(dir,'setupRuntime();').status,0);
});
test('every supported platform package follows root release version',()=>{
 const pkg=JSON.parse(fs.readFileSync(path.join(root,'package.json'),'utf8'));
 const versions=Object.values(pkg.optionalDependencies);
 assert.equal(versions.length,5);
 assert.ok(versions.every(v=>v===pkg.version));
 const sources=JSON.parse(fs.readFileSync(path.join(root,'scripts/release/python-sources.json'),'utf8'));
 for(const name of Object.keys(pkg.optionalDependencies)) {
  const platform=name.replace('@creator-skill/runtime-','');
  assert.match(sources.platforms[platform].sha256,/^[a-f0-9]{64}$/);
 }
});


test('extracted source without .git can run Python, installed main package still needs a runtime', t => {
  const dir = fs.mkdtempSync(path.join(os.tmpdir(), 'creator-source-'));
  t.after(() => fs.rmSync(dir, {recursive:true, force:true}));
  fs.mkdirSync(path.join(dir, 'bin'));
  fs.copyFileSync(fileURLToPath(moduleURL), path.join(dir, 'bin/runtime.mjs'));
  const env = {...process.env};
  for (const name of ['CREATOR_RUNTIME_DIR', 'CREATOR_RUNTIME_PYTHON', 'CREATOR_PYTHON']) delete env[name];
  const run = () => spawnSync(process.execPath, ['--input-type=module', '-e',
    "import {setupRuntime,pythonCommand} from './bin/runtime.mjs'; console.log(setupRuntime().sourceCheckout); pythonCommand()"],
    {cwd:dir, env, encoding:'utf8'});
  const installed = run();
  assert.notEqual(installed.status, 0);
  assert.match(installed.stderr, /平台运行包/);
  fs.mkdirSync(path.join(dir, 'scripts/tests'), {recursive:true});
  const source = run();
  assert.equal(source.status, 0, source.stderr);
  assert.equal(source.stdout.trim(), 'true');
});
