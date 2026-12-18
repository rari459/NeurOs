// Fixture tests for scripts/paperclip-ready.mjs. Run: node --test test/*.test.mjs
import { test, before, after } from 'node:test';
import assert from 'node:assert/strict';
import http from 'node:http';
import { spawn } from 'node:child_process';
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';
import { composePin } from '../scripts/paperclip-ready.mjs';

const SCRIPT = fileURLToPath(new URL('../scripts/paperclip-ready.mjs', import.meta.url));
const PIN = composePin(readFileSync(new URL('../compose.yaml', import.meta.url), 'utf8'));
const OTHER = '0'.repeat(40);

const routes = {
  '/ready/api/health': [200, JSON.stringify({ status: 'ok', commit: PIN })],
  '/nocommit/api/health': [200, JSON.stringify({ status: 'ok' })],
  '/wrong/api/health': [200, JSON.stringify({ status: 'ok', commit: OTHER })],
  '/starting/api/health': [200, JSON.stringify({ status: 'starting', commit: PIN })],
  '/down/api/health': [503, JSON.stringify({ status: 'error' })],
  '/malformed/api/health': [200, '<html>not json</html>'],
};

let server;
let base;
before(async () => {
  server = http.createServer((req, res) => {
    if (req.url === '/hang/api/health') return; // never respond
    const [code, body] = routes[req.url] ?? [404, '{}'];
    res.writeHead(code, { 'content-type': 'application/json' }).end(body);
  });
  await new Promise((resolve) => server.listen(0, '127.0.0.1', resolve));
  base = `http://127.0.0.1:${server.address().port}`;
});
after(() => { server.closeAllConnections(); server.close(); });

async function run(...args) {
  return new Promise((resolve) => {
    const child = spawn(process.execPath, [SCRIPT, ...args], { stdio: ['ignore', 'pipe', 'pipe'] });
    let stdout = '';
    let stderr = '';
    child.stdout.on('data', (d) => { stdout += d; });
    child.stderr.on('data', (d) => { stderr += d; });
    child.on('close', (status) => resolve({ status, stdout, stderr }));
  });
}

test('ready with pinned commit', async () => {
  const r = await run('--base-url', `${base}/ready`);
  assert.equal(r.status, 0, r.stderr);
  assert.match(r.stdout, new RegExp(`^ready: .* status ok, commit ${PIN}`));
});

test('not ready status', async () => {
  const r = await run('--base-url', `${base}/starting`);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /not ready: status "starting"/);
});

test('HTTP failure', async () => {
  const r = await run('--base-url', `${base}/down`);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /HTTP 503/);
});

test('malformed response', async () => {
  const r = await run('--base-url', `${base}/malformed`);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /malformed health response/);
});

test('wrong revision', async () => {
  const r = await run('--base-url', `${base}/wrong`);
  assert.equal(r.status, 1);
  assert.match(r.stderr, new RegExp(`wrong revision: .* reports commit ${OTHER}, expected ${PIN}`));
});

test('explicit expected commit', async () => {
  const r = await run('--base-url', `${base}/wrong`, '--expect-commit', OTHER);
  assert.equal(r.status, 0, r.stderr);
});

test('missing commit fails unless commit check is disabled', async () => {
  const fail = await run('--base-url', `${base}/nocommit`);
  assert.equal(fail.status, 1);
  assert.match(fail.stderr, /reports no build commit/);
  const ok = await run('--base-url', `${base}/nocommit`, '--no-commit-check');
  assert.equal(ok.status, 0, ok.stderr);
  assert.match(ok.stdout, /commit check skipped/);
});

test('timeout is bounded', async () => {
  const started = Date.now();
  const r = await run('--base-url', `${base}/hang`, '--timeout-ms', '300');
  const elapsed = Date.now() - started;
  assert.equal(r.status, 1);
  assert.match(r.stderr, /timeout after 300 ms/);
  assert.ok(elapsed < 3000, `took ${elapsed} ms`);
});

test('connection refused', async () => {
  const probe = http.createServer();
  await new Promise((resolve) => probe.listen(0, '127.0.0.1', resolve));
  const port = probe.address().port;
  await new Promise((resolve) => probe.close(resolve));
  const r = await run('--base-url', `http://127.0.0.1:${port}`);
  assert.equal(r.status, 1);
  assert.match(r.stderr, /failed: ECONNREFUSED/);
});

test('usage errors exit 2', async () => {
  for (const args of [
    ['--timeout-ms', '0'],
    ['--timeout-ms', '600001'],
    ['--expect-commit', 'abc'],
    ['--base-url', 'ftp://x'],
    ['--base-url', 'http://user:pw@127.0.0.1'],
    ['--bogus'],
  ]) {
    const r = await run(...args);
    assert.equal(r.status, 2, args.join(' '));
  }
});

test('credential-bearing input is never echoed', async () => {
  const marker = 'FAKE_MARKER_7f3a';
  for (const args of [
    ['--base-url', `http://user:${marker}@localhost:bad`],
    ['--base-url', `http://user:${marker}@127.0.0.1`],
    ['--base-url', `not a url ${marker}`],
    [`--base-url=http://user:${marker}@127.0.0.1`],
    [`http://user:${marker}@127.0.0.1`],
  ]) {
    const r = await run(...args);
    assert.equal(r.status, 2, 'case ' + args.length);
    assert.ok(!r.stdout.includes(marker) && !r.stderr.includes(marker), 'marker leaked');
  }
});

test('compose pin parsing', () => {
  assert.match(PIN, /^[0-9a-f]{40}$/);
  assert.throws(() => composePin('image: postgres'), /found 0/);
});
