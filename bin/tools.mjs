import {cli} from './cli-name.mjs';
import {readFileSync, existsSync, statSync} from 'node:fs';
import path from 'node:path';

const catalog = JSON.parse(readFileSync(new URL('../scripts/catalog.json', import.meta.url), 'utf8')).tools;
const byId = new Map(catalog.map(t => [t.id, t]));
const aliases = {
  'check docs':'check.skill', doctor:'environment.doctor', pack:'course.pack', prepare:'course.pack', clean:'scratchpad.clean',
  'check pages':'check.outlines', 'check assets':'check.asset-imports', 'check editing':'check.source-editing',
  'check identity':'module.identity', 'check images':'course.images', 'check source':'course.inspect',
  'compress images':'assets.compress', 'compress videos':'course.videos', 'compress audio':'course.audio',
  'compress all':'course.compress', thumbnails:'capture.thumbnails', stats:'analyze.pages',
  discover:'course.discover', 'dependencies status':'dependencies.policy',
};
const routes = new Map(catalog.map(t => [t.id.replaceAll('.', ' '), t.id]));
for (const [name,id] of Object.entries(aliases)) {
  if (!byId.has(id)) throw Error('工具未注册：'+id);
  routes.set(name,id);
}
const print = x => console.log(JSON.stringify(x,null,2));
const descriptions = {
  prepare:'默认在副本中转换图片、迁移引用、检查官网编译与真实渲染、生成并核验提交 ZIP。不会上传。',
  'check identity':'只读检查课程身份。修复使用 creator module identity。',
  'compress images':'默认预览，--apply 原地转 WebP、改引用并删除旧图。',
  'assets compress':'默认预览，--apply 原地转 WebP、改引用并删除旧图。',
};
export const toolUsage = {
  runtime:'runtime [status|verify]', tools:'tools list [--category 分类] | describe <ID> | run <ID> [参数]',
  prepare:'prepare [目录] [--copy | --in-place] [--project 目录] [--module UUID] [--actions 文件.json]',
  publish:'publish [目录]  打开播放器，点击「发布到术库」确认提交',
  compress:'compress images|videos|audio|all <目录> [--apply]',
  assets:'assets inspect|compress|rewrite|upload',
  clean:'clean <目录> [--apply]',
  thumbnails:'thumbnails --module UUID [--slide 页面UUID]',
  stats:'stats --module UUID', extract:'extract pptx', dependencies:'dependencies policy|install',
  module:'module init|identity|edit-ids', capture:'capture slides|inspect|thumbnails',
  discover:'discover <目录>',
};
export const toolRoutes = Object.fromEntries(routes);
function info(id, name) {
  const t = byId.get(id);
  if (!t) throw Error('未知工具 '+id+'，请运行 creator tools list');
  const command = name ? cli+' '+name : cli+' tools run '+id;
  return {...t, command, description:descriptions[name] ?? (id==='assets.compress' ? descriptions['compress images'] : t.description),
    routes:[...routes].filter(([,key])=>key===id).map(([k])=>cli+' '+k), help:command+' --help'};
}
export function describeRoute(name) {
  if (routes.has(name)) return info(routes.get(name),name);
  if (byId.has(name)) return info(name);
  const commands = [...routes.keys()].filter(k=>k.startsWith(name+' '));
  if (commands.length) return {commands};
}

const independent = new Set(['environment.doctor','check.skill','dependencies.policy','dependencies.install',
  'course.pack','course.discover','course.inspect','course.images','course.videos','course.audio','course.compress','scratchpad.clean']);
function takeOption(args, option) {
  const i = args.findIndex(v=>v===option || v.startsWith(option+'='));
  if (i<0) return;
  const value = args[i]===option ? args.splice(i,2)[1] : args.splice(i,1)[0].slice(option.length+1);
  if (!value || value.startsWith('-') || args.some(v=>v===option || v.startsWith(option+'='))) {
    throw Error('请指定唯一的 '+option+' 参数');
  }
  return value;
}

