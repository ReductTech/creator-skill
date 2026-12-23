import fs from 'node:fs';
import path from 'node:path';

/**
 * Discover the one manifest used by a project.
 * Presentation projects use outlines.json. Live projects use live.json.
 */
export function readProjectManifest(directory) {
  const root = path.resolve(directory);
  const candidates = ['outlines.json', 'live.json'].filter(name => fs.existsSync(path.join(root, name)));
  if (candidates.length > 1) throw Error('工程同时包含 outlines.json 和 live.json，请只保留一个清单文件');
  if (!candidates.length) throw Error('找不到 outlines.json 或 live.json');
  const manifestPath = candidates[0];
  const manifest = JSON.parse(fs.readFileSync(path.join(root, manifestPath), 'utf8').replace(/^\uFEFF/, ''));
  const kind = manifestPath === 'live.json' ? 'live' : 'presentation';
  const units = kind === 'live' ? manifest.scenes : manifest.pages;
  if (!Array.isArray(units)) throw Error(`${manifestPath} 缺少 ${kind === 'live' ? 'scenes' : 'pages'} 数组`);
  return {root, kind, manifestPath, manifest, units};
}

export function manifestFile(directory, name) {
  return path.join(path.resolve(directory), name === 'live' ? 'live.json' : 'outlines.json');
}
