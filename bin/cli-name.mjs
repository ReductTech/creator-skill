import path from 'node:path';

// npm uses a symlink on Unix and a command shim on Windows.
export const cli = ['cs','cs.mjs'].includes(path.basename(process.argv[1] ?? '')) ? 'cs' : 'creator';
export const entry = cli==='cs' ? 'context' : 'agent';
export function commandName(name) {
  if (cli!=='cs') return name;
  return name.replace(/^agent\b/,'context').replace(/^edit\b/,'page edit')
    .replace(/^screenshot --all\b/,'verify').replace(/^screenshot /,'verify --page ');
}
