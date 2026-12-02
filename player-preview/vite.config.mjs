import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {defineConfig, loadEnv, normalizePath} from 'vite';
import react from '@vitejs/plugin-react';
import tailwind from '@tailwindcss/vite';
import {readCourses, entryExport} from './scripts/courses.mjs';
import {paperfigureAgentPlugin} from '../scripts/integration/shuku-agent.mjs';

const root = fileURLToPath(new URL('.', import.meta.url));

export default defineConfig(({mode}) => {
  const env = {...loadEnv(mode, root, ''), ...process.env};
  const targetConfig = path.resolve(root, env.CREATOR_SKILL_TARGET_CONFIG || '../target-root.json');
  let targetRoot;
  if (fs.existsSync(targetConfig)) {
    const config = JSON.parse(fs.readFileSync(targetConfig, 'utf8').replace(/^\uFEFF/, ''));
    if (!config || Object.keys(config).length !== 1 || typeof config.targetRoot !== 'string' ||
        !path.isAbsolute(config.targetRoot) || !fs.statSync(config.targetRoot).isDirectory()) {
      throw Error('target-root.json 必须只含 targetRoot，并指向已存在的课程工程绝对路径。');
    }
    targetRoot = path.resolve(config.targetRoot);
  } else if (env.CREATOR_SKILL_TARGET_CONFIG) {
    throw Error(`找不到指定的目标配置：${targetConfig}`);
  }
  const coursesRoot = targetRoot && (fs.existsSync(path.join(targetRoot, 'modules')) ? path.join(targetRoot, 'modules') : targetRoot);
  const shukuRoot = path.resolve(root, env.SHUKU_ROOT || '../../Shuku');
  const runtime = path.join(shukuRoot, 'packages/course-runtime');
  const style = coursesRoot && fs.existsSync(path.join(coursesRoot, 'shared/style.json'))
    ? path.join(coursesRoot, 'shared') : path.resolve(root, '../shared');
  const courses = coursesRoot ? readCourses(coursesRoot) : [];
  if (courses.length && !fs.existsSync(path.join(runtime, 'react/index.ts'))) {
    throw Error(`未找到 Shuku 课程运行时：${runtime}。请在 player-preview/.env.local 设置 SHUKU_ROOT。`);
  }
  const localPlayer = normalizePath(path.join(root, 'src/index.ts'));
  const runtimeReact = normalizePath(path.join(style, 'react'));
  const sharedRoot = normalizePath(style);
  const plugin = {
    name: 'local-course-preview', enforce: 'pre',
    async resolveId(id, importer) {
      if (id.startsWith('virtual:preview-')) return '\0' + id;
      if (id === 'virtual:creator-skill-documents') return '\0preview-documents';
      if (id === '@preview/runtime') return path.join(style, 'react/presentation/index.ts');
      if (importer && (id.startsWith('.') || path.isAbsolute(id))) {
        const target = normalizePath(path.resolve(path.dirname(importer.split('?')[0]), id));
        // Reuse platform course components, but always use the player copied into this folder.
        if (target === normalizePath(path.join(shukuRoot, 'packages/player/src')) ||
            target === normalizePath(path.join(shukuRoot, 'packages/player/src/index.ts'))) return localPlayer;
        if (target === sharedRoot || target.startsWith(sharedRoot + '/')) {
          return this.resolve(target, importer, {skipSelf: true});
        }
      }
      // Courses and the external runtime must resolve packages from this project's node_modules.
      if (importer && !id.startsWith('.') && !id.startsWith('/') && !id.startsWith('\0') &&
          !id.startsWith('virtual:') && !id.startsWith('node:') && !/^[A-Za-z]:/.test(id)) {
        return this.resolve(id, path.join(root, 'package.json'), {skipSelf: true});
      }
    },
    load(id) {
      if (id === '\0virtual:preview-catalog') return `export default ${JSON.stringify(courses.map(({directory, ...course}) => course))};`;
      if (id === '\0preview-documents') {
        const creator = courses.find(course => course.alias === 'creator-guide');
        const file = creator && path.join(creator.directory, 'assets/creator-skill-documents.json');
        return `export default ${file && fs.existsSync(file) ? JSON.stringify(JSON.parse(fs.readFileSync(file, 'utf8')).documents || []) : '[]'};`;
      }
      if (id.startsWith('\0virtual:preview-course:')) {
        const course = courses.find(course => course.id === id.slice('\0virtual:preview-course:'.length));
        if (!course) throw Error('未知课程');
        const imports = [];
        for (const [key, entry] of [['loadGuide', course.entry], ['loadPresentation', course.ppt?.entry]]) {
          imports.push(entry
            ? `export const ${key}=()=>import(${JSON.stringify(normalizePath(path.join(course.directory, entry)))});`
            : `export const ${key}=async()=>null;`);
        }
        imports.push(`export const guideExport = ${JSON.stringify(course.entry ? entryExport(course, course.entry) : '')};`);
        return imports.join('\n');
      }
    },
    configureServer(server) {
      // Metadata can be added or removed after startup, not only edited in place.
      if (coursesRoot) server.watcher.add(coursesRoot);
      let catalogRefresh;
      server.watcher.on('all', (event, file) => {
        const outlineChanged = path.basename(file) === 'outlines.json';
        const moduleFolderChanged = ['addDir', 'unlinkDir'].includes(event) &&
          coursesRoot && path.dirname(path.resolve(file)) === coursesRoot;
        if (!outlineChanged && !moduleFolderChanged) return;
        clearTimeout(catalogRefresh);
        catalogRefresh = setTimeout(() => {
          try {
            const next = coursesRoot ? readCourses(coursesRoot) : [];
            if (JSON.stringify(next) !== JSON.stringify(courses)) void server.restart();
          } catch (error) {
            server.config.logger.warn(`图组目录更新失败：${error.message}`);
          }
        }, 150);
      });
      server.httpServer?.once('close', () => clearTimeout(catalogRefresh));
      server.middlewares.use((request, _response, next) => {
        const url = new URL(request.url || '/', 'http://localhost');
        // Single-argument moduleAssetUrl uses the current course identity.
        let pathname;
        try { pathname = decodeURIComponent(url.pathname); } catch { return next(); }
        for (const course of courses) {
          const prefix = `/${course.assetId}/`;
          if (pathname.startsWith(prefix)) {
            const base = path.join(course.directory, 'assets');
            const file = path.resolve(base, pathname.slice(prefix.length));
            if (file.startsWith(base + path.sep) && fs.existsSync(file) && fs.statSync(file).isFile()) {
              // Serve course assets directly: Windows drive URLs can otherwise
              // fall through Vite's SPA fallback and return index.html as an image.
              const mime = {'.webp':'image/webp','.png':'image/png','.jpg':'image/jpeg','.jpeg':'image/jpeg','.svg':'image/svg+xml','.json':'application/json','.glb':'model/gltf-binary'};
              _response.setHeader('Content-Type', mime[path.extname(file).toLowerCase()] || 'application/octet-stream');
              _response.setHeader('Cache-Control', 'no-cache');
              _response.end(fs.readFileSync(file));
              return;
            }
            break;
          }
        }
        next();
      });
    },
  };
  return {
    root, envDir: root, publicDir: false,
    cacheDir: path.join(root, 'node_modules/.vite-creator-paper'),
    // Load only the selected course; optional survey demos need a newer Shuku checkout.
    optimizeDeps: {noDiscovery: true, include: ['react', 'react-dom', 'react-dom/client', 'react/jsx-runtime', 'react/jsx-dev-runtime', 'lucide-react']},
    plugins: [plugin, paperfigureAgentPlugin(targetRoot), react(), tailwind()],
    resolve: {
      dedupe: ['react', 'react-dom', 'lucide-react'],
      alias: [
        {find: '@preview/survey-template', replacement: normalizePath(path.join(shukuRoot, 'packages/course-styles/default/react/learning/SurveyTemplate.tsx'))},
        {find: '@preview/survey-example', replacement: normalizePath(path.join(shukuRoot, 'packages/course-styles/default/examples/survey/SurveyExample.tsx'))},
        {find: '@shuku/course-runtime', replacement: normalizePath(runtime)},
        {find: '@shuku/course-style', replacement: normalizePath(style)},
        {find: '@shuku/player', replacement: localPlayer},
        {find: '@preview/runtime', replacement: runtimeReact + '/presentation/index.ts'},
        {find: '@preview/runtime-styles', replacement: normalizePath(path.join(style, 'vendor/mathlive/mathlive-fonts.css'))},
      ],
    },
    server: {
      host: '127.0.0.1', port: 5174, strictPort: true,
      fs: {strict: true, allow: [root, style, ...(coursesRoot ? [coursesRoot] : []), runtime, path.join(shukuRoot, 'packages/player'), path.join(shukuRoot, 'packages/course-styles/default')]},
      proxy: env.SHUKU_API_URL ? {'/api': {target: env.SHUKU_API_URL, changeOrigin: true}} : undefined,
    },
  };
});
