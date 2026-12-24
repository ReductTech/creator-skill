import {cli,entry as startCommand,commandName} from './cli-name.mjs';
import {combine,transfer,pageSources} from './page-transfer.mjs';
import {lock,timing,wiki} from './workspace.mjs';
import {agentTask,designBrief,locateProject,player,startAgent} from './agent.mjs';
import {applyOutline,uuid,validate} from './outline.mjs';
import {toolUsage,toolRoutes,describeRoute} from './tools.mjs';
import {defaultMode,modeGuidance,policies,policyFor,plan,transition} from './modes.mjs';
import {operate,registeredFolder,canScaffold,registry} from './pages.mjs';
import {history,inside,text} from './page-history.mjs';
import {feedbackStore} from './feedback.mjs';
import {snapshot} from './snapshot.mjs';
import {spawnSync} from 'node:child_process';
import {pythonCommand} from './runtime.mjs';
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {parseArgs} from 'node:util';
import {randomUUID, createHash} from 'node:crypto';
import {readCourses} from '../player-preview/scripts/courses.mjs';

const root = fileURLToPath(new URL('../', import.meta.url));
const guideDir = path.join(root,'modules','444f8951-dd2e-42dc-94e5-c5a878618631');
const examples = path.join(root,'assets/visual_samples');
const playerFiles = ['PptPlayer.tsx','PlayerPages.tsx','PlayerHeader.tsx','FullscreenControls.tsx'];
export const guides = {
  player:'references/engineering/player.md',
  workspace:'references/engineering/workspace.md',
  ...Object.fromEntries(Object.keys(policies).map(k=>[k,'formats/presentation/modes/'+k+'.md'])),
  scratch:'references/workflow/from-scratch.md', common:'references/workflow/common.md',
  quiz:'references/design/quiz.md', surveys:'references/design/surveys.md', tracking:'references/design/surveys.md',
  legacySurveys:'references/design/legacy-surveys.md', llm:'references/computing/llm.md', gpu:'references/computing/gpu.md',
  rubric:'references/eval/rubric-evaluation.md', preferences:'references/preferences.md',
  scripts:'references/engineering/scripts.md', preview:'player-preview/README.md',
  runtime:'scripts/release/README.md', delivery:'references/engineering/delivery.md', capture:'references/tool-capture.md',
  environment:'references/engineering/local-environment.md', video:'references/engineering/video-assets.md',
  audio:'references/engineering/audio-assets.md', migration:'references/engineering/asset-paths.md',
  author: 'references/authoring.md', cli: 'references/creator-cli.md', workflow: 'formats/presentation/workflow.md',
  outline: 'references/design/course-outline.md', design: 'references/design/design.md',
  implementation: 'references/engineering/implementation.md', evaluation: 'references/eval/checks.md',
  assets: 'references/engineering/module-assets.md', narration: 'references/design/spoken-narration.md',
  adaptation: 'references/workflow/reference-adaptation.md', tools: 'references/tools.md',
  ...Object.fromEntries(['teaching','research','defense','pitch'].map(k => [k, 'scenarios/' + k + '.md'])),
};
export const commands = {
  wiki:'wiki list | search 关键词 | show 词条 | source 词条 | add 名称 --from 文件.md --dir 本地目录',
  timing:'timing [--target 5m] [--rate 240] [--pause 秒]',
  lock:'lock list | acquire <页面UUID> --owner 名称 | release <页面UUID> --owner 名称',
  context:'context [工程目录] [--scaffold]',
  verify:'verify [工程目录] [--page 页码或UUID] [--at 时间] [--scene 场景ID] [--from 时间 --to 时间 --interval 时间] [--actions 文件.json] [--contact-sheet] [--output-dir 目录]',
  agent: 'agent [--scaffold]',
  guide: 'guide [名称] [--list | --search 关键词 | --section 标题]',
  skill: 'skill [--list | --search 关键词 | --reference 名称 [--section 标题]]',
  capabilities: 'capabilities',
  describe: 'describe <命令>',
  mode: 'mode [list | set draft|standard|advanced]',
  samples: 'samples [set 页码或页面UUID列表 | approve | accept]',
  outline: 'outline [show | save <JSON文件> | approve]',
  storyboard: 'storyboard [show | check]',
  scene: 'scene add "标题" [--duration 5s] [--name ID] | inspect <场景ID>',
  create: 'create <页码或页面UUID> [--record designed|approved|checked|accepted | --batch-to 结束页码或页面UUID]',
  edit: 'edit <页码或页面UUID> [--redesign]',
  review: 'review <页码或页面UUID>',
  status: 'status [--stale]',
  inspect: 'inspect [页码]',
  feedback:'feedback list | show <编号> | export <新目录> (Live) | resolve <编号> [--actions 文件.json] | reopen <编号> (Presentation)',
  test:'test interaction --actions 文件.json',
  diff:'diff <页码或页面UUID> [--actions 文件.json]',
  undo:'undo',
  page:'page edit <页> [--redesign] | import --from 本地路径 --page UUID | export UUID --to 新目录 | copy UUID --to 工程 | rename UUID 标题 | split UUID --at 字符位置 | merge UUID UUID | add [标题] | scaffold <页> | remove <页> | move <页> <目标页> | duplicate <页> [--title 标题] [--name 组件名] [--snippet 讲稿]',
  screenshot: 'screenshot <页码或逗号列表> | --all [--contact-sheet] [--output-dir 目录]',
};
const existing = {
  export:'export [工程目录] [--module UUID] [--actions 文件.json] [--checks auto|basic|prepare]',
  version:'--version', help:'help [命令]',
  init:'init <新目录> [--live] [--blank | --outline 文件或-] [--mode draft|standard|advanced]', demo:'demo [--page 页码或UUID] [--no-open]', preview:'preview [list|status|open|restart|stop] [目录] [--page 页码或UUID] [--module UUID或别名] [--background]', open:'open [目录] [--demo]',
  doctor:'doctor [--group preview]', check:'check [目录] | check freshness | consistency | accessibility', pack:'pack <目录> [--copy | --in-place]',
  clone:'clone <源目录> --to 新目录',import:'import <源码.zip> --to 新目录',migrate:'migrate <旧目录> --to 新目录',
  diagnose:'diagnose [目录]',repair:'repair [目录] [--dry-run | --apply]',
};
const usage = {...commands, ...existing, ...toolUsage,assets:toolUsage.assets+' | add | replace | list | usage | preview | unused | duplicate'};
const print = value => console.log(JSON.stringify(value, null, 2));
const read = file => fs.readFileSync(file, 'utf8').replace(/^\uFEFF/, '');
const digest = value => createHash('sha256').update(JSON.stringify(value)).digest('hex');
function requireThat(ok, message) { if (!ok) throw Error(message); }

