import fs from 'node:fs';
import {randomUUID} from 'node:crypto';

function requireThat(ok,message) { if(!ok)throw Error(message); }
export const uuid = /^[a-f0-9]{8}-(?:[a-f0-9]{4}-){3}[a-f0-9]{12}$/;
export function validate(pages) {
  requireThat(Array.isArray(pages), '缺少 pages 数组');
  const ids = new Set();
  for (const p of pages) {
    requireThat(typeof p.id === 'string' && uuid.test(p.id) && !ids.has(p.id), '页面 UUID 无效或重复');
    ids.add(p.id);
    requireThat(typeof p.title === 'string' && p.title.trim() && typeof (p.snippet ?? '') === 'string', '请检查标题和讲稿');
  }
}

export function applyOutline(outline, source) {
  const draft = JSON.parse(fs.readFileSync(source==='-'?0:source,'utf8').replace(/^\uFEFF/,''));
  requireThat(Array.isArray(draft.pages) && draft.pages.length, '请提供非空 pages 数组');
  const ids = new Set(outline.pages.map(p => p.id));
  const pages = draft.pages.map(p => {
    requireThat(Object.keys(p).every(k => ['id','title','snippet'].includes(k)), '每页只允许 id、title、snippet');
    requireThat(p.id === undefined || ids.has(p.id), '已有页面应沿用原 UUID，新增页面省略 id');
    const previous = outline.pages.find(item => item.id === p.id);
    const title = p.title ?? previous?.title ?? '';
    requireThat(typeof title === 'string', '页面标题应为字符串');
    return {id:p.id ?? randomUUID(), title:title.trim() ? title : '未命名标题', snippet:p.snippet ?? previous?.snippet ?? ''};
  });
  validate(pages);
  requireThat([...ids].every(id => pages.some(p => p.id === id)), '缺少已有页面，请保留原 UUID。删除页面需同步调整源码和注册。');
  for (const key of ['title','description']) {
    if (draft[key] !== undefined) {
      requireThat(typeof draft[key] === 'string' && (key !== 'title' || draft[key].trim()), '请检查课程' + key);
      outline[key] = draft[key];
    }
  }
  outline.pages = pages;

}

