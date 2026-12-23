import fs from 'node:fs';
import path from 'node:path';
import {readProjectManifest} from '../../bin/project-manifest.mjs';

export function readCourses(root) {
  return fs.readdirSync(root, {withFileTypes: true}).flatMap(item => {
    if (!item.isDirectory() || !/^[a-f0-9-]{36}$/.test(item.name)) return [];
    const directory = path.join(root, item.name);
    const manifestFile = ['outlines.json', 'live.json'].find(name => fs.existsSync(path.join(directory, name)));
    if (!manifestFile) return [];
    const discovered = readProjectManifest(directory);
    const outline = discovered.manifest;
    const pages = discovered.kind === 'live'
      ? (Array.isArray(outline.scenes) && outline.scenes.length
          ? outline.scenes.map(scene => ({id: scene.id, title: scene.title || scene.id, snippet: scene.snippet || ''}))
          : [{id: outline.id || item.name, title: outline.title || 'Live', snippet: ''}])
      : outline.pages;
    for (const entry of [outline.entry, outline.ppt?.entry, ...((outline.scenes || []).map(scene => scene.entry))].filter(Boolean)) {
      const resolved = path.resolve(directory, entry);
      if (!resolved.startsWith(directory + path.sep)) throw Error('工程入口越界：' + entry);
    }
    return [{...outline, pages, manifest: manifestFile, kind: discovered.kind, id: item.name, directory, assetId: outline.moduleIdentity?.id || item.name}];
  }).sort((a, b) => a.title.localeCompare(b.title, 'zh-CN'));
}
