#!/usr/bin/env node
import {spawn, spawnSync} from 'node:child_process';
import {fileURLToPath} from 'node:url';

function python() {
  const candidates = process.env.CREATOR_PYTHON
    ? [[process.env.CREATOR_PYTHON]]
    : process.platform === 'win32' ? [['py', '-3'], ['python']] : [['python3'], ['python']];
  for (const [exe, ...args] of candidates) {
    const probe = spawnSync(exe, [...args, '-c', 'import sys; sys.exit(sys.version_info < (3, 10))'], {stdio: 'ignore'});
    if (probe.status === 0) return [exe, ...args];
  }
  console.error('此命令需要 Python 3.10+。可用 CREATOR_PYTHON 指定解释器路径。');
  process.exit(2);
}

const [command, ...arguments_] = process.argv.slice(2);
const root = new URL('../', import.meta.url);
if (command === '--version' || command === '-v') {
  const {readFile} = await import('node:fs/promises');
  console.log(JSON.parse(await readFile(new URL('package.json', root), 'utf8')).version);
} else if (!command || ['help', '--help', '-h'].includes(command)) {
  console.log(`Creator Skill
  creator demo                         打开内置示例
  creator init <目录>                  创建课件工程
  creator preview [目录]               预览课件工程
  creator doctor [--group preview]     环境诊断（默认 core）
  creator check [目录]                 检查源码、元数据和本地引用，不启动浏览器
  creator pack <目录> [--checks basic] 处理媒体并打包 ZIP（可能改写源文件）
  以上三个命令需要 Python 3.10+，支持 --help
  demo / preview 支持 --port <端口>、--no-open
`);
} else {
  let runner = [process.execPath];
  let script;
  let args;
  const tool = new Map([
    ['doctor', 'environment.doctor'], ['check', 'course.inspect'], ['pack', 'course.pack'],
  ]).get(command);
  if (tool) {
    runner = python();
    script = new URL('scripts/tools.py', root);
    args = [tool, ...arguments_];
    if (command === 'check' && !arguments_.length) args.push('.');
  } else if (command === 'init') {
    script = new URL('scripts/new_project.mjs', root);
    args = arguments_;
  } else if (command === 'demo' || command === 'preview') {
    script = new URL('player-preview/scripts/start.mjs', root);
    const options = arguments_.filter(value => value !== '--no-open');
    if (command === 'demo') {
      args = ['--demo', ...options];
    } else {
      const project = options[0] && !options[0].startsWith('-') ? options.shift() : '.';
      args = ['--project', project, ...options];
    }
    process.env.CREATOR_SKILL_OPEN = arguments_.includes('--no-open') ? '0' : '1';
  } else {
    console.error('未知命令，请运行 creator --help。');
    process.exit(1);
  }
  const child = spawn(runner[0], [...runner.slice(1), fileURLToPath(script), ...args], {
    stdio: 'inherit', env: process.env,
  });
  child.on('error', error => { console.error(error.message); process.exitCode = 1; });
  child.on('exit', (code, signal) => { process.exitCode = code ?? (signal ? 1 : 0); });
}