// Keep the catalog as the single source for script paths, runtimes and default arguments.
export function toolCommand(command, input) {
  const args = [...input];
  let name, id;
  if (command==='tools') {
    const op = args.shift() ?? 'list';
    if (op==='list' || op==='--help' || op==='-h') {
      const category = takeOption(args,'--category');
      if (args.some(a=>a!=='--json')) throw Error(toolUsage.tools);
      const list = catalog.filter(t=>!category || t.category===category);
      if (!list.length) throw Error('未知分类 '+category);
      return print(list.map(({id,category,description})=>({id,category,description,command:cli+' tools run '+id})));
    }
    if (op==='describe' && args.length===1) return print(info(args[0]));
    if (op!=='run' || !args.length) throw Error(toolUsage.tools);
    id = args.shift();
    if (!byId.has(id)) throw Error('未知工具 '+id+'，请运行 creator tools list');
  } else {
    const words = [command,...args];
    name = [3,2,1].filter(n=>words.length>=n).map(n=>words.slice(0,n).join(' ')).find(k=>routes.has(k));
    if (command==='check' && !name) name='check source';
    else if (name) args.splice(0,name.split(' ').length-1);
    else {
      const group = describeRoute(command);
      if (group && (!args.length || args[0]==='--help')) return print(group);
      throw Error('未知命令，请运行 creator capabilities');
    }
    id=routes.get(name);
  }
  if (name==='doctor' && !args.length) args.push('--group','all');
  const help = args.includes('--help') || args.includes('-h');
  const project = takeOption(args,'--project');
  const scope = takeOption(args,'--scope-module');
  const selected = ['prepare','pack'].includes(name) ? takeOption(args,'--module') : undefined;
  if (selected && scope) throw Error('请只指定一次课程');
  const bound = selected ?? scope;
  if (bound && !['course.pack','assets.compress','module.edit-ids','scratchpad.clean','course.audio','course.videos',
    'check.module','check.outlines','check.course','check.styles','check.asset-imports','check.source-editing',
    'capture.slides','capture.thumbnails','capture.inspect','assets.rewrite','analyze.pages','assets.upload'].includes(id)) {
    throw Error('该工具不支持 --scope-module，请指定实际目标目录或使用工具自身参数');
  }
  if (name==='check identity') args.push('--check');
  if (id==='course.pack' && args.includes('--copy') && args.includes('--in-place')) throw Error('--copy 与 --in-place 不能同时使用');
  if (name==='prepare') {
    if (help) return print({...info(id,name), usage:toolUsage.prepare, options:['--copy','--in-place','--actions','--shuku-root','--ffmpeg','--ffprobe']});
    if (args.some(a=>a.startsWith('--checks'))) throw Error('prepare 必须执行完整检查。需要基础打包时用 creator pack <目录> --checks basic');
    if (!args.length || args[0].startsWith('-')) args.unshift('.');
    args.push('--checks','prepare');
  }
  if ((name==='check source' || (name==='pack' && (bound || project))) && (!args.length || (name==='pack' && args[0].startsWith('--')&&!help))) args.push('.');
  if (id==='assets.compress') {
    const label = name ?? 'tools run assets.compress';
    if (help) return print({...info(id,name),description:descriptions['compress images'],usage:label+' <课程目录> [--dry-run | --apply] [--report 文件]'});
    if (args.includes('--apply')) {
      if (args.includes('--dry-run')) throw Error('不能同时使用 --apply 和 --dry-run');
      args.splice(args.indexOf('--apply'),1);
    } else if (!args.includes('--dry-run')) args.push('--dry-run');
  }
  let root = project;
  if (id==='scratchpad.clean' && !root && args[0] && !args[0].startsWith('-')) {
    args[0] = path.resolve(args[0]);
  }
  if (!root && !help && !independent.has(id)) {
    root = process.cwd();
    if (['assets.compress','module.edit-ids'].includes(id) && args[0] && !args[0].startsWith('-')) {
      const dir = path.resolve(args[0]);
      if (existsSync(dir) && statSync(dir).isDirectory() && !dir.startsWith(root+path.sep) && dir!==root) {
        root=dir;
        args[0]='.';
      }
    }
  }
  if (bound && !root) root=process.cwd();
  return [...(root ? ['--project',path.resolve(root)] : []), ...(bound ? ['--module',bound] : []), id,...args];
}
