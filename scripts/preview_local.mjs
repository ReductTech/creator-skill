// Configure the original Vite preview for this checkout without personal paths.
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
const root=path.dirname(path.dirname(fileURLToPath(import.meta.url)));
const args=process.argv.slice(2);
const runtimeIndex=args.indexOf('--shuku-root');
const runtime=runtimeIndex<0?path.join(root,'.local/shuku'):path.resolve(args.splice(runtimeIndex,2)[1]);
const directory=path.join(root,'_scratchpad/preview');fs.mkdirSync(directory,{recursive:true});
const config=path.join(directory,'target-root.json');fs.writeFileSync(config,JSON.stringify({targetRoot:root}));
if(!fs.existsSync(path.join(runtime,'packages/course-runtime/react/index.ts')))throw Error('Provide the original Shuku runtime using --shuku-root <directory>.');
const vite=path.join(root,'player-preview/node_modules/vite/bin/vite.js');
if(!fs.existsSync(vite))throw Error('Preview dependencies are missing. Run npm --prefix player-preview ci, then retry.');
const child=spawn(process.execPath,[vite,'--config',path.join(root,'player-preview/vite.config.mjs'),'--host','127.0.0.1','--port','5186','--strictPort',...args],{cwd:root,stdio:'inherit',env:{...process.env,SHUKU_ROOT:runtime,CREATOR_SKILL_TARGET_CONFIG:config}});
child.on('exit',code=>{process.exitCode=code??1;});