function save(file, data) {
  fs.mkdirSync(path.dirname(file), {recursive:true});
  const temp = file + '.' + randomUUID() + '.tmp';
  fs.writeFileSync(temp, JSON.stringify(data, null, 2) + '\n', {flag:'wx'});
  try { fs.renameSync(temp, file); } finally { fs.rmSync(temp, {force:true}); }
}

function skill({list, reference, section, search}) {
  requireThat([list,reference,search].filter(x=>x!==undefined).length<=1 &&
    (section===undefined || (reference && section.trim())), commands.skill);
  if (list) return print({guides, root, examples, guideDir, trackingExample:path.join(root,'assets/examples/tracking/TrackingExample.tsx')});
  if (search!==undefined) {
    const query=search.trim().toLowerCase();
    requireThat(query,'请输入搜索关键词');
    const matches=[];
    for (const [name,file] of Object.entries(guides)) {
      if (name==='surveys' && query!=='surveys') continue;
      let heading='', found=false;
      for (const line of read(path.join(root,file)).split(/\r?\n/)) {
        const title=/^#+\s+(.+)$/.exec(line);
        if (title) { heading=title[1]; found=false; }
        if (found || !(line.toLowerCase().includes(query) || (title && name.toLowerCase()===query && line.startsWith('# ')))) continue;
        found=true;
        matches.push({reference:name,section:heading,excerpt:line.slice(0,180)});
      }
    }
    return print({query,matches});
  }
  reference ??= 'author';
  requireThat(Object.hasOwn(guides, reference), `未知指南，请运行 ${cli} guide --list`);
  const file = path.join(root, guides[reference]);
  let lines = read(file).split(/\r?\n/);
  // Read the installed implementation, so the guide follows the actual player version.
  if (reference==='player') for (const name of playerFiles) {
    const source=path.join(root,'player-preview','src',name);
    lines.push('', '## '+name, '来源 '+source, '```tsx', read(source), '```');
  }
  if (section) {
    const headings = lines.map(line => /^(#+)\s+(.+)$/.exec(line));
    const start = headings.findIndex(h => h && h[2] === section);
    requireThat(start >= 0, '可选章节：' + headings.filter(Boolean).map(h => h[2]).join('、'));
    const end = headings.findIndex((h,i) => i > start && h && h[1].length <= headings[start][1].length);
    lines = lines.slice(start, end < 0 ? undefined : end);
  }
  console.log('来源 ' + file + '\n' + lines.join('\n'));
}

const stages = {
  design: ['design','先按标题构思主图，再用讲稿核对。生成、打开并自检本页整页设计图，完成后记录 designed。仅环境没有生图工具时改用文字方案。'],
  designApproval: ['workflow','等待用户明确确认设计，确认后记录 approved。'],
  implement: ['implementation','按当前设计用 React 复刻，维护独立页目录和 deck 注册。截图后打开图片、对照设计并实测交互，修复复查后记录 checked。'],
  acceptance: ['evaluation','用 preview 打开真实页面，分享实际地址并等待用户验收，通过后记录 accepted。'],
  accepted: ['evaluation','已验收。修改时使用 edit。'],
  checked: ['evaluation','本页已自检，未声明用户验收。'],
};

export async function author(command, args) {
  const flags = {context:['scaffold'],verify:['page','scene','at','from','to','interval','actions','all','contact-sheet','output-dir'],wiki:['dir','from'],timing:['rate','target','pause'],lock:['owner'],status:['stale'],agent:['scaffold'],guide:['list','reference','section','search'],feedback:['actions'],diff:['actions'],page:['name','title','snippet','at','from','to','from-module','to-module','page'],scene:['duration','name','title'],test:['actions'],skill:['list','reference','section','search'], create:['record','batch-to'], edit:['redesign'],
    screenshot:['all','contact-sheet','output-dir','audit']};
  const common = ['guide','skill','describe','capabilities'].includes(command) ? [] : ['project','module'];
  const options = Object.fromEntries([...common,...(flags[command] ?? []), 'help'].map(k =>
    [k,{type:['stale','list','redesign','all','contact-sheet','help','scaffold'].includes(k) ? 'boolean' : 'string'}]));
  const {values:v, positionals:a} = parseArgs({args, options, allowPositionals:true});
  const syntax = cli+' '+commands[command];
  if (v.help) return console.log(syntax + (common.length ? ' [--project 目录] [--module UUID或别名]' : ''));
  const verify=command==='verify';
  const verifyRequest=verify;
  if (command==='context' || verify) {
    requireThat(a.length<=1 && !(a.length && v.project!==undefined),syntax);
    if (a.length) v.project=a.shift();
    if (verify) {
      requireThat(!(v.page!==undefined && v.all) && v.actions!=='' && v.page!=='',syntax);
      if (v.page) a.push(v.page);
      else v.all=true;
      command='screenshot';
    } else command='agent';
  }
  if(command==='wiki')return print(wiki(root,guides,a,{...v,dir:v.dir||path.join(v.project??'.','wiki')}));
  if(command==='guide'){
    requireThat(!a.length || (a.length===1 && !v.reference),syntax);
    return skill({...v,reference:a[0]??v.reference});
  }
  if(command==='agent')requireThat(a.length===0,syntax);
  if (command === 'skill') { requireThat(!a.length,syntax); return skill(v); }
  if (command === 'capabilities') return print({entry:cli+' '+startCommand,version:JSON.parse(read(path.join(root,'package.json'))).version,commands:usage, tools:toolRoutes, guides:Object.keys(guides), projectOptions: ['--project','--module']});
  if (command === 'describe') {
    if (a.length===2 && ['page','feedback','test'].includes(a[0])) {
      const variants={
        page:{edit:'<页> [--redesign]',import:'--from 本地工程 --page UUID或页码 [--from-module UUID]',export:'UUID或页码 --to 新目录',copy:'UUID或页码 --to 目标工程 [--to-module UUID]',rename:'UUID或页码 [标题] [--snippet 讲稿]',split:'UUID或页码 --at 字符位置 [--title 标题]',merge:'第一页UUID 第二页UUID [--title 标题]',add:'[标题] [--title 标题] [--name 组件名] [--snippet 讲稿]',scaffold:'<页> [--name 组件名]',
          move:'<页> <目标页>',remove:'<页>',duplicate:'<页> [--title 标题] [--name 组件名] [--snippet 讲稿]'},
        feedback:{reopen:'<编号>',export:'<新目录>',list:'',show:'<编号>',resolve:'<编号> [--actions 文件.json]'},
        test:{interaction:'--actions 文件.json'},
      };
      const [name,sub]=a;
      requireThat(Object.hasOwn(variants[name],sub),commands[name]);
      return print({command:a.join(' '),usage:[cli,name,sub,variants[name][sub]].join(' ').trim(),guide:guides.cli});
    }
    const local={
      'assets add':'<文件>', 'assets replace':'<已有相对路径> <新文件>', 'assets list':'','assets preview':'<素材>', 'assets usage':'<素材>', 'assets unused':'', 'assets duplicate':'',
      'check freshness':'[目录]', 'check accessibility':'[目录]', 'check consistency':'[目录]',
      'preview list':'','preview status':'[目录]','preview restart':'[目录]','preview stop':'[目录]','preview open':'[目录] [--page UUID]',
    };
    if(Object.hasOwn(local,a.join(' ')))return print({command:a.join(' '),usage:cli+' '+a.join(' ')+' '+local[a.join(' ')],read:`${cli} guide workspace`});
    const route = a.length===1 && a[0]==='export' ? null : describeRoute(a.join(' '));
    if (route && (!Object.hasOwn(commands,a[0]) || a.length > 1)) return print(route);
    requireThat(a.length === 1 && Object.hasOwn(usage,a[0]), `请用 ${cli} capabilities 查询命令`);
    const details = {
      context:'查看下一步、相关指南、待复查页面和批注。仅 --scaffold 写入缺失的页面骨架。',
      verify:'使用真实播放器编译、渲染和截图。提供 --actions 时额外执行动作和断言，不打包。',
      export:'在临时副本中转换素材和引用，导出源码 ZIP 和报告，保留原稿。',
      agent:'获取当前工程下一步、用户确认条件、待处理批注及可调用命令。--scaffold 仅在实现阶段为缺失的当前页生成骨架。',
      guide:`按名称读取随 CLI 安装的指南。用 ${cli} guide --list 查询。`,
      init:modeGuidance+'默认创建两页可运行的交互示例。--blank 创建空工程，--outline 导入大纲。',
      preview:'用 --background 启动或复用播放器并返回地址，支持 --no-open 和 --port。',
      outline:'读取大纲任务，save 接收 {title, pages:[{id?,title,snippet}]}，approve 仅在用户确认后使用。',
      mode:modeGuidance+'保留已有进度，切换时结束批量授权。',
      samples:'Standard 模式下选择 1–3 张样板页，如 samples set 1,4,7。用户明确同意后才集中记录设计确认或实页验收。',
      create:'按页码或页面 UUID 和当前模式返回任务。--record 只记录已发生的动作。不会启动其他模型。',
      screenshot:'后台编译并捕获真实页面，返回 PNG 路径、工具链和错误。需要 Python、Playwright、Chromium 和 Pillow。',
      review:'读取验收指南和截图命令，由 Agent 检查实际效果。',
      edit:'退回实现阶段，--redesign 退回设计阶段。',
      status:'查看大纲确认、各页记录和下一步。',
      feedback:'Live 支持 list、show、export，包含时间范围和场景。Presentation 的 resolve 重新渲染目标页，成功后保存对照图并标记已处理。',
      test:'用真实播放器执行指定页面的交互动作和断言，不打包或转换素材。',
      page:'新增、生成页面骨架、删除、移动或复制页面，更新大纲和静态 deck 注册。',
      diff:'查看页面改动和最近批注的前后图。',
      undo:'撤回最近一次可恢复的页面操作。检测到后续文件冲突时停止。',
      inspect:'查看工程或指定页面的原始大纲数据。',
    };
    return print({command:a[0], usage:cli+' '+usage[a[0]], description:details[a[0]],
      guide:guides[a[0]] ?? 'references/creator-cli.md',read:`${cli} guide `+(Object.hasOwn(guides,a[0])?a[0]:'cli')});
  }
  if (command==='mode' && a[0]==='list') {
    requireThat(a.length===1,syntax);
    return print({defaultMode,modeGuidance,modes:Object.keys(policies).map(policyFor)});
  }
  const agent=command==='agent';
  const project=(agent || verify) && !v.project?locateProject(process.cwd()):path.resolve(v.project??'.');
  requireThat(fs.statSync(project,{throwIfNoEntry:false})?.isDirectory(),'找不到工程目录：'+project+`。新建请用 ${cli} init <目录>。`);
  const projectArg=(v.project || project!==process.cwd())?['--project',JSON.stringify((v.project||project).replaceAll('\\','/'))]:[];

  const nested = path.join(project,'modules');
  const courses = readCourses(fs.existsSync(nested) ? nested : project);
  if (command === 'outline' && !a.length && courses.length !== 1 && !v.project && !v.module) {
    return print({...designBrief,defaultMode,modeGuidance,guide:`${cli} guide outline`, instructions:`先讨论受众、材料、时长和主线。仅讨论时无需建工程。获准落盘后使用 ${cli} init <目录> --outline <JSON文件>。`});
  }
  if(agent && !v.module && courses.length!==1) {
    requireThat(!v.scaffold,'请先选定一个工程和模块，再使用 --scaffold');
    return print(startAgent(courses,project,name=>[cli,commandName(name),...projectArg].join(' ')));
  }
  const matches = courses.filter(c => !v.module || [c.id,c.alias,c.moduleIdentity?.alias].includes(v.module));
  requireThat(matches.length === 1, '请指定工程和唯一模块 --project 目录 --module UUID。可用模块：' + courses.map(c=>c.id).join(', '));
  const course = matches[0];
  const file = path.join(course.directory, course.manifest || 'outlines.json');
  const outline = JSON.parse(read(file));
  if (course.kind === 'live') {
    if(command==='feedback'){
      const store=feedbackStore(project,course.id);
      if(a[0]==='list'&&a.length===1)return print({projectId:course.id,feedback:store.list()});
      if(a[0]==='show'&&a.length===2){
        const note=store.show(a[1]);
        return print({...note,sourceChanged:(await snapshot(course,false,true)).sourceHash!==note.revision});
      }
      if(a[0]==='export'&&a.length===2)return print(store.exportNotes(path.resolve(a[1])));
      throw Error('Live 支持 feedback list、show 和 export');
    }
    const scenes = Array.isArray(outline.scenes) ? outline.scenes : [];
    const stateFile = path.join(project,'.creator',course.id+'.json');
    const state = fs.existsSync(stateFile) ? JSON.parse(read(stateFile)) : {mode:defaultMode,scenes:{}};
    state.mode = policyFor(state.mode).mode;
    save(stateFile,state);
    if (command === 'screenshot' && verifyRequest) {
      const errors = [];
      const selected = v.scene ? scenes.find(scene => scene.id === v.scene || scene.title === v.scene) : undefined;
      if (v.scene && !selected) errors.push('找不到场景：' + v.scene);
      const durationMs = scenes.reduce((sum, scene) => sum + (Number(scene.durationMs) || 0), 0);
      return print({ok: errors.length === 0, kind:'live', manifest:file, sceneCount:scenes.length,
        durationMs, scene:selected?.id, at:v.at, from:v.from, to:v.to, interval:v.interval,
        checks:{manifest:true, durations:scenes.every(scene => Number.isFinite(scene.durationMs) && scene.durationMs > 0), entries:scenes.every(scene => typeof scene.entry === 'string' && scene.entry)}, errors,
        note:'Live 验证已检查清单、场景时长和入口。逐帧截图需要在播放器中选择场景后执行。'});
    }
    if (command === 'inspect') {
      requireThat(a.length <= 1, syntax);
      if (!a.length) return print(outline);
      const scene = scenes.find(item => item.id === a[0] || item.title === a[0]);
      requireThat(scene, '找不到场景：' + a[0]);
      return print(scene);
    }
    if (command === 'agent' || command === 'storyboard' || command === 'scene') {
      if (command === 'storyboard') {
        requireThat(!a.length || a.length === 1 && ['show','check'].includes(a[0]), syntax);
        if (a[0] === 'check') {
          const ids = new Set(), errors=[];
          let totalMs=0;
          for (const scene of scenes) {
            if (!scene.id || ids.has(scene.id)) errors.push('场景 ID 缺失或重复：' + (scene.id || '<empty>'));
            ids.add(scene.id);
            if (!(Number.isFinite(scene.durationMs) && scene.durationMs > 0)) errors.push('场景时长无效：' + (scene.id || '<empty>'));
            totalMs += Number(scene.durationMs) || 0;
            if (typeof scene.entry !== 'string' || !scene.entry) errors.push('场景入口缺失：' + (scene.id || '<empty>'));
          }
          return print({ok:errors.length===0,manifest:file,sceneCount:scenes.length,durationMs:totalMs,errors});
        }
      }
      if (command === 'scene' && a[0] === 'inspect') {
        requireThat(a.length === 2, syntax);
        const scene = scenes.find(item => item.id === a[1] || item.title === a[1]);
        requireThat(scene, '找不到场景：' + a[1]);
        return print(scene);
      }
      if (command === 'scene' && a[0] === 'add') {
        const title = (v.title ?? a[1] ?? '').trim();
        requireThat(title, 'scene add 需要场景标题');
        const durationText = String(v.duration ?? '5s').trim();
        const match = /^(\d+(?:\.\d+)?)(ms|s|m)$/.exec(durationText);
        requireThat(match, '场景时长应写成 5s、5000ms 或 1m');
        const multiplier = match[2] === 'ms' ? 1 : match[2] === 'm' ? 60000 : 1000;
        const id = (v.name ?? title).trim().replace(/[^A-Za-z0-9_-]+/g,'-').replace(/^-+|-+$/g,'') || randomUUID();
        requireThat(!scenes.some(scene=>scene.id===id), '场景 ID 已存在：' + id);
        const scene = {id,title,entry:`scenes/${id}.tsx`,durationMs:Number(match[1])*multiplier};
        outline.scenes = [...scenes,scene]; save(file,outline);
        const sceneFile = path.join(course.directory, scene.entry);
        if (!fs.existsSync(sceneFile)) fs.writeFileSync(sceneFile,
          `import type {CSSProperties} from 'react';\n\nexport function Scene(){\n  const style: CSSProperties = {width:'100%',height:'100%',display:'grid',placeItems:'center',fontSize:64,color:'#fff',background:'#111827'};\n  return <div data-scene-id={${JSON.stringify(id)}} style={style}>{${JSON.stringify(title)}}</div>;\n}\n\nexport default Scene;\n`);
        return print(scene);
      }
      const rows=[]; let startMs=0;
      for (const scene of scenes) {
        rows.push({...scene,startMs});
        startMs += Number(scene.durationMs) || 0;
      }
      return print({kind:'live',manifest:file,title:outline.title,scenes:rows,durationMs:startMs,mode:state.mode,
        openFeedback:feedbackStore(project,course.id).list().filter(n=>n.status==='open'),
        nextCommand:scenes.length ? `${cli} inspect ${scenes[0].id}` : `${cli} scene add "场景标题"`});
    }
    if (command === 'status') return print({kind:'live',manifest:file,title:outline.title,mode:state.mode,
      scenes:scenes.map(scene=>({id:scene.id,title:scene.title,stage:state.scenes?.[scene.id]?.stage||'design'}))});
    requireThat(false, '当前 Live 工程支持 context、status、inspect 和 feedback list/show/export；页面命令请在 Presentation 工程中使用');
  }
  requireThat(uuid.test(course.id) && outline.id === course.id && outline.moduleIdentity?.id === course.id, '模块身份不一致');
  validate(outline.pages);
  const stateFile = path.join(project,'.creator',course.id+'.json');
  // Preserve explicit choices, including in older progress files.
  const state = fs.existsSync(stateFile) ? JSON.parse(read(stateFile)) : {mode:defaultMode,pages:{}};
  const policy = policyFor(state.mode);
  const mode = policy.mode;
  state.mode = mode;
  const persist = () => save(stateFile,state);
  if (command === 'outline' && a[0] === 'save') {
    requireThat(a.length === 2, syntax);
    const previous=outline.pages;
    applyOutline(outline,a[1]);
    const moved=previous.find((p,i)=>p.id!==outline.pages[i].id);
    const entry=outline.ppt?.entry;
    if (moved && entry && fs.existsSync(inside(course.directory,entry))) {
      const deck=registry(text(inside(course.directory,entry)),previous);
      history(project,course).commit({op:'outline',page:moved,updates:{
        [entry]:deck.finish(outline.pages),'outlines.json':JSON.stringify(outline,null,2)+'\n'
      }});
    } else save(file,outline);
  }
  const pages = outline.pages;
  const hash = digest([outline.title,outline.description,pages]);
  const approved = state.outline === hash;
  if (command === 'outline') {
    if (a[0] === 'approve') {
      requireThat(pages.length && a.length === 1, '请先制作大纲并获得用户确认');
      state.outline = hash;
      persist();
    } else requireThat(!a.length || (a.length === 1 && a[0] === 'show') || a[0] === 'save', syntax);
    return print({...designBrief,file, mode, title:outline.title, description:outline.description, pages, approved:state.outline === hash,
      guide:`${cli} guide outline`, instructions:'结合受众、材料和时长整理逐页标题与讲稿，用 outline save <JSON文件> 保存。'+
        (policy.outlineConfirmation && state.outline!==hash ? '展示后仅在用户明确确认时执行 outline approve。' : '')+policy.instructions});
  }
  if(command==='timing')return print(timing(pages,v));
  if(command==='lock')return print(lock(project,course,a[0]??'list',a[1]?pages[resolvePage(a[1])-1]:null,v.owner));
  const number = value => {
    requireThat(/^[1-9]\d*$/.test(value) && Number(value) <= pages.length, '页码无效，当前共 '+pages.length+' 页');
    return Number(value);
  };
  if (command === 'screenshot') {
    requireThat(pages.length && (v.all ? !a.length : a.length === 1), syntax);
    const ns = v.all ? pages.map((_,i)=>i+1) : [...new Set(a[0].split(',').map(resolvePage))];
    const dest = path.resolve(v['output-dir'] ?? path.join(course.directory,'_scratchpad','screenshots'));
    return {capture:[process.execPath,project,file,ns.join(','),dest,...(v.actions?['--actions',path.resolve(v.actions),'--keep-pages']:[]),...(v.audit?['--audit',v.audit]:[]),...(v['contact-sheet'] ? ['--contact-sheet'] : [])]};
  }
  if (command === 'inspect') {
    requireThat(a.length <= 1,syntax);
    return print(a.length ? pages[resolvePage(a[0])-1] : outline);
  }
  function resolvePage(value) {
    const id = value.trim().toLowerCase();
    if (!uuid.test(id)) return number(id);
    const index = pages.findIndex(p => p.id === id);
    requireThat(index >= 0, '当前工程中找不到页面 UUID：' + value);
    return index + 1;
  }
  if (command==='undo') {
    requireThat(!a.length,syntax);
    return print(history(project,course).undo());
  }
  if(command==='page'&&['import','export','copy'].includes(a[0]))return print(transfer({project,course,args:a,options:v}));
  if(command==='page'&&['rename','split','merge'].includes(a[0]))return print(combine({course,project,outline,state,resolvePage,args:a,options:v}));
  if (command==='page') return print(operate({course,project,outline,state,resolvePage,args:a,options:v,syntax}));
  const screenshots=path.join(course.directory,'_scratchpad','screenshots');
  const captureArgs=ns=>[process.execPath,project,file,ns.join(','),screenshots];
  if (command==='test') {
    requireThat(a.length===1 && a[0]==='interaction' && v.actions && pages.length,syntax);
    return {capture:[...captureArgs(pages.map((_,i)=>i+1)),'--actions',path.resolve(v.actions)]};
  }
  if (command==='feedback'||command==='diff') {
    requireThat(v.actions===undefined || (v.actions && (command==='diff'||a[0]==='resolve')),syntax);
    const store=feedbackStore(project,course.id);
    if(command==='feedback'&&a.length===2&&a[0]==='reopen')return print(store.reopen(a[1]));
    if(command==='feedback'&&a.length===2&&a[0]==='export')return print(store.exportNotes(path.resolve(a[1])));
    const pageNumber=id=>pages.findIndex(p=>p.id===id)+1 || null;
    if (command==='feedback' && a[0]==='list' && a.length===1) {
      return print({projectId:course.id,feedback:store.list().map(n=>({id:n.id,status:n.status,page:n.page,
        pageNumber:pageNumber(n.page),comment:n.comment,createdAt:n.createdAt}))});
    }
    const diff=command==='diff';
    requireThat(diff ? a.length===1 : a.length===2 && ['show','resolve'].includes(a[0]),syntax);
    const id=diff ? (uuid.test(a[0].toLowerCase()) ? a[0].toLowerCase() : pages[resolvePage(a[0])-1].id) : null;
    const noteId=diff ? store.list().findLast(n=>n.page===id)?.id : a[1];
    const change=diff?history(project,course).diff(id):null;
    if (!noteId) {
      requireThat(change,'该页没有已保存的批注或最近一次页面操作记录');
      return print(change);
    }
    const note=store.show(noteId);
    const n=pageNumber(note.page);
    const {sourceHash:revision}=await snapshot(course,false,true);
    if (!diff && a[0]==='show') return print({...note,pageNumber:n,sourceChanged:revision!==note.revision});
    if (diff && !v.actions && note.after && note.afterRevision===revision) return print({...note,pageNumber:n,change});
    requireThat(n,'页面已删除，仍可用 feedback show 查看原批注');
    requireThat(diff || note.status==='open','该批注已处理');
    const [python,...args]=pythonCommand();
    const run=spawnSync(python,[...args,path.join(root,'scripts/screenshot.py'),...captureArgs([n]),...(v.actions?['--actions',path.resolve(v.actions)]:[])],
      {windowsHide:true,encoding:'utf8',env:{...process.env,PYTHONIOENCODING:'utf-8'}});
    if (run.error) throw run.error;
    requireThat(run.status===0,run.stdout||run.stderr||'页面截图失败');
    const result=JSON.parse(run.stdout);
    requireThat(result.ok && result.pages[0]?.id===note.page && (await snapshot(course,false,true)).sourceHash===revision,
      '页面身份或源码版本改变，请重试');
    const after=result.pages[0].afterScreenshot??result.pages[0].screenshot;
    return print({...(diff ? {...note,after,afterRevision:revision} : store.resolve(noteId,after,revision,Boolean(v.actions))),pageNumber:n,change});
  }
  const key = n => digest([n===1,pages[n-1]]);
  // Older versions included the first-three-page boundary in this fingerprint.
  pages.forEach((page,i)=>{
    const record = state.pages[page.id];
    if (record?.key===digest([i===0,i<3,page])) record.key=key(i+1);
  });
  const target = [...projectArg,
    ...(courses.length > 1 || v.module ? ['--module',course.id] : [])];
  const run = name => name ? [cli,commandName(name),...target].join(' ') : null;
  const sourceFor=pageSources(course,outline);
  const verification=(p,i)=>{
    const prior=state.pages[p.id];
    if (!prior || !['checked','accepted','acceptance'].includes(prior.stage)) return 'unknown';
    const current=sourceFor(p.id);
    if (current===false || prior.key!==key(i+1) || (prior.source ?? null)!==current) return 'stale';
    return current && prior.source ? 'current' : 'unknown';
  };
  const progress = () => {
    const result = plan(state,pages,hash,key,verification);
    return {...result,nextCommand:run(result.next)};
  };
  const before = progress();
  if (command==='mode') {
    if (a.length) {
      requireThat(a.length===2 && a[0]==='set',syntax);
      const selected = policyFor(a[1]);
      if (selected.mode!==mode) {
        state.mode = selected.mode;
        delete state.batch;
        persist();
      }
    }
    const {samplePages,nextCommand,awaitingUser} = progress();
    return print({...policyFor(state.mode),samplePages,nextCommand,awaitingUser});
  }
  let context;
  if (agent||command==='status') {
    const open=feedbackStore(project,course.id).list().filter(note=>note.status==='open');
    if (agent) {
      context=agentTask({project,course,progress:before,run,open,modeGuide:`${cli} guide `+mode,selectSamples:!state.samplePages});
      const stale=pages.filter((p,i)=>verification(p,i)==='stale');
      if(stale.length)context.stalePages=stale.map(p=>p.id);
      if(v.scaffold)requireThat(context.stage==='page' && before.pages[context.number-1].stage==='implement',
        `仅在当前页进入实现阶段后可生成骨架。运行 ${cli} ${startCommand} 查看下一步。`);
      if(context.stage!=='page')return print(context);
      a.push(pages[context.number-1].id);
      command='create';
    } else {
      const results=pages.map((p,i)=>({page:i+1,id:p.id,result:verification(p,i)}));
    return print({projectId:course.id,title:outline.title,...before,locks:lock(project,course,'list'),
        verification:v.stale?results.filter(p=>p.result!=='current'):results,
        openFeedback:open.map(note=>({id:note.id,page:note.page}))});
    }
  }
  const saveStage = (row,stage) => {
    state.pages[row.id] = {key:key(row.page),stage,...(stage==='accepted'?{source:state.pages[row.id]?.source}:{}),...(row.localEdit ? {localEdit:hash} : {})};
  };
  if (command==='samples') {
    requireThat(mode==='standard','样板页仅适用于 Standard 模式');
    if (a[0]==='set') {
      requireThat(a.length===2,syntax);
      requireThat(approved,`请先确认大纲并执行 ${cli} outline approve`);
      const ids = a[1].split(',').map(value=>pages[resolvePage(value)-1].id);
      requireThat(ids.length<=3 && new Set(ids).size===ids.length,`请选择 1–3 张不重复的样板页，如 ${cli} samples set 1,4,7`);
      requireThat(!before.pages.some(r=>r.localEdit && ids.includes(r.id)),'请选择局部修订以外的页面');
      state.samplePages=ids;
      persist();
    } else if (a.length) {
      requireThat(a.length===1 && ['approve','accept'].includes(a[0]),syntax);
      requireThat(before.next==='samples '+a[0], '当前不能集中确认，请先执行 '+(before.nextCommand ?? `${cli} status`));
      const design = a[0]==='approve';
      for (const row of before.pages) {
        if (row.sample && row.stage===(design ? 'designApproval' : 'acceptance')) {
          saveStage(row,design ? 'implement' : 'accepted');
        }
      }
      persist();
    }
    const {samplePages,pages:rows,next,nextCommand,awaitingUser} = progress();
    const instructions = {
      sampleDesigns:'集中展示样板设计，等用户明确同意后执行 samples approve。',
      samplePreviews:'展示真实样板和操作入口，等用户验收后执行 samples accept。',
    }[awaitingUser] ?? policy.instructions;
    return print({mode,samplePages,pages:rows.filter(r=>r.sample),next,nextCommand,awaitingUser,instructions});
  }
  requireThat(a.length===1,syntax);
  const n = resolvePage(a[0]);
  const page = pages[n-1];
  const row = before.pages[n-1];
  const action = name => run(name+' '+(name==='create' && uuid.test(a[0].toLowerCase()) ? page.id : n));
  const topics = [
    [/埋点|问卷|调研|投票|数据采集|收集答案|tracking|survey/i,'tracking'],
    [/习题|练习|测验|答题|选择题|quiz/i,'quiz'],
    [/大模型|智能问答|LLM/i,'llm'], [/GPU|CUDA/i,'gpu'],
    [/音频|配音/,'audio'], [/视频/,'video'],
  ].filter(([pattern])=>pattern.test(page.title+' '+(page.snippet??''))).map(([,name])=>name);
  const references = (...names)=>[...new Set([...names,...topics])].map(name=>`${cli} skill --reference `+name);
  if(command==='edit'||agent){
    const occupied=lock(project,course,'list').find(item=>item.page===page.id);
    if(occupied)context={...context,occupied};
  }
  if (command==='review') return print({player,preview:run('preview --page '+page.id+' --background'),page,mode,stage:row.stage,guides:references(mode,'design','evaluation','capture'),
    guide:`${cli} skill --reference evaluation`,instructions:'打开实际截图，对照当前方案，实测交互并报告未验证项。',capture:action('screenshot')});
  if (command==='edit') {
    const entry = outline.ppt?.entry || outline.entry;
    const imported = !state.outline && !state.pages[page.id] && Object.values(state.pages).every(p=>p.localEdit)
      && entry && fs.statSync(path.join(course.directory,entry), {throwIfNoEntry:false})?.isFile();
    row.localEdit = Boolean(!v.redesign && (row.localEdit || imported) && (!state.outline || approved));
  }
  requireThat(approved || !policy.outlineConfirmation || row.localEdit, `请先展示当前大纲，得到用户明确确认后执行 ${cli} outline approve`);
  const done = ['checked','accepted'].includes(row.stage);
  const active = before.pages.find(r=>before.next==='create '+r.page);
  const group = row.sample && active?.sample && active.stage===row.stage;
  const waiting = row.sample && ['designApproval','acceptance'].includes(row.stage);
  const revisit = done && (command!=='edit' || !before.next || row.sample || (active && n<active.page && !active.sample));
  requireThat(row.localEdit || revisit || before.next==='create '+n || group || waiting,
    '请先执行 '+before.nextCommand);
  if (command==='edit') {
    requireThat(row.localEdit || v.redesign || !['design','designApproval'].includes(row.stage),'请先完成设计确认，或用 edit --redesign 重新设计');
    history(project,course).beginEdit(page,registeredFolder(course,page.id),state.pages[page.id]);
    delete state.batch;
    // Keep unconfirmed direct edits distinct from an approved design if the mode changes.
    const direct = !row.localEdit && (mode==='draft' || (mode==='standard' && !row.sample));
    saveStage(row,v.redesign || direct ? 'design' : 'implement');
    persist();
  } else {
    requireThat(v.record!=='' && v['batch-to']!=='',syntax);
    if (v['batch-to']) {
      const to = resolvePage(v['batch-to']);
      requireThat(mode==='advanced' && approved && !row.localEdit && !v.record && before.next==='create '+n &&
        n>=4 && to>=n && before.pages.slice(0,3).every(r=>r.stage==='accepted'),
        `前 3 页需先验收。已自检的页面经用户验收后可用 ${cli} create <页码> --record accepted`);
      state.batch = {hash,from:n,to};
      persist();
    }
    if (v.record!==undefined) {
      requireThat(!waiting,'样板页需要集中确认，请执行 '+before.nextCommand);
      const [record,nextStage] = mode==='advanced' && row.stage==='checked' && v.record==='accepted'
        ? ['accepted','accepted'] : transition(mode,row);
      requireThat(v.record===record,'当前阶段无法记录该操作：'+row.stage);
      if (row.sample) state.samplePages ??= before.samplePages;
      saveStage(row,nextStage);
      if(record==='checked') {
        const source=sourceFor(page.id);
        requireThat(source!==false,'本页缺少入口、注册、源码或依赖，请补齐后再自检。');
        state.pages[page.id].source=source;
      }
      persist();
      if(record==='checked')history(project,course).finishEdit(page.id);
    }
  }
  const after = progress();
  const {stage:current,batch,localEdit,sample} = after.pages[n-1];
  const [guide,defaultInstructions] = stages[current];
  let instructions = defaultInstructions;
  const [record] = transition(mode,after.pages[n-1]);
  let recordAfterAction = record ? action('create')+' --record '+record : null;
  if (sample && ['designApproval','acceptance'].includes(current)) {
    const ready = after.next==='samples '+(current==='designApproval'?'approve':'accept');
    instructions = ready ? '集中展示样板页'+(current==='designApproval'?'设计方案':'实际效果与交互')+'，等用户明确同意后再记录。'
      : '继续完成其余样板页，全部就绪后集中展示。';
    recordAfterAction = ready ? after.nextCommand : null;
  } else if (current==='implement') {
    if (localEdit) instructions='只修改本页指定内容，保留其余页面。截图复查受影响区域并实测交互，再记录 checked。';
    else if (mode==='draft' || (mode==='standard' && !sample)) {
      instructions=(mode==='draft'?'按本页视觉方案用 React 和 Shared 实现。':'沿用样板风格，按本页内容独立构图，按需生图。')+
        '维护独立页目录和注册，打开真实截图、实测核心交互并修复复查后记录 checked。';
    }
  }
  const missing=current==='implement' && canScaffold(course,page.id);
  if (agent) {
    if (v.scaffold && missing) {
      operate({course,project,outline,state,resolvePage,args:['scaffold',page.id],options:{},syntax:commands.page});
      context.created=true;
    }
    delete context.number;
    context.source=registeredFolder(course,page.id);
    if(context.source)context.source=path.join(course.directory,'pages',context.source);
    else if(current==='implement' && !missing) {
      requireThat(!v.scaffold,'无法识别静态页面注册，请先检查 Presentation 入口。');
      context.warning='无法定位独立页面目录，请检查 Presentation 入口并保留原有注册方式。';
    }
    context.snippet=page.snippet??'';
    context.guidance=`${cli} guide`;
    if (after.awaitingUser)context.recordAfterConfirmation=recordAfterAction;
  }
  print({player,...designBrief,...context,preview:run('preview --page '+page.id+' --background'),page:n,id:page.id,title:page.title,layout:n===1?'cover':'content',directory:course.directory,
    entry:outline.ppt?.entry,mode,stage:current,batch,localEdit,sample,samplePages:after.samplePages,
    instructions,guides:references(mode,'design',guide,...(current==='implement'?['assets','evaluation']:[])).map(cmd=>agent?cmd.replace('skill --reference','guide'):cmd),
    ...(current==='design'?{examples,...(mode==='advanced'?{guideDir}:{})}:{}),
    ...(missing && !v.scaffold ? {scaffold:run(agent?'agent --scaffold':'page scaffold '+page.id)} : {}),
    narration:action('inspect'),capture:action('screenshot'),recordAfterAction:agent && after.awaitingUser ? null:recordAfterAction,...(!agent?{nextCommand:after.nextCommand}:{}),awaitingUser:after.awaitingUser});
}
