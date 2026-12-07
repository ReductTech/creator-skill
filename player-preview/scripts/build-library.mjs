import fs from 'node:fs/promises';
import {build} from 'esbuild';
import {fileURLToPath} from 'node:url';
import path from 'node:path';
const root=fileURLToPath(new URL('../',import.meta.url));
const result=await build({absWorkingDir:root,entryPoints:['src/index.ts'],bundle:true,write:false,format:'esm',platform:'browser',jsx:'automatic',outdir:'dist',external:['react','react/*','react-dom','react-dom/*'],loader:{'.svg':'dataurl','.woff2':'dataurl'}});
await fs.mkdir(path.join(root,'dist'),{recursive:true});
for(const file of result.outputFiles)await fs.writeFile(path.join(root,'dist',file.path.endsWith('.css')?'style.css':path.basename(file.path)),file.contents);
