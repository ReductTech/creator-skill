import {cli,entry} from './cli-name.mjs';
import fs from 'node:fs';
import path from 'node:path';
import {readCourses} from '../player-preview/scripts/courses.mjs';
import {defaultMode,modeGuidance,policies} from './modes.mjs';

export const player={
  read:`${cli} guide player`,
  required:'只做 1600×900 页内内容与交互，翻页、页码、讲稿和全屏由播放器提供。',
  preview:`禁止重复实现平台能力。首张实页用 ${cli} preview --background，核对并分享实际地址。每个工程独立启动，同课复用，不主动关停。截图只用于自检，交付用 ${cli} export。`,
};

export const designBrief = {
  designGuide:`${cli} guide design`,
  visualPlan:'所有模式必读设计指南。随大纲逐页说明主视觉、空间关系、阅读顺序和核心交互（可无），按 UUID 另记于模块 _scratchpad/visual-plan.md。复用整页构图须有教学理由。',
};
const basics={
  ...designBrief,modeGuidance,
  workspace:`${cli} guide workspace`,wiki:`${cli} wiki search 关键词`,
  player,
  role:'由当前助手理解材料、设计和编写 React。CLI 负责文件、注册、进度、截图和测试。仅讨论时不写入。',
  guidance:`${cli} guide`,
  commands:`${cli} capabilities`,
};
export function locateProject(cwd) {
  // Only walk upwards to an actual course, never select an unrelated sibling.
  for(let dir=cwd;;dir=path.dirname(dir)) {
    if(fs.statSync(path.join(dir,'modules'),{throwIfNoEntry:false})?.isDirectory() && readCourses(path.join(dir,'modules')).length)return dir;
    if(fs.existsSync(path.join(dir,'outlines.json')) && /^[a-f0-9-]{36}$/.test(path.basename(dir))) {
      const parent=path.dirname(dir);
      return path.basename(parent)==='modules'?path.dirname(parent):parent;
    }
    if(dir===path.dirname(dir) || fs.existsSync(path.join(dir,'.git')))return cwd;
  }
}
export function startAgent(courses,project,command) {
  if (courses.length) return {...basics,stage:'select',project,
    instructions:'按用户目标选择工程，使用返回的命令接续。新建请使用独立的新目录。',
    example:`${cli} init <project> --outline outline.json`,
    courses:courses.map(({id,title})=>({id,title,command:command('agent --module '+id)}))};
  return {...basics,stage:'start',project,defaultMode,
    instructions:`已有内容用 ${cli} ${entry} --project 目录。先读设计指南并整理大纲与逐页视觉方案，再用 init --outline 一次创建工程并导入大纲。`,
    modes:Object.fromEntries(Object.entries(policies).map(([id,p])=>[id,p.instructions])),
    outlineExample:{title:'演示标题',pages:[{title:'页面标题',snippet:'本页讲稿'}]},
    outlineGuide:`${cli} guide outline`,example:`${cli} init <project> --outline outline.json --mode standard`,
    resume:`${cli} ${entry} --project <project>`,demo:`${cli} demo --page 2`};
}

// A complete single decision for the calling assistant. Never execute an approval.
export function agentTask({project,course,progress,run,open,modeGuide,selectSamples}) {
  const {mode,awaitingUser,next,pages}=progress;
  const base={...designBrief,modeGuidance,project,course:course.id,title:course.title,mode,modeGuide,awaitingUser,player,workspace:`${cli} guide workspace`,
    ...(open.length?{feedbackInstructions:'用户要求按批注修改时，先用 show 核对标记图和源码版本，再用 page edit 定位对应页面。复查后用反馈编号记录处理结果。'}:{}),
    resume:run('agent'),openFeedback:open.map(n=>({id:n.id,page:n.page,show:run('feedback show '+n.id),resolveAfterReview:run('feedback resolve '+n.id),...(pages.some(p=>p.id===n.page)?{edit:run('edit '+n.page)}:{})}))};
  if (next==='outline') {
    if (!pages.length) return {...base,stage:'outline',instructions:'按用户材料填写逐页大纲，保存后重新运行 resume。',
      guide:`${cli} guide outline`,example:{title:'演示标题',pages:[{title:'页面标题',snippet:'本页讲稿'}]},
      save:run('outline save outline.json')};
    return {...base,stage:'outlineApproval',instructions:`展示大纲和逐页视觉方案，等用户明确认可后才记录。已有工程只需局部修改时可直接用 ${cli} page edit 定位。`,
      pages:course.pages,recordAfterConfirmation:run('outline approve')};
  }
  if (next?.startsWith('samples ')) {
    const samples=pages.filter(p=>p.sample);
    const actual=next==='samples accept';
    return {...base,stage:actual?'samplePreviews':'sampleDesigns',samples,
      instructions:actual?'执行 capture 并打开整套缩略图，检查视觉节奏和重复构图。保留有教学依据的重复，修正套版页并复测。用 preview 在本地浏览器集中展示样板实页和交互，分享实际地址，等用户明确验收。':'集中展示样板设计，等用户明确认可。',
      ...(actual?{capture:run('screenshot '+samples.map(p=>p.page).join(',')+' --contact-sheet'),
        preview:run('preview --page '+samples[0].id+' --background')}:{}),
      recordAfterConfirmation:run(next)};
  }
  if (!next)return {...base,stage:'review',instructions:'执行 capture 并打开整套缩略图，检查视觉节奏和重复构图。保留有教学依据的重复，修正套版页并复测。用 preview 在本地浏览器核对全套实际渲染和交互，分享实际地址，报告未验证项。仅按用户要求交付，打包默认保留原稿。',check:`${cli} check `+JSON.stringify(course.directory.replaceAll('\\','/')),preview:run('preview --background'),capture:run('screenshot --all --contact-sheet')};
  const n=Number(next.split(' ')[1]);
  return {...base,stage:'page',number:n,
    ...(selectSamples&&pages[n-1].sample?{sampleSelection:`先选 1–3 张代表页，用 ${cli} samples set 指定逗号分隔的页码，然后重新运行 resume。默认首张待制作页。`,
      example:run('samples set '+n)}:{})};
}

