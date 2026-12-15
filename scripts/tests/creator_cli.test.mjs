import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {mkdtempSync, rmSync, existsSync} from 'node:fs';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {fileURLToPath} from 'node:url';
import {test} from 'node:test';
import {createRequire} from 'node:module';

const cli = fileURLToPath(new URL('../../bin/creator.mjs', import.meta.url));
const require = createRequire(new URL('../../player-preview/package.json', import.meta.url));

test('init, compile starter JSX, inspect and pack from an unrelated directory', t => {
  const cwd = mkdtempSync(join(tmpdir(), 'creator-cli-'));
  t.after(() => rmSync(cwd, {recursive: true, force: true}));
  function run(...args) {
    const result = spawnSync(process.execPath, [cli, ...args], {
      cwd, encoding: 'utf8', env: {...process.env, CREATOR_SKILL_LOCAL_STATE: join(cwd, 'state')},
    });
    assert.equal(result.status, 0, result.stderr + result.stdout);
    return JSON.parse(result.stdout);
  }

  const doctor = run('doctor', '--group', 'preview');
  assert.ok(doctor.checks.some(check => check.name === 'Player Preview dependencies' && check.available));
  const name = '示例 deck';
  const {modulePath} = run('init', name);
  // Syntax and local imports only. The player remains the rendering authority.
  require('esbuild').buildSync({
    entryPoints: [join(modulePath, 'StarterPpt.tsx')],
    bundle: true, packages: 'external', write: false,
  });
  const report = run('check', name);
  assert.equal(report.moduleCount, 1);
  assert.equal(report.modules[0].pages, 2);
  const archive = run('pack', name, '--checks', 'basic');
  assert.equal(archive.outputCreated, true);
  assert.ok(existsSync(archive.output));
});

test('check propagates validation errors and pack requires a target', () => {
  for (const args of [['check', 'missing-creator-project'], ['pack']]) {
    const result = spawnSync(process.execPath, [cli, ...args], {encoding: 'utf8'});
    assert.equal(result.status, 2, result.stderr);
  }
});
