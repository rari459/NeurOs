// Fixture tests for scripts/bootstrap-workspace.sh. Run: node --test test/*.test.mjs
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import { execFileSync, spawn } from 'node:child_process';
import { mkdtempSync, mkdirSync, rmSync, writeFileSync, readFileSync } from 'node:fs';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { fileURLToPath } from 'node:url';

const SCRIPT = fileURLToPath(new URL('../scripts/bootstrap-workspace.sh', import.meta.url));

let rootDir;
let bareRepo;
let seedRepo;
let initialCommit;

function git(cwd, ...args) {
  return execFileSync('git', args, {
    cwd,
    encoding: 'utf8',
    env: {
      ...process.env,
      GIT_AUTHOR_NAME: 'Test User',
      GIT_AUTHOR_EMAIL: 'test@example.com',
      GIT_COMMITTER_NAME: 'Test User',
      GIT_COMMITTER_EMAIL: 'test@example.com',
    },
  }).trim();
}

async function runBootstrap(...args) {
  return new Promise((resolve) => {
    const child = spawn('bash', [SCRIPT, ...args], { stdio: ['ignore', 'pipe', 'pipe'] });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (d) => { stdout += d; });
    child.stderr.on('data', (d) => { stderr += d; });
    child.on('close', (status) => resolve({ status, stdout, stderr }));
  });
}

before(() => {
  rootDir = mkdtempSync(join(tmpdir(), 'neuros-bootstrap-test-'));
  bareRepo = join(rootDir, 'origin.git');
  seedRepo = join(rootDir, 'seed');

  git(rootDir, 'init', '--bare', '--initial-branch=main', bareRepo);
  git(rootDir, 'clone', bareRepo, seedRepo);
  git(seedRepo, 'checkout', '-b', 'main');
  writeFileSync(join(seedRepo, 'README.md'), '# NeurOs test\n', 'utf8');
  git(seedRepo, 'add', 'README.md');
  git(seedRepo, 'commit', '-m', 'Initial commit');
  git(seedRepo, 'push', '-u', 'origin', 'main');
  initialCommit = git(seedRepo, 'rev-parse', 'HEAD');
});

after(() => {
  rmSync(rootDir, { recursive: true, force: true });
});

test('clones into a non-existent directory and returns JSON', async () => {
  const ws = join(rootDir, 'ws-fresh');
  const r = await runBootstrap('--workspace', ws, '--repo', bareRepo, '--json');
  assert.equal(r.status, 0, r.stderr);
  const data = JSON.parse(r.stdout);
  assert.equal(data.action, 'cloned');
  assert.equal(data.workspace, ws);
  assert.equal(data.branch, 'main');
  assert.equal(data.commit, initialCommit);
  assert.equal(data.clean, true);
  assert.equal(readFileSync(join(ws, 'README.md'), 'utf8'), '# NeurOs test\n');
});

test('clones into an existing empty directory', async () => {
  const ws = join(rootDir, 'ws-empty');
  mkdirSync(ws);
  const r = await runBootstrap('--workspace', ws, '--repo', bareRepo);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, new RegExp(`^ready: cloned .* on main \\(${initialCommit}\\)`));
});

test('syncs an existing checkout to new upstream commits and creates task branch', async () => {
  const ws = join(rootDir, 'ws-sync');
  const r1 = await runBootstrap('--workspace', ws, '--repo', bareRepo);
  assert.equal(r1.status, 0, r1.stderr);

  // Push a new commit to origin/main
  writeFileSync(join(seedRepo, 'CHANGELOG.md'), 'v0.2\n', 'utf8');
  git(seedRepo, 'add', 'CHANGELOG.md');
  git(seedRepo, 'commit', '-m', 'Add changelog');
  git(seedRepo, 'push', 'origin', 'main');
  const secondCommit = git(seedRepo, 'rev-parse', 'HEAD');

  const r2 = await runBootstrap('--workspace', ws, '--repo', bareRepo, '--branch', 'neu-30', '--json');
  assert.equal(r2.status, 0, r2.stderr);
  const data = JSON.parse(r2.stdout);
  assert.equal(data.action, 'synced');
  assert.equal(data.branch, 'neu-30');
  assert.equal(data.commit, secondCommit);
  assert.equal(data.clean, true);
  assert.equal(readFileSync(join(ws, 'CHANGELOG.md'), 'utf8'), 'v0.2\n');
});

test('fails closed on dirty working tree unless --force-clean is passed', async () => {
  const ws = join(rootDir, 'ws-dirty');
  const r1 = await runBootstrap('--workspace', ws, '--repo', bareRepo);
  assert.equal(r1.status, 0, r1.stderr);

  writeFileSync(join(ws, 'untracked.txt'), 'temp\n', 'utf8');
  const rDirty = await runBootstrap('--workspace', ws, '--repo', bareRepo);
  assert.equal(rDirty.status, 1);
  assert.match(rDirty.stderr, /uncommitted changes or untracked files/);

  const rClean = await runBootstrap('--workspace', ws, '--repo', bareRepo, '--force-clean', '--json');
  assert.equal(rClean.status, 0, rClean.stderr);
  const data = JSON.parse(rClean.stdout);
  assert.equal(data.action, 'synced');
  assert.equal(data.clean, true);
});

test('fails closed when target directory is non-empty and not a git repo', async () => {
  const ws = join(rootDir, 'ws-nongit');
  mkdirSync(ws);
  writeFileSync(join(ws, 'notes.txt'), 'do not clobber\n', 'utf8');

  const r = await runBootstrap('--workspace', ws, '--repo', bareRepo);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /not a git repository/);
});

test('fails closed on origin URL mismatch and never echoes credentials', async () => {
  const ws = join(rootDir, 'ws-mismatch');
  const r1 = await runBootstrap('--workspace', ws, '--repo', bareRepo);
  assert.equal(r1.status, 0, r1.stderr);

  const secretUrl = 'https://alice:supersecret-token@example.com/other/repo.git';
  const r2 = await runBootstrap('--workspace', ws, '--repo', secretUrl);
  assert.equal(r2.status, 1);
  assert.match(r2.stderr, /origin remote mismatch/);
  assert.ok(!r2.stderr.includes('supersecret-token'), 'credential must not be echoed');
});

test('usage errors exit 2', async () => {
  const r = await runBootstrap('--unknown-flag');
  assert.equal(r.status, 2);
  assert.match(r.stderr, /unknown option/);
});
