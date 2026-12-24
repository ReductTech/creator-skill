import fs from 'node:fs/promises';
import path from 'node:path';
import crypto from 'node:crypto';
import {pathToFileURL,fileURLToPath} from 'node:url';
import {build} from 'esbuild';

const root=fileURLToPath(new URL('../',import.meta.url));
const platform=path.join(root,'platform');
export async function syncPlatform(shuku){
 shuku=path.resolve(shuku);await fs.mkdir(platform,{recursive:true});
 const files={};
 async function save(name,bytes){const target=path.resolve(platform,name);if(!target.startsWith(platform+path.sep))throw Error('Invalid emitted path');await fs.mkdir(path.dirname(target),{recursive:true});await fs.writeFile(target,bytes);files[name]=crypto.createHash('sha256').update(bytes).digest('hex');}
 const profileModule=await import(pathToFileURL(path.join(shuku,'frontend/scripts/authoring/local-compiler-profile.mjs')));
 await profileModule.localCompilerProfile().generateBundle.call({emitFile:({fileName,source})=>{pending.push(save(fileName,source));}});
 await Promise.all(pending);pending.length=0;
 const compiler=path.join(shuku,'frontend/src/features/authoring/compiler/compiler.worker.ts');
 const common={bundle:true,write:false,platform:'browser',target:'es2022',jsx:'automatic',define:{'process.env.NODE_ENV':'"production"'},metafile:true};
 const compileWorker=compiler=>build({...common,entryPoints:[compiler],format:'iife',plugins:[{name:'local-wasm-url',setup(b){b.onResolve({filter:/esbuild\.wasm\?url$/},()=>({path:'wasm',namespace:'local-wasm'}));b.onLoad({filter:/.*/,namespace:'local-wasm'},()=>({contents:'export default "/compiler/esbuild.wasm"',loader:'js'}));}}]});
 const worker=await compileWorker(compiler);
 const liveWorker=await compileWorker(path.join(path.dirname(compiler),'live.worker.ts'));
 await save('compiler/worker.js',worker.outputFiles[0].contents);
 await save('compiler/live-worker.js',liveWorker.outputFiles[0].contents);
 await save('compiler/esbuild.wasm',await fs.readFile(path.join(shuku,'frontend/node_modules/esbuild-wasm/esbuild.wasm')));
 const frame=await build({...common,entryPoints:[path.join(shuku,'frontend/src/features/authoring/visual-editor/preview/LocalCoursePreview.tsx')],format:'esm',external:['react']});
 await save('compiler/frame.mjs',frame.outputFiles[0].contents);
 await save('compiler/frame.d.mts','import type {ForwardRefExoticComponent,RefAttributes} from "react";export const LocalCoursePreview:ForwardRefExoticComponent<{build:any;page:string;nonce:string;persistentPlayback?:boolean;onState?:(status:string,report?:unknown)=>void}&RefAttributes<HTMLIFrameElement>>;');
 const fonts=await import(pathToFileURL(path.join(shuku,'frontend/scripts/authoring/authoring-fonts.mjs')));
 await fonts.authoringFonts().generateBundle.call({emitFile:({fileName,source})=>pending.push(save(fileName,source))});await Promise.all(pending);
 const inputs={};for(const file of new Set([...Object.keys(worker.metafile.inputs),...Object.keys(liveWorker.metafile.inputs),...Object.keys(frame.metafile.inputs)])){try{const absolute=path.resolve(file);if(absolute.startsWith(shuku+path.sep))inputs[path.relative(shuku,absolute).replaceAll('\\','/')]=crypto.createHash('sha256').update(await fs.readFile(absolute)).digest('hex');}catch{}}
 await fs.writeFile(path.join(platform,'provenance.json'),JSON.stringify({schema:1,profile:'shuku-react-v1',engine:'esbuild-wasm',format:'iife',files,inputs},null,2)+'\n');
 console.log('Synchronized website compiler/profile/preview frame: '+Object.keys(files).length+' files');
}
const pending=[];
if(process.argv[1]&&path.resolve(process.argv[1])===fileURLToPath(import.meta.url)){const shuku=process.argv[2]||process.env.SHUKU_ROOT;if(!shuku)throw Error('Usage: node sync-platform.mjs <Shuku directory>');await syncPlatform(shuku);}
