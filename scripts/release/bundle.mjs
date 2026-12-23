// Build one offline npm tarball using the same release inputs as the split packages.
import fs from 'node:fs/promises';
import path from 'node:path';
import {execFileSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {platform,runtimePackage} from '../../bin/runtime.mjs';

const repo=fileURLToPath(new URL('../../',import.meta.url));
const dest=path.resolve(process.argv[3]??path.join(repo,'release-build'));
const runtime=path.resolve(process.argv[2]??path.join(dest,platform));
const read=async file=>JSON.parse(await fs.readFile(file,'utf8'));
const pkg=await read(path.join(repo,'package.json'));
const dep=await read(path.join(runtime,'package.json'));
if (dep.name!==runtimePackage || dep.version!==pkg.version)throw Error('需要匹配的平台运行包 '+runtimePackage+'@'+pkg.version);
await fs.mkdir(dest,{recursive:true});
const stage=await fs.mkdtemp(path.join(dest,'bundle-'));
const npm=process.env.npm_execpath??path.join(path.dirname(process.execPath),'node_modules/npm/bin/npm-cli.js');
const run=(cwd,...args)=>execFileSync(process.execPath,[npm,...args],{
  cwd,encoding:'utf8',windowsHide:true,maxBuffer:64*1024*1024,stdio:['ignore','pipe','inherit']
});
try {
  // Use npm's file allowlist. Do not copy a checkout, user courses or local settings.
  // npm redacts UUID segments in JSON file listings, so extract its archive.
  const [main]=JSON.parse(run(repo,'pack','--json','--ignore-scripts','--pack-destination',stage));
  execFileSync('tar',['-xzf',main.filename,'--strip-components=1'],{cwd:stage,windowsHide:true});
  await fs.unlink(path.join(stage,main.filename));
  const lock=await read(path.join(repo,'package-lock.json'));
  for(const id of Object.keys(pkg.optionalDependencies))delete lock.packages['node_modules/'+id];
  delete lock.packages[''].optionalDependencies;
  delete pkg.optionalDependencies;
  const write=async (name,data)=>fs.writeFile(path.join(stage,name),JSON.stringify(data,null,2)+'\n');
  await write('package.json',pkg);
  await write('package-lock.json',lock);
  run(stage,'ci','--include=optional','--ignore-scripts','--prefer-offline','--no-audit','--no-fund');
  await fs.rm(path.join(stage,'package-lock.json'));
  await fs.rm(path.join(stage,'node_modules','.package-lock.json'),{force:true});
  const target=path.join(stage,'node_modules',runtimePackage);
  await fs.mkdir(target,{recursive:true});
  for (const key of [...dep.files,'package.json']) {
    await fs.cp(path.join(runtime,key),path.join(target,key),{recursive:true});
  }
  pkg.dependencies[runtimePackage]=pkg.version;
  Object.assign(pkg,{os:dep.os,cpu:dep.cpu,libc:dep.libc,bundleDependencies:true,private:true});
  await write('package.json',pkg);
  const [archive]=JSON.parse(run(stage,'pack','--ignore-scripts','--json','--pack-destination',stage));
  if(!archive.bundled.includes(runtimePackage))throw Error('平台运行包未进入安装包');
  const output=path.join(dest,`creator-cli-${pkg.version}-${platform}.tgz`);
  await fs.rename(path.join(stage,archive.filename),output);
  console.log(JSON.stringify({output,platform,bytes:archive.size,integrity:archive.integrity}));
} finally {
  // Only the unique staging directory created by this process.
  await fs.rm(stage,{recursive:true,force:true,maxRetries:3});
}
