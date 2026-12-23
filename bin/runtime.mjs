import fs, {createReadStream} from 'node:fs';
import path from 'node:path';
import {createRequire} from 'node:module';
import {createHash} from 'node:crypto';
import {spawnSync} from 'node:child_process';

const require = createRequire(import.meta.url);
// Source archives include the test suite. package.json excludes it from npm tarballs.
const sourceCheckout = fs.existsSync(new URL('../.git', import.meta.url)) ||
  fs.existsSync(new URL('../scripts/tests/', import.meta.url));
export const platform = process.platform+'-'+process.arch;
export const runtimePackage = '@creator-skill/runtime-'+platform;
const supported = ['win32-x64','darwin-x64','darwin-arm64','linux-x64','linux-arm64'];
export function runtimeLocation() {
  if (process.env.CREATOR_RUNTIME_DIR) return path.resolve(process.env.CREATOR_RUNTIME_DIR);
  try { return path.dirname(require.resolve(runtimePackage+'/package.json')); }
  catch (error) {
    if (error.code !== 'MODULE_NOT_FOUND' && error.code !== 'ERR_PACKAGE_PATH_NOT_EXPORTED') throw error;
    return undefined;
  }
}
export function setupRuntime() {
  const root = runtimeLocation();
  if (!root) return {platform,package:runtimePackage,bundled:false,supported:supported.includes(platform),
    sourceCheckout};
  const manifest = JSON.parse(fs.readFileSync(path.join(root,'runtime.json'),'utf8'));
  if (!manifest.files || typeof manifest.files!=='object' || !Object.keys(manifest.files).length) throw Error('运行环境清单缺少校验项');
  if (manifest.platform !== platform) throw Error('Creator 运行环境平台不匹配：'+manifest.platform+' / '+platform);
  const local = relative => {
    if (typeof relative!=='string') throw Error('运行环境清单缺少路径');
    const result=path.resolve(root,relative);
    if (!result.startsWith(root+path.sep) || !fs.existsSync(result)
        || !fs.realpathSync(result).startsWith(fs.realpathSync(root)+path.sep)) throw Error('运行环境文件缺失或越界：'+relative);
    return result;
  };
  const python=local(manifest.python), bin=local('bin'), browser=local('browsers');
  const suffix=process.platform==='win32'?'.exe':'';
  local('bin/ffmpeg'+suffix); local('bin/ffprobe'+suffix);
  // Apply only to this CLI and its children. No system PATH or Python environment changes.
  const pathKey=process.platform==='win32' ? Object.keys(process.env).find(k=>k.toLowerCase()==='path')??'PATH' : 'PATH';
  const paths=[path.dirname(process.execPath),bin,...(process.env[pathKey]??'').split(path.delimiter)].filter(Boolean);
  process.env[pathKey]=[...new Set(paths)].join(path.delimiter);
  process.env.PLAYWRIGHT_BROWSERS_PATH=browser;
  process.env.CREATOR_RUNTIME_PYTHON=python;
  process.env.CREATOR_RUNTIME_ROOT=root;
  process.env.PYTHONNOUSERSITE='1';
  process.env.PYTHONDONTWRITEBYTECODE='1';
  delete process.env.PYTHONHOME;
  delete process.env.PYTHONPATH;
  return {platform,package:runtimePackage,bundled:true,root,python,manifest};
}

export function pythonCommand() {
  const explicit=process.env.CREATOR_PYTHON;
  if (!explicit && !process.env.CREATOR_RUNTIME_PYTHON && !sourceCheckout) {
    throw Error('平台运行包 '+runtimePackage+' 未安装。请安装与当前系统匹配的 Creator CLI 完整包，再运行 creator runtime verify。');
  }
  const candidates = explicit ? [[explicit]] : process.env.CREATOR_RUNTIME_PYTHON
    ? [[process.env.CREATOR_RUNTIME_PYTHON]]
    : process.platform==='win32' ? [['py','-3'],['python']] : [['python3'],['python']];
  for (const command of candidates) {
    const result=spawnSync(command[0],[...command.slice(1),'-c',
      'import sys;sys.exit(sys.version_info < (3,10))'], {stdio:'ignore',windowsHide:true});
    if (result.status===0) return command;
  }
  if (sourceCheckout || explicit) throw Error('请安装 Python 3.10+，或用 CREATOR_PYTHON 指定可用的解释器路径。仅体验示例可运行 node bin/creator.mjs demo。');
  throw Error('Creator Python 运行环境不可用。请检查 '+runtimePackage+' 是否随 npm 安装。');
}
export async function verifyRuntime(info) {
  if (!info.bundled) return {ok:false,...info,error:'未安装平台运行包，源码开发可使用系统工具。'};
  const errors=[];
  const realRoot=fs.realpathSync.native(info.root)+path.sep;
  for (const [relative,hash] of Object.entries(info.manifest.files)) {
    const file=path.resolve(info.root,relative);
    if (!file.startsWith(info.root+path.sep)) {errors.push(relative);continue;}
    try {
      if (!fs.realpathSync.native(file).startsWith(realRoot)) throw Error('越界路径');
      const sum=createHash('sha256');
      for await(const chunk of createReadStream(file)) sum.update(chunk);
      if(sum.digest('hex')!==hash) errors.push(relative);
    } catch { errors.push(relative); }
  }
  return {ok:errors.length===0,platform:info.platform,root:info.root,missing:errors};
}

