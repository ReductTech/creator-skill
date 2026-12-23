export const defaultMode = 'standard';
export const modeGuidance = '如果用户没有明确说明使用 Draft 或 Advanced，就使用 Standard。可以在适当的时候询问用户是否要降到 Draft 或升到 Advanced，用户明确选择后再切换。已有工程沿用保存的模式，缺失或留空时使用 Standard。';
export const policies = {
  draft: {
    label:'快速草稿', outlineConfirmation:false, designImages:'optional',
    review:'self', automaticContinuation:true,
    instructions:'保存大纲和逐页视觉方案后直接实现，逐页截图并实测核心交互，最后集中展示。'
  },
  standard: {
    label:'标准创作', outlineConfirmation:true, designImages:'samples',
    review:'samples', automaticContinuation:true,
    instructions:'确认大纲后用 creator samples set 选择 1–3 张代表页。集中确认设计、集中验收实页，再自动完成其余页。'
  },
  advanced: {
    label:'精细创作', outlineConfirmation:true, designImages:'each',
    review:'each', automaticContinuation:false,
    instructions:'逐页设计、确认、复刻、实测与验收。前 3 页验收后可按用户指定范围连续制作。'
  },
};

export function policyFor(mode) {
  if (mode == null || (typeof mode === 'string' && !mode.trim())) mode = defaultMode;
  if (typeof mode !== 'string' || !Object.hasOwn(policies, mode)) throw Error('请选择创作模式 draft、standard 或 advanced');
  return {mode,...policies[mode],guide:'creator skill --reference '+mode};
}

// Stored stages record actual work. A different policy may skip a wait, but
// must never write an approval, or discard a finished page on a mode switch.
export function plan(state, pages, hash, key, verification) {
  const {mode} = state;
  const approved = state.outline === hash;
  const rows = pages.map(({id,title},i) => {
    const page = i+1;
    const saved = state.pages[id];
    const entry = saved?.key === key(page) ? saved : null;
    const localEdit = entry?.localEdit === hash;
    const stale = entry && verification(pages[i],i)==='stale';
    const batch = mode==='advanced' && approved && page>=4 && state.batch?.hash===hash &&
      page>=state.batch.from && page<=state.batch.to;
    return {page,id,title,localEdit,batch,stage:stale ? 'implement' : entry?.stage};
  });
  const finished = r => ['checked','accepted'].includes(r.stage);
  const fallback = rows.find(r=>!finished(r) && !r.localEdit);
  const ids = state.samplePages ?? (fallback ? [fallback.id] : []);
  const samples = mode==='standard' ? rows.filter(r=>ids.includes(r.id) && !r.localEdit) : [];
  for (const row of rows) {
    row.sample = samples.includes(row);
    const direct = mode==='draft' || (mode==='standard' && !row.sample && !row.localEdit);
    if (direct) {
      if (row.stage==='acceptance') row.stage='checked';
      if (!finished(row)) row.stage='implement';
    } else {
      row.stage ??= 'design';
      if (row.sample && row.stage==='checked') row.stage='design';
      if (row.batch && row.stage==='designApproval') row.stage='implement';
      if (row.batch && row.stage==='acceptance') row.stage='checked';
    }
  }
  const editing = rows.find(r=>r.localEdit && !finished(r));
  // A group moves in rounds. In particular, no sample can be implemented
  // while another sample still needs a design or its approval.
  const phases = ['design','designApproval','implement','acceptance'];
  const samplePhase = phases.find(phase=>samples.some(r=>r.stage===phase));
  const result = {mode,approved,samplePages:samples.map(r=>r.id),pages:rows};
  if (!editing && (!rows.length || (!approved && policies[mode].outlineConfirmation))) {
    return {...result,next:'outline',awaitingUser:rows.length ? 'outline' : null};
  }
  if (!editing && ['designApproval','acceptance'].includes(samplePhase)) {
    const design = samplePhase==='designApproval';
    return {...result,next:design?'samples approve':'samples accept',awaitingUser:design?'sampleDesigns':'samplePreviews'};
  }
  const current = editing ?? samples.find(r=>r.stage===samplePhase) ?? rows.find(r=>!finished(r));
  const awaitingUser = {designApproval:'design',acceptance:'preview'}[current?.stage] ?? null;
  return {...result,next:current ? 'create '+current.page : null,awaitingUser};
}

export function transition(mode, row) {
  const automatic = mode==='draft' || row.batch || (mode==='standard' && !row.sample && !row.localEdit);
  switch (row.stage) {
    // Batch authorization skips the wait only while it remains valid.
    case 'design': return ['designed','designApproval'];
    case 'designApproval': return ['approved','implement'];
    case 'implement': return ['checked',automatic?'checked':'acceptance'];
    case 'acceptance': return ['accepted','accepted'];
    default: return [];
  }
}
