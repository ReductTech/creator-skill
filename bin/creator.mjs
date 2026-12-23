#!/usr/bin/env node
import {resolve} from 'node:path';
import {readFileSync} from 'node:fs';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';

import {cli} from './cli-name.mjs';
import {backgroundPreview,manage,resolveTarget} from './instances.mjs';
import {parseArgs} from 'node:util';
import {toolCommand} from './tools.mjs';
import {author, commands} from './author.mjs';

import {setupRuntime,pythonCommand,verifyRuntime} from './runtime.mjs';
const root = new URL('../',import.meta.url);
const {version}=JSON.parse(readFileSync(new URL('package.json',root),'utf8'));
let [command,...arguments_]=process.argv.slice(2);
if(['--version','-v','version'].includes(command)) {
  console.log(version);
  process.exit(0);
}
if (command==='help' && arguments_.length) {
  command='describe';
}
if (arguments_.includes('-h'))arguments_=arguments_.map(arg=>arg==='-h'?'--help':arg);
if (command==='page' && arguments_[0]==='edit' && !arguments_.includes('--help')) {
  command='edit';
  arguments_.shift();
}
const assetOps=['add','list','preview','replace','duplicate','unused','usage'];
const previewOps=['list','status','restart','stop','open'];
const subcommands={assets:assetOps,check:['freshness','accessibility','consistency'],preview:previewOps};
if (arguments_.length===2 && arguments_[1]==='--help' &&
    (['page','feedback','test'].includes(command)||subcommands[command]?.includes?.(arguments_[0]))) {
  arguments_=[command,arguments_[0]];
  command='describe';
}
let runtime;
try { runtime=setupRuntime(); }
catch (error) { console.error(JSON.stringify({ok:false,error:error.message})); process.exit(2); }
const python = pythonCommand;


