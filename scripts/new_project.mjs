import {randomUUID} from 'node:crypto';
import {cp, mkdir, readFile, readdir, rm, writeFile} from 'node:fs/promises';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {parseArgs} from 'node:util';
import {applyOutline} from '../bin/outline.mjs';
import {policyFor} from '../bin/modes.mjs';

const cli=process.env.CREATOR_CLI_NAME==='cs'?'cs':'creator';
const start=cli==='cs'?'cs context':'creator agent';
const usage = cli+' init <新目录> [--live] [--blank | --outline 文件或-] [--mode draft|standard|advanced]';
let requested, blank, mode, input, live;
try {
  const {values, positionals} = parseArgs({
    allowPositionals: true,
    options: {outline:{type:'string'},mode: {type:'string'}, live:{type:'boolean'}, blank: {type: 'boolean'}, help: {type: 'boolean', short: 'h'}},
  });
  if (values.help) {
    console.log(usage + '\n默认创建两页交互示例，--blank 创建空白工程。默认 standard，运行 '+cli+' mode list 查看区别。');
    process.exit(0);
  }
  if (positionals.length !== 1 || !positionals[0].trim()) throw Error('请指定一个新目录');
  [requested] = positionals;
  input=values.outline;
  live=Boolean(values.live);
  if(input==='' || (values.blank && input!==undefined))throw Error('请选择 --blank 或 --outline 文件。');
  blank = values.blank || input!==undefined;
  mode = policyFor(values.mode).mode;
} catch (error) {
  console.error(JSON.stringify({ok:false, error:error.message, usage}));
  process.exit(2);
}
const project = path.resolve(requested);
const starter = fileURLToPath(new URL('../starter/', import.meta.url));
const starters = await readdir(path.join(starter, 'modules'), {withFileTypes: true});
const [starterId] = starters.filter(item => item.isDirectory()).map(item => item.name);
const source = path.join(starter, 'modules', starterId);
const outline = JSON.parse(await readFile(path.join(source, 'outlines.json'), 'utf8'));
const id = randomUUID();
outline.id = id;
outline.moduleIdentity.id = id;
outline.path = '/modules/' + id;
for (const page of outline.pages) page.id = randomUUID();

if (blank) {
  outline.title = '未命名演示';
  outline.description = '';
  outline.pages = [];
  outline.ppt.entry = 'Presentation.tsx';
}
try {
  if(input)applyOutline(outline,input);
  await mkdir(path.dirname(project), {recursive: true});
  await mkdir(project);
} catch (error) {
  const message=error.code==='EEXIST'?'目录已存在，接续请运行 '+start+' --project '+JSON.stringify(requested):error.message;
  console.error(JSON.stringify({ok:false,error:message,usage}));
  process.exit(2);
}
const modulePath = path.join(project, 'modules', id);
if (blank) {
  await mkdir(path.join(modulePath, live ? 'scenes' : 'pages'), {recursive: true});
  if (live) {
    await writeFile(path.join(modulePath, 'Presentation.tsx'), `export const deck={id:${JSON.stringify(id)},title:'未命名演播',scenes:[]};\n`);
  }
} else {
  await cp(source, modulePath, {recursive: true});
  if (live) {
    const liveEntry = path.join(modulePath, outline.ppt?.entry || 'StarterPpt.tsx');
    if (liveEntry.endsWith('.tsx') && (await readFile(liveEntry, 'utf8').catch(() => '')).includes('./outlines.json')) {
      const sourceText = await readFile(liveEntry, 'utf8');
      await writeFile(liveEntry, sourceText.replace("from './outlines.json'", "from './live.json'").replaceAll('outline.pages', 'outline.scenes'));
    }
  }
}
await cp(new URL('../shared/', import.meta.url), path.join(project, 'modules', 'shared'), {recursive: true});
if (live) {
  const entry = outline.ppt?.entry || outline.entry || 'StarterPpt.tsx';
  const liveManifest = {
    id,
    title: blank ? '未命名演播' : outline.title,
    description: blank ? '' : outline.description,
    path: '/modules/' + id,
    ppt: {entry},
    scenes: blank ? [] : outline.pages.map((page, index) => ({
      id: page.id,
      title: page.title || `场景 ${index + 1}`,
      snippet: page.snippet || '',
      entry,
      durationMs: 5000,
    })),
  };
  await writeFile(path.join(modulePath, 'live.json'), JSON.stringify(liveManifest, null, 2) + '\n');
  await rm(path.join(modulePath, 'outlines.json'), {force:true});
} else {
  await writeFile(path.join(modulePath, 'outlines.json'), JSON.stringify(outline, null, 2) + '\n');
}
await mkdir(path.join(project,'.creator'));
await writeFile(path.join(project,'.creator',id+'.json'), JSON.stringify({mode,[live?'scenes':'pages']:{}}, null, 2) + '\n');
const target=JSON.stringify(requested.replaceAll('\\','/'));
console.log(JSON.stringify({project,modulePath,module:id,mode,kind:live?'live':'presentation',manifest:live?'live.json':'outlines.json',units:live?0:outline.pages.length,
  nextCommand:start+' --project '+target,...(!blank&&!live?{preview:cli+' preview '+target+' --page 2'}:{})}));
