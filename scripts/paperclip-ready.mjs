#!/usr/bin/env node
// Read-only readiness check for the pinned Paperclip service.
// Fetches <base-url>/api/health, requires HTTP success, JSON status "ok" and,
// unless disabled, a public build commit equal to the Compose image pin.
// Exit codes: 0 ready, 1 not ready, 2 usage or configuration error.
import { readFileSync } from 'node:fs';
import { fileURLToPath } from 'node:url';

export const DEFAULT_BASE_URL = `http://127.0.0.1:${process.env.NEUROS_PAPERCLIP_PORT || '33101'}`;
export const DEFAULT_TIMEOUT_MS = 5000;
export const MAX_TIMEOUT_MS = 60000;
const COMPOSE_PATH = fileURLToPath(new URL('../compose.yaml', import.meta.url));
const PIN_PATTERN = /ghcr\.io\/paperclipai\/paperclip:sha-([0-9a-f]{40})\b/g;
const SHA_PATTERN = /^[0-9a-f]{40}$/;

const USAGE = `Usage: node scripts/paperclip-ready.mjs [options]

  --base-url <url>      Paperclip origin (default ${DEFAULT_BASE_URL})
  --timeout-ms <n>      Whole-request timeout, 1-${MAX_TIMEOUT_MS} (default ${DEFAULT_TIMEOUT_MS})
  --expect-commit <sha> Expected 40-hex build commit (default: compose.yaml pin)
  --no-commit-check     Check readiness only, e.g. a host startup without a commit
  -h, --help            Show this help`;

class UsageError extends Error {}

export function composePin(text) {
  const pins = new Set([...text.matchAll(PIN_PATTERN)].map((m) => m[1]));
  if (pins.size !== 1) {
    throw new UsageError(`expected exactly one pinned Paperclip image commit in compose.yaml, found ${pins.size}`);
  }
  return [...pins][0];
}

export function parseArgs(argv) {
  const opts = { baseUrl: DEFAULT_BASE_URL, timeoutMs: DEFAULT_TIMEOUT_MS, expectCommit: undefined, commitCheck: true, help: false };
  for (let i = 0; i < argv.length; i++) {
    const arg = argv[i];
    const value = () => {
      if (i + 1 >= argv.length) throw new UsageError(`${arg} requires a value`);
      return argv[++i];
    };
    switch (arg) {
      case '--base-url': opts.baseUrl = value(); break;
      case '--timeout-ms': {
        const raw = value();
        const n = Number(raw);
        if (!/^\d+$/.test(raw) || n < 1 || n > MAX_TIMEOUT_MS) {
          throw new UsageError(`--timeout-ms must be an integer from 1 to ${MAX_TIMEOUT_MS}`);
        }
        opts.timeoutMs = n;
        break;
      }
      case '--expect-commit': opts.expectCommit = value().toLowerCase(); break;
      case '--no-commit-check': opts.commitCheck = false; break;
      case '-h': case '--help': opts.help = true; break;
      // Echo only the option name: a value (e.g. --base-url=<url>) may hold secrets.
      default: throw new UsageError(arg.startsWith('-') ? `unknown option: ${arg.split('=')[0]}` : 'unexpected positional argument');
    }
  }
  let url;
  try {
    url = new URL(opts.baseUrl);
  } catch {
    // Never echo the raw input: an unparseable URL may still carry credentials.
    throw new UsageError('invalid --base-url: not a valid absolute URL');
  }
  if (url.protocol !== 'http:' && url.protocol !== 'https:') throw new UsageError('--base-url must use http or https');
  if (url.username || url.password) throw new UsageError('--base-url must not contain credentials');
  opts.baseUrl = url;
  if (opts.expectCommit !== undefined && !SHA_PATTERN.test(opts.expectCommit)) {
    throw new UsageError('--expect-commit must be a full 40-character hex commit');
  }
  if (!opts.commitCheck && opts.expectCommit !== undefined) {
    throw new UsageError('--expect-commit and --no-commit-check are mutually exclusive');
  }
  return opts;
}

// Returns { ok, message }. Never throws for service-side failures.
export async function checkReady({ baseUrl, timeoutMs, expectCommit }) {
  const healthUrl = new URL('api/health', baseUrl.href.endsWith('/') ? baseUrl : new URL(`${baseUrl.href}/`));
  const signal = AbortSignal.timeout(timeoutMs);
  let res;
  let body;
  try {
    res = await fetch(healthUrl, { signal, redirect: 'error', headers: { accept: 'application/json' } });
    body = await res.text();
  } catch (err) {
    if (signal.aborted) return { ok: false, message: `timeout after ${timeoutMs} ms waiting for ${healthUrl}` };
    const cause = err?.cause?.code || err?.cause?.message || err?.message || String(err);
    return { ok: false, message: `request to ${healthUrl} failed: ${cause}` };
  }
  if (!res.ok) return { ok: false, message: `HTTP ${res.status} from ${healthUrl}` };
  let health;
  try {
    health = JSON.parse(body);
  } catch {
    return { ok: false, message: `malformed health response from ${healthUrl}: not JSON` };
  }
  if (health === null || typeof health !== 'object' || Array.isArray(health)) {
    return { ok: false, message: `malformed health response from ${healthUrl}: not a JSON object` };
  }
  if (health.status !== 'ok') {
    return { ok: false, message: `not ready: status ${JSON.stringify(health.status ?? null)} from ${healthUrl}` };
  }
  if (expectCommit === undefined) {
    return { ok: true, message: `ready: ${healthUrl} status ok (commit check skipped)` };
  }
  if (typeof health.commit !== 'string' || health.commit === '') {
    return { ok: false, message: `health at ${healthUrl} reports no build commit; expected ${expectCommit}` };
  }
  if (health.commit.toLowerCase() !== expectCommit) {
    return { ok: false, message: `wrong revision: ${healthUrl} reports commit ${health.commit}, expected ${expectCommit}` };
  }
  return { ok: true, message: `ready: ${healthUrl} status ok, commit ${health.commit}` };
}

export async function main(argv, { composeText } = {}) {
  let opts;
  try {
    opts = parseArgs(argv);
    if (opts.help) {
      console.log(USAGE);
      return 0;
    }
    if (opts.commitCheck && opts.expectCommit === undefined) {
      opts.expectCommit = composePin(composeText ?? readFileSync(COMPOSE_PATH, 'utf8'));
    }
  } catch (err) {
    if (!(err instanceof UsageError) && err?.code !== 'ENOENT') throw err;
    console.error(`paperclip-ready: ${err.message}`);
    if (err instanceof UsageError) console.error(USAGE);
    return 2;
  }
  const result = await checkReady(opts);
  (result.ok ? console.log : console.error)(result.message);
  return result.ok ? 0 : 1;
}

if (process.argv[1] && fileURLToPath(import.meta.url) === process.argv[1]) {
  process.exitCode = await main(process.argv.slice(2));
}