if (command==='export' && !(arguments_[0]==='gradcam' && arguments_.length>1)) {
  if (arguments_.includes('--help')) {
    console.log(cli+' export [工程目录] [--module UUID] [--actions 文件.json] [--checks auto|basic|prepare]\n在副本中转换素材并导出源码 ZIP 和报告，保留原稿。');
    process.exit(0);
  }
  if (arguments_.some(a=>a.startsWith('--in-place'))) {
    console.error(JSON.stringify({ok:false,error:'export 只在副本中处理素材，不支持 --in-place'}));
    process.exit(2);
  }
  try {
    const {values,positionals}=parseArgs({args:arguments_,allowPositionals:true,options:{
      project:{type:'string'},module:{type:'string'},actions:{type:'string'},copy:{type:'boolean'},
      checks:{type:'string'}
    }});
    if (positionals.length>1 || (positionals.length && values.project!==undefined)) throw Error('请只指定一个工程目录');
    const project=values.project ?? positionals[0] ?? '.';
    if (!project.trim()) throw Error('工程目录不能为空');
    arguments_=['.','--project',project,'--copy'];
    if (values.actions!==undefined) {
      if (!values.actions.trim()) throw Error('动作文件不能为空');
      arguments_.push('--actions',resolve(values.actions));
    }
    for(const key of ['module','checks']) if(values[key]!==undefined) arguments_.push('--'+key,values[key]);
    command='pack';
  } catch(error) {
    console.error(JSON.stringify({ok:false,error:error.message}));
    process.exit(2);
  }
}
if (command === 'publish') {
  console.error('打开本地播放器，选择课程并点击「发布到术库」进入预审和上传确认。此命令不会自动上传。');
  command = 'preview';
}
if (command === 'open') {
  command = arguments_.includes('--demo') ? 'demo' : 'preview';
  arguments_ = arguments_.filter(a => a !== '--demo');
}
if (command==='runtime') {
  if (arguments_.includes('--help') || arguments_.some(a=>!['status','verify'].includes(a)) || arguments_.length>1) {
    console.log('creator runtime [status|verify]'); process.exit(arguments_.includes('--help')?0:2);
  }
  const result=arguments_[0]==='verify' ? await verifyRuntime(runtime) : runtime;
  const {manifest,...summary}=result;
  console.log(JSON.stringify(summary,null,2));
  process.exit(result.ok===false ? 1 : 0);
}
if(command==='check'&&['accessibility','consistency'].includes(arguments_[0])){
  command='screenshot';
  const audit=arguments_.shift();
  if(arguments_[0]&&!arguments_[0].startsWith('-'))arguments_.unshift('--project');
  arguments_.push('--all','--audit',audit);
}
if(command==='check'&&arguments_[0]==='freshness'){
  command='status';arguments_.splice(0,1,'--stale');
  if(arguments_[1]&&!arguments_[1].startsWith('-'))arguments_.splice(1,0,'--project');
}
if (['clone','import','migrate','diagnose','repair'].includes(command)||(command==='assets'&&assetOps.includes(arguments_[0]))) {
  run(python(),new URL('scripts/studio.py',root),[command,...arguments_]);
} else if (Object.hasOwn(commands, command)) {
  try {
    const result = await author(command, arguments_);
    if (result?.capture) run(python(), new URL('scripts/screenshot.py', root), result.capture);
  } catch (error) {
    console.error(JSON.stringify({ok:false,error:error.message}));
    process.exitCode = 1;
  }
} else if (!command || ['help', '--help', '-h'].includes(command)) {
  console.log(`Creator CLI  ${version}

  ${cli} init lesson                 创建两页示例，也可加 --outline plan.json
  ${cli} context [lesson]            查看任务、规范、待复查页和批注
  ${cli} page add "实验结果"          新增页面，修改已有页用 ${cli} page edit 2
  ${cli} preview lesson --background  打开或复用播放器，返回地址
  ${cli} verify lesson               编译、渲染并截图，可加 --page 2 或 --actions 文件.json
  ${cli} feedback list               查看批注，show <编号> 读取详情
  ${cli} export lesson               在副本中处理素材并导出源码 ZIP 和报告

在工程内可省略目录。page 和 feedback 在工程外加 --project 目录。
多门课用 --module UUID 选择。用 ${cli} help page 或 ${cli} capabilities 查看详细命令。
创作规范见 ${cli} guide，详细用法见 ${cli} guide cli。兼容 creator 和原有命令。CLI 不启动模型，内容与交互由当前助手创作。
`);
} else {
  let runner = [process.execPath];
  let script;
  let args;
  if (command === 'init') {
    process.env.CREATOR_CLI_NAME=cli;
    script = new URL('scripts/new_project.mjs', root);
    args = arguments_;
  } else if (command === 'demo' || command === 'preview') {
    script = new URL('player-preview/scripts/start.mjs', root);
    if(command==='preview' && previewOps.includes(arguments_[0])) {
      const action=arguments_.shift();
      if(action!=='open'){
        const {values,positionals}=parseArgs({args:arguments_,allowPositionals:true,options:{project:{type:'string'},port:{type:'string'},background:{type:'boolean'},'no-open':{type:'boolean'},page:{type:'string'},module:{type:'string'}}});
        if(positionals.length>1 || (values.project&&positionals.length))throw Error('请只指定一个工程');
        const {project,module}=resolveTarget(values.project??positionals[0]??'.');
        if(module && values.module && module!==values.module)throw Error('目录和 --module 不匹配');
        const state=await manage(action,project,values.port,values.module??module);
        if(action!=='restart'){ console.log(JSON.stringify(state,null,2));process.exit(0); }
        if(state.port&&!values.port)arguments_.push('--port',String(state.port));
      }
    }
    const options = arguments_.filter(value => value !== '--no-open' && value !== '--background');
    if (options.includes('--help') || options.includes('-h')) {
      console.log(cli+' '+command+' [list|status|open|restart|stop] [目录或 --project 目录] [--page 页码或UUID] [--module UUID] [--port 端口] [--no-open]'+(command==='preview'?' [--background]':''));
      process.exit(0);
    }
    if (command === 'demo') {
      args = ['--demo', ...options];
    } else {
      const explicit = options.some(a=>a==='--project' || a.startsWith('--project='));
      const project = options[0] && !options[0].startsWith('-') ? options.shift() : undefined;
      if (explicit && project) {
        console.error('请只指定一次工程目录');
        process.exit(2);
      }
      args = explicit ? options : ['--project', project ?? '.', ...options];
    }
    process.env.CREATOR_SKILL_OPEN = arguments_.includes('--no-open') ? '0' : '1';
  } else {
    try {
      args = toolCommand(command, arguments_);
      if (args) {
        runner = python();
        script = new URL('scripts/tools.py', root);
      }
    } catch (error) {
      console.error(JSON.stringify({ok:false,error:error.message}));
      process.exitCode = 2;
    }
  }
  if (command==='preview' && arguments_.includes('--background')) {
    try { console.log(await backgroundPreview(args,process.env.CREATOR_SKILL_OPEN==='1')); }
    catch(error){console.error(error.message);process.exitCode=1;}
  } else if (script) run(runner, script, args);
}

function run(runner, script, args) {
  const child = spawn(runner[0], [...runner.slice(1), fileURLToPath(script), ...args], {
    stdio: 'inherit', env: {...process.env, PYTHONIOENCODING:'utf-8'},
  });
  child.on('error', error => { console.error(error.message); process.exitCode = 1; });
  child.on('exit', (code, signal) => { process.exitCode = code ?? (signal ? 1 : 0); });
}
