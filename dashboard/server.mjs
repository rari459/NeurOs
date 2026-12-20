import http from "node:http";
import fs from "node:fs";
import path from "node:path";
import { execFile } from "node:child_process";
import { fileURLToPath } from "node:url";
import {
  loadLifecycle,
  recordTier1Rescue,
  setTier2Mode,
  runTier2Watchdog,
} from "./tier2-healer.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const PORT = Number(process.env.DASHBOARD_PORT || 33105);
const HOST = process.env.DASHBOARD_HOST || "127.0.0.1";
const DASHBOARD_PASSWORD = process.env.DASHBOARD_PASSWORD || "";
const DB_CONTAINER = process.env.NEUROS_DB_CONTAINER || "neuros-db-1";
const PAPERCLIP_URL = process.env.PAPERCLIP_URL || "http://127.0.0.1:33101";
// Board API key for Paperclip's authenticated HTTP API. Wakes must go through
// POST /api/agents/:id/wakeup; direct agent_wakeup_requests inserts are never dispatched.
function resolveBoardApiKey() {
  const fromEnv = process.env.PAPERCLIP_BOARD_API_KEY || process.env.PAPERCLIP_API_KEY;
  if (fromEnv && fromEnv.trim()) return fromEnv.trim();
  const tokenFile =
    process.env.PAPERCLIP_BOARD_TOKEN_FILE ||
    (process.env.LOCALAPPDATA ? path.join(process.env.LOCALAPPDATA, "NeurOs", "board-api-token.txt") : "");
  if (tokenFile && fs.existsSync(tokenFile)) {
    try {
      return fs.readFileSync(tokenFile, "utf8").trim();
    } catch {
      return "";
    }
  }
  return "";
}
const PAPERCLIP_API_KEY = resolveBoardApiKey();

const VALID_STATUSES = new Set([
  "backlog",
  "todo",
  "in_progress",
  "in_review",
  "blocked",
  "done",
  "cancelled",
]);
const VALID_PRIORITIES = new Set(["urgent", "high", "medium", "low"]);
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function runSqlJson(sql) {
  return new Promise((resolve, reject) => {
    const child = execFile(
      "docker",
      [
        "exec",
        "-i",
        DB_CONTAINER,
        "psql",
        "-U",
        "paperclip",
        "-d",
        "paperclip",
        "-q",
        "-t",
        "-A",
        "-v",
        "ON_ERROR_STOP=1",
      ],
      { maxBuffer: 10 * 1024 * 1024 },
      (err, stdout, stderr) => {
        if (err) {
          return reject(new Error(stderr?.trim() || err.message));
        }
        const trimmed = stdout.trim();
        if (!trimmed) return resolve(null);
        try {
          resolve(JSON.parse(trimmed));
        } catch (parseErr) {
          reject(new Error(`Failed to parse SQL JSON: ${parseErr.message}\n${trimmed.slice(0, 400)}`));
        }
      }
    );
    // If docker exits early, fail this request instead of crashing the server on EPIPE.
    child.stdin.on("error", () => {});
    child.stdin.write(sql);
    child.stdin.end();
  });
}

function sqlLiteral(value) {
  if (value === null || value === undefined) return "NULL";
  return `'${String(value).replace(/'/g, "''")}'`;
}

async function fetchPaperclipHealth() {
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 2500);
  try {
    const res = await fetch(`${PAPERCLIP_URL}/api/health`, { signal: controller.signal });
    if (!res.ok) return { ok: false, status: res.status };
    const data = await res.json();
    return { ok: true, ...data };
  } catch (err) {
    return { ok: false, error: err.message };
  } finally {
    clearTimeout(timer);
  }
}

async function getState() {
  const sql = `
    SELECT json_build_object(
      'company', (
        SELECT row_to_json(c) FROM (
          SELECT id, name, issue_prefix, issue_counter FROM companies LIMIT 1
        ) c
      ),
      'projects', COALESCE((
        SELECT json_agg(p ORDER BY p.name) FROM (
          SELECT id, name, description, status FROM projects WHERE archived_at IS NULL
        ) p
      ), '[]'::json),
      'pool', (
        SELECT row_to_json(pl) FROM (
          SELECT id, plugin_key, config, revision, updated_at
          FROM ai_connection_pools
          ORDER BY updated_at DESC
          LIMIT 1
        ) pl
      ),
      'routerPlugin', (
        SELECT row_to_json(rp) FROM (
          SELECT id, plugin_key, version, status, package_path, updated_at
          FROM plugins
          WHERE plugin_key = 'paperclipai.plugin-ai-connection-router'
          LIMIT 1
        ) rp
      ),
      'agents', COALESCE((
        SELECT json_agg(a ORDER BY a.name) FROM (
          SELECT
            id,
            name,
            status,
            adapter_type,
            adapter_config->>'model' AS model,
            adapter_config->>'provider' AS provider,
            adapter_config->>'acpxAgent' AS acpx_agent,
            COALESCE((adapter_config->>'timeoutSec')::int, 300) AS timeout_sec,
            updated_at
          FROM agents
          WHERE status <> 'terminated'
        ) a
      ), '[]'::json),
      'issues', COALESCE((
        SELECT json_agg(i ORDER BY i.issue_number DESC) FROM (
          SELECT
            iss.id,
            iss.identifier,
            iss.issue_number,
            iss.title,
            iss.description,
            iss.status,
            iss.priority,
            iss.project_id,
            pr.name AS project_name,
            iss.assignee_agent_id,
            ag.name AS assignee_name,
            iss.created_at,
            iss.updated_at,
            (
              SELECT json_build_object(
                'body', left(c.body, 280),
                'created_at', c.created_at
              )
              FROM issue_comments c
              WHERE c.issue_id = iss.id
              ORDER BY c.created_at DESC
              LIMIT 1
            ) AS latest_comment,
            (
              SELECT json_build_object(
                'id', r.id,
                'status', r.status,
                'agent_name', ra.name,
                'started_at', r.started_at,
                'finished_at', r.finished_at,
                'provider', r.context_snapshot->'aiConnection'->>'provider',
                'error', left(coalesce(r.error, ''), 200),
                'scheduled_retry_at', (
                  SELECT w.payload->>'scheduledRetryAt'
                  FROM agent_wakeup_requests w
                  WHERE w.run_id = r.id
                  ORDER BY w.created_at DESC
                  LIMIT 1
                )
              )
              FROM heartbeat_runs r
              LEFT JOIN agents ra ON ra.id = r.agent_id
              WHERE r.context_snapshot->>'issueId' = iss.id::text
              ORDER BY r.created_at DESC
              LIMIT 1
            ) AS latest_run
          FROM issues iss
          LEFT JOIN projects pr ON pr.id = iss.project_id
          LEFT JOIN agents ag ON ag.id = iss.assignee_agent_id
        ) i
      ), '[]'::json),
      'runs', COALESCE((
        SELECT json_agg(r ORDER BY r.created_at DESC) FROM (
          SELECT
            hr.id,
            hr.status,
            hr.invocation_source,
            hr.created_at,
            hr.started_at,
            hr.finished_at,
            left(coalesce(hr.error, ''), 240) AS error,
            ag.name AS agent_name,
            iss.identifier AS issue_identifier,
            (
              SELECT w.payload->>'scheduledRetryAt'
              FROM agent_wakeup_requests w
              WHERE w.run_id = hr.id
              ORDER BY w.created_at DESC
              LIMIT 1
            ) AS scheduled_retry_at
          FROM heartbeat_runs hr
          LEFT JOIN agents ag ON ag.id = hr.agent_id
          LEFT JOIN issues iss ON iss.id::text = hr.context_snapshot->>'issueId'
          ORDER BY hr.created_at DESC
          LIMIT 30
        ) r
      ), '[]'::json)
    )::text;
  `;

  const [dbState, health] = await Promise.all([runSqlJson(sql), fetchPaperclipHealth()]);
  return {
    ...dbState,
    health,
    paperclipUrl: PAPERCLIP_URL,
    healerLifecycle: loadLifecycle(),
    fetchedAt: new Date().toISOString(),
  };
}

function readBody(req) {
  return new Promise((resolve, reject) => {
    let raw = "";
    req.on("data", (chunk) => {
      raw += chunk;
      if (raw.length > 256 * 1024) {
        reject(new Error("Request body too large"));
        req.destroy();
      }
    });
    req.on("end", () => {
      if (!raw) return resolve({});
      try {
        resolve(JSON.parse(raw));
      } catch {
        reject(new Error("Invalid JSON body"));
      }
    });
    req.on("error", reject);
  });
}

function sendJson(res, status, data) {
  const payload = JSON.stringify(data);
  res.writeHead(status, {
    "Content-Type": "application/json; charset=utf-8",
    "Cache-Control": "no-store",
  });
  res.end(payload);
}

function checkBasicAuth(req, res) {
  if (!DASHBOARD_PASSWORD) return true;
  const header = req.headers.authorization || "";
  if (header.startsWith("Basic ")) {
    const decoded = Buffer.from(header.slice(6), "base64").toString("utf8");
    const sep = decoded.indexOf(":");
    const pass = sep >= 0 ? decoded.slice(sep + 1) : decoded;
    if (pass === DASHBOARD_PASSWORD) return true;
  }
  res.writeHead(401, {
    "WWW-Authenticate": 'Basic realm="NeurOs Dashboard"',
    "Content-Type": "text/plain; charset=utf-8",
  });
  res.end("Authentication required");
  return false;
}

const server = http.createServer(async (req, res) => {
  try {
    if (!checkBasicAuth(req, res)) return;
    const url = new URL(req.url, `http://${HOST}:${PORT}`);
    const pathname = url.pathname;

    if (req.method === "GET" && (pathname === "/" || pathname === "/index.html")) {
      const html = fs.readFileSync(path.join(__dirname, "index.html"), "utf8");
      res.writeHead(200, { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" });
      res.end(html);
      return;
    }

    if (req.method === "GET" && pathname === "/api/state") {
      const state = await getState();
      return sendJson(res, 200, state);
    }

    if (req.method === "POST" && pathname === "/api/projects") {
      const body = await readBody(req);
      const name = String(body.name || "").trim();
      if (!name) return sendJson(res, 400, { error: "Project name is required" });
      if (name.length > 100) return sendJson(res, 400, { error: "Project name is too long" });
      const description = body.description ? String(body.description).trim() : null;
      const sql = `
        WITH comp AS (
          SELECT id FROM companies LIMIT 1
        ),
        inserted AS (
          INSERT INTO projects (company_id, name, description, status, visibility)
          SELECT comp.id, ${sqlLiteral(name)}, ${sqlLiteral(description)}, 'in_progress', 'open'
          FROM comp
          RETURNING id, name, description, status
        )
        SELECT row_to_json(inserted)::text FROM inserted;
      `;
      const project = await runSqlJson(sql);
      return sendJson(res, 201, { project });
    }

    if (req.method === "POST" && pathname === "/api/issues") {
      const body = await readBody(req);
      const title = String(body.title || "").trim();
      if (!title) return sendJson(res, 400, { error: "Title is required" });
      const description = body.description ? String(body.description) : "";
      const status = VALID_STATUSES.has(body.status) ? body.status : "todo";
      const priority = VALID_PRIORITIES.has(body.priority) ? body.priority : "medium";
      const projectId = body.projectId && UUID_RE.test(body.projectId) ? body.projectId : null;
      const assigneeAgentId = body.assigneeAgentId && UUID_RE.test(body.assigneeAgentId) ? body.assigneeAgentId : null;

      const sql = `
        WITH comp AS (
          UPDATE companies
          SET issue_counter = issue_counter + 1, updated_at = now()
          WHERE id = (SELECT id FROM companies LIMIT 1)
          RETURNING id, issue_prefix, issue_counter
        ),
        inserted AS (
          INSERT INTO issues (company_id, project_id, issue_number, identifier, title, description, status, priority, assignee_agent_id)
          SELECT
            comp.id,
            ${projectId ? `${sqlLiteral(projectId)}::uuid` : "NULL"},
            comp.issue_counter,
            comp.issue_prefix || '-' || comp.issue_counter,
            ${sqlLiteral(title)},
            ${sqlLiteral(description)},
            ${sqlLiteral(status)},
            ${sqlLiteral(priority)},
            ${assigneeAgentId ? `${sqlLiteral(assigneeAgentId)}::uuid` : "NULL"}
          FROM comp
          RETURNING id, identifier, title, status, priority, assignee_agent_id
        )
        SELECT row_to_json(inserted)::text FROM inserted;
      `;
      const created = await runSqlJson(sql);
      return sendJson(res, 201, { issue: created });
    }

    const patchIssueMatch = pathname.match(/^\/api\/issues\/([0-9a-f-]+)$/i);
    if (req.method === "PATCH" && patchIssueMatch) {
      const issueId = patchIssueMatch[1];
      if (!UUID_RE.test(issueId)) return sendJson(res, 400, { error: "Invalid issue ID" });
      const body = await readBody(req);
      const sets = [];
      if (body.status !== undefined) {
        if (!VALID_STATUSES.has(body.status)) return sendJson(res, 400, { error: "Invalid status" });
        sets.push(`status = ${sqlLiteral(body.status)}`);
      }
      if (body.priority !== undefined) {
        if (!VALID_PRIORITIES.has(body.priority)) return sendJson(res, 400, { error: "Invalid priority" });
        sets.push(`priority = ${sqlLiteral(body.priority)}`);
      }
      if (body.assigneeAgentId !== undefined) {
        if (body.assigneeAgentId === null || body.assigneeAgentId === "") {
          sets.push(`assignee_agent_id = NULL`);
        } else if (UUID_RE.test(body.assigneeAgentId)) {
          sets.push(`assignee_agent_id = ${sqlLiteral(body.assigneeAgentId)}::uuid`);
        } else {
          return sendJson(res, 400, { error: "Invalid assigneeAgentId" });
        }
      }
      if (body.projectId !== undefined) {
        if (body.projectId === null || body.projectId === "") {
          sets.push(`project_id = NULL`);
        } else if (UUID_RE.test(body.projectId)) {
          sets.push(`project_id = ${sqlLiteral(body.projectId)}::uuid`);
        } else {
          return sendJson(res, 400, { error: "Invalid projectId" });
        }
      }
      if (sets.length === 0) return sendJson(res, 400, { error: "No valid fields to update" });
      sets.push(`updated_at = now()`);

      const sql = `
        WITH updated AS (
          UPDATE issues
          SET ${sets.join(", ")}
          WHERE id = ${sqlLiteral(issueId)}::uuid
          RETURNING id, identifier, status, priority, assignee_agent_id, updated_at
        )
        SELECT row_to_json(updated)::text FROM updated;
      `;
      const updated = await runSqlJson(sql);
      if (!updated) return sendJson(res, 404, { error: "Issue not found" });
      return sendJson(res, 200, { issue: updated });
    }

    const wakeIssueMatch = pathname.match(/^\/api\/issues\/([0-9a-f-]+)\/wake$/i);
    if (req.method === "POST" && wakeIssueMatch) {
      const issueId = wakeIssueMatch[1];
      if (!UUID_RE.test(issueId)) return sendJson(res, 400, { error: "Invalid issue ID" });
      const target = await runSqlJson(`
        SELECT row_to_json(t)::text FROM (
          SELECT id, identifier, assignee_agent_id FROM issues WHERE id = ${sqlLiteral(issueId)}::uuid
        ) t;
      `);
      if (!target) return sendJson(res, 404, { error: "Issue not found" });
      if (!target.assignee_agent_id) return sendJson(res, 400, { error: "Issue has no assigned agent to wake" });
      const apiKey = resolveBoardApiKey();
      if (!apiKey) {
        return sendJson(res, 503, { error: "PAPERCLIP_BOARD_API_KEY is not configured; cannot call Paperclip wakeup API" });
      }
      const controller = new AbortController();
      const timer = setTimeout(() => controller.abort(), 10000);
      let wakeRes;
      try {
        wakeRes = await fetch(`${PAPERCLIP_URL}/api/agents/${target.assignee_agent_id}/wakeup`, {
          method: "POST",
          signal: controller.signal,
          headers: { "content-type": "application/json", authorization: `Bearer ${apiKey}` },
          body: JSON.stringify({
            source: "on_demand",
            triggerDetail: "manual",
            reason: "manual_dashboard_wake",
            payload: { issueId: target.id, taskId: target.id, taskKey: target.id },
          }),
        });
      } finally {
        clearTimeout(timer);
      }
      const text = await wakeRes.text();
      let wakeup;
      try { wakeup = text ? JSON.parse(text) : null; } catch { wakeup = { raw: text.slice(0, 400) }; }
      if (!wakeRes.ok) {
        return sendJson(res, wakeRes.status, { error: wakeup?.error || `Paperclip wakeup failed (${wakeRes.status})` });
      }
      return sendJson(res, wakeRes.status === 202 ? 202 : 201, { wakeup });
    }

    if (req.method === "POST" && pathname === "/api/pool/toggle") {
      const sql = `
        WITH updated AS (
          UPDATE ai_connection_pools
          SET
            config = jsonb_set(config, '{enabled}', to_jsonb(NOT COALESCE((config->>'enabled')::boolean, false))),
            revision = revision + 1,
            updated_at = now()
          WHERE id = (SELECT id FROM ai_connection_pools ORDER BY updated_at DESC LIMIT 1)
          RETURNING id, revision, config->>'enabled' AS enabled
        )
        SELECT row_to_json(updated)::text FROM updated;
      `;
      const pool = await runSqlJson(sql);
      return sendJson(res, 200, { pool });
    }

    const agentStatusMatch = pathname.match(/^\/api\/agents\/([0-9a-f-]+)\/status$/i);
    if (req.method === "POST" && agentStatusMatch) {
      const agentId = agentStatusMatch[1];
      if (!UUID_RE.test(agentId)) return sendJson(res, 400, { error: "Invalid agent ID" });
      const body = await readBody(req);
      const nextStatus = body.status === "paused" ? "paused" : "idle";
      const sql = `
        WITH updated AS (
          UPDATE agents
          SET status = ${sqlLiteral(nextStatus)}, updated_at = now()
          WHERE id = ${sqlLiteral(agentId)}::uuid
          RETURNING id, name, status, updated_at
        )
        SELECT row_to_json(updated)::text FROM updated;
      `;
      const agent = await runSqlJson(sql);
      if (!agent) return sendJson(res, 404, { error: "Agent not found" });
      return sendJson(res, 200, { agent });
    }

    if (req.method === "GET" && pathname === "/api/healer") {
      return sendJson(res, 200, { ...healerState, lifecycle: loadLifecycle() });
    }

    if (req.method === "POST" && pathname === "/api/healer/tier2-mode") {
      const body = await readBody(req);
      const mode = String(body.mode || "").trim();
      if (!["active", "dormant", "deprecated"].includes(mode)) {
        return sendJson(res, 400, { error: "mode must be 'active', 'dormant', or 'deprecated'" });
      }
      const lifecycle = setTier2Mode(mode);
      recordHeal("tier2:mode", `Tier 2 mode manually set to ${mode}`);
      return sendJson(res, 200, { lifecycle });
    }

    const agentTimeoutMatch = pathname.match(/^\/api\/agents\/([0-9a-f-]{36})\/timeout$/i);
    if (req.method === "POST" && agentTimeoutMatch) {
      const agentId = agentTimeoutMatch[1];
      const body = await readBody(req);
      const timeoutSec = Math.max(120, Math.min(900, Math.round(Number(body.timeoutSec || 300))));
      const sql = `
        UPDATE agents
        SET adapter_config = jsonb_set(COALESCE(adapter_config, '{}'::jsonb), '{timeoutSec}', to_jsonb(${timeoutSec}::int), true),
            updated_at = now()
        WHERE id = ${sqlLiteral(agentId)}::uuid
        RETURNING id, name, (adapter_config->>'timeoutSec')::int AS timeout_sec;
      `;
      const agent = await runSqlJson(`WITH updated AS (${sql.replace(/;\s*$/, "")}) SELECT row_to_json(updated)::text FROM updated;`);
      if (!agent) return sendJson(res, 404, { error: "Agent not found" });
      recordHeal(`timeout:${agentId}`, `Set ${agent.name} timeoutSec -> ${timeoutSec}s (manual API)`);
      return sendJson(res, 200, { agent });
    }

    sendJson(res, 404, { error: "Not found" });
  } catch (err) {
    console.error("[dashboard error]", err);
    sendJson(res, 500, { error: err.message || "Internal server error" });
  }
});

// ---------------------------------------------------------------------------
// 0-Token Deterministic Auto-Healer (runs every 60s, bounded per-issue cap)
// ---------------------------------------------------------------------------
const AUTO_HEAL_INTERVAL_MS = Number(process.env.AUTO_HEAL_INTERVAL_MS || 60_000);
const AUTO_HEAL_ENABLED = process.env.AUTO_HEAL_DISABLED !== "1";
const healHistory = new Map(); // issueId -> array of epoch ms timestamps
const healerState = {
  enabled: AUTO_HEAL_ENABLED,
  intervalMs: AUTO_HEAL_INTERVAL_MS,
  lastRunAt: null,
  lastError: null,
  recentActions: [],
};

function canHeal(issueId, maxPerHour = 3) {
  const cutoff = Date.now() - 3600_000;
  const times = (healHistory.get(issueId) || []).filter((t) => t > cutoff);
  healHistory.set(issueId, times);
  return times.length < maxPerHour;
}

function recordHeal(issueId, action) {
  const times = healHistory.get(issueId) || [];
  times.push(Date.now());
  healHistory.set(issueId, times);
  const entry = { at: new Date().toISOString(), issueId, action };
  healerState.recentActions.unshift(entry);
  if (healerState.recentActions.length > 30) healerState.recentActions.length = 30;
  if (!String(issueId).startsWith("tier2:")) {
    recordTier1Rescue();
  }
  console.log(`[auto-healer] ${action}`);
}

async function wakeAgentForIssue(agentId, issueId, reason) {
  const apiKey = resolveBoardApiKey();
  if (!apiKey) return { ok: false, error: "no_api_key" };
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const res = await fetch(`${PAPERCLIP_URL}/api/agents/${agentId}/wakeup`, {
      method: "POST",
      signal: controller.signal,
      headers: { "content-type": "application/json", authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({
        source: "on_demand",
        triggerDetail: "system",
        reason,
        payload: { issueId, taskId: issueId, taskKey: issueId },
      }),
    });
    const text = await res.text();
    let body = null;
    try { body = text ? JSON.parse(text) : null; } catch {}
    const skipped = body?.status === "skipped";
    return { ok: res.ok && !skipped, status: res.status, skipped, reason: body?.reason || null, body };
  } catch (err) {
    return { ok: false, error: err.message };
  } finally {
    clearTimeout(timer);
  }
}

async function postBoardResumeComment(issueId, message) {
  const apiKey = resolveBoardApiKey();
  if (!apiKey) return { ok: false, error: "no_api_key" };
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 8000);
  try {
    const res = await fetch(`${PAPERCLIP_URL}/api/issues/${issueId}/comments`, {
      method: "POST",
      signal: controller.signal,
      headers: { "content-type": "application/json", authorization: `Bearer ${apiKey}` },
      body: JSON.stringify({ body: message }),
    });
    return { ok: res.ok, status: res.status };
  } catch (err) {
    return { ok: false, error: err.message };
  } finally {
    clearTimeout(timer);
  }
}

async function clearTaskExecutionLock(issueId, agentId, nextStatus = "todo", forceStatus = false) {
  await runSqlJson(`
    BEGIN;
    DELETE FROM ai_connection_task_pins WHERE task_key = ${sqlLiteral(issueId)};
    DELETE FROM agent_task_sessions WHERE task_key = ${sqlLiteral(issueId)};
    UPDATE heartbeat_runs
      SET status = 'cancelled', error = 'Structural auto-healer cleared stale retry to rotate provider', updated_at = now()
      WHERE context_snapshot->>'issueId' = ${sqlLiteral(issueId)} AND status IN ('scheduled_retry', 'queued');
    UPDATE agents SET status = 'idle', error_reason = NULL, updated_at = now()
      WHERE id = ${sqlLiteral(agentId)}::uuid AND status = 'error';
    UPDATE issues
      SET execution_run_id = NULL,
          checkout_run_id = NULL,
          execution_locked_at = NULL,
          status = CASE WHEN ${forceStatus ? "TRUE" : "status = 'blocked'"} THEN ${sqlLiteral(nextStatus)} ELSE status END,
          updated_at = now()
      WHERE id = ${sqlLiteral(issueId)}::uuid;
    COMMIT;
    SELECT 'true'::text;
  `);
}

const DEFAULT_AGENT_TIMEOUT_SEC = Number(process.env.DEFAULT_AGENT_TIMEOUT_SEC || 300);
const AGENT_DEFAULT_TIMEOUTS = {
  "NeurOs Lead": 600,
  "NeurOs Implementer": 300,
  "NeurOs Reviewer": 300,
};
const MIN_DYNAMIC_TIMEOUT_SEC = 300;
const MAX_DYNAMIC_TIMEOUT_SEC = 900;
const DYNAMIC_TIMEOUT_TTL_MIN = 30;
const appliedTimeoutDirectives = new Set(); // comment IDs already applied
let activeTimeoutOverride = null; // { commentId, issueId, identifier, agentId, agentName, timeoutSec, revertToSec, setBy, appliedAt }

function defaultTimeoutForAgent(agentName) {
  return AGENT_DEFAULT_TIMEOUTS[agentName] || DEFAULT_AGENT_TIMEOUT_SEC;
}

async function setAgentTimeoutSec(agentId, timeoutSec) {
  const clamped = Math.max(MIN_DYNAMIC_TIMEOUT_SEC, Math.min(MAX_DYNAMIC_TIMEOUT_SEC, Math.round(timeoutSec)));
  await runSqlJson(`
    UPDATE agents
    SET adapter_config = jsonb_set(COALESCE(adapter_config, '{}'::jsonb), '{timeoutSec}', to_jsonb(${clamped}::int), true),
        updated_at = now()
    WHERE id = ${sqlLiteral(agentId)}::uuid;
    SELECT 'true'::text;
  `);
  return clamped;
}

// Allow NeurOs Lead or NeurOs Reviewer to temporarily adjust timeoutSec for an
// atomic build/test-heavy issue via `[NEUROS_TIMEOUT:480]` (300-900s) in a comment.
// Automatically reverts to DEFAULT_AGENT_TIMEOUT_SEC once the issue leaves active work or TTL expires.
async function syncDynamicTimeouts() {
  const directives = await runSqlJson(`
    SELECT COALESCE(json_agg(d), '[]'::json)::text FROM (
      SELECT
        c.id AS comment_id,
        c.issue_id,
        i.identifier,
        i.status AS issue_status,
        i.assignee_agent_id,
        target.name AS target_agent_name,
        author.name AS author_name,
        (regexp_match(c.body, '\\[NEUROS_TIMEOUT:([0-9]{3,4})\\]'))[1]::int AS requested_sec,
        c.created_at
      FROM issue_comments c
      JOIN issues i ON i.id = c.issue_id
      JOIN agents author ON author.id = c.author_agent_id
      LEFT JOIN agents target ON target.id = i.assignee_agent_id
      WHERE author.name IN ('NeurOs Lead', 'NeurOs Reviewer')
        AND i.status IN ('todo', 'in_progress')
        AND c.body ~ '\\[NEUROS_TIMEOUT:[0-9]{3,4}\\]'
        AND c.created_at > now() - interval '${DYNAMIC_TIMEOUT_TTL_MIN} minutes'
      ORDER BY c.created_at DESC
      LIMIT 5
    ) d;
  `);

  const latest = Array.isArray(directives) && directives.length ? directives[0] : null;
  if (latest && latest.assignee_agent_id && !appliedTimeoutDirectives.has(latest.comment_id)) {
    const applied = await setAgentTimeoutSec(latest.assignee_agent_id, latest.requested_sec);
    appliedTimeoutDirectives.add(latest.comment_id);
    const targetName = latest.target_agent_name || "worker";
    const revertToSec = defaultTimeoutForAgent(targetName);
    activeTimeoutOverride = {
      commentId: latest.comment_id,
      issueId: latest.issue_id,
      identifier: latest.identifier,
      agentId: latest.assignee_agent_id,
      agentName: targetName,
      timeoutSec: applied,
      revertToSec,
      setBy: latest.author_name,
      appliedAt: Date.now(),
    };
    recordHeal(
      `timeout:${latest.issue_id}`,
      `${latest.author_name} set temporary timeoutSec=${applied}s on ${activeTimeoutOverride.agentName} for ${latest.identifier} (auto-reverts to ${revertToSec}s)`
    );
    return;
  }

  // Auto-revert active override when its issue finishes or TTL expires
  if (activeTimeoutOverride) {
    const expired = Date.now() - activeTimeoutOverride.appliedAt > DYNAMIC_TIMEOUT_TTL_MIN * 60_000;
    const statusRow = await runSqlJson(`
      SELECT row_to_json(i)::text FROM (
        SELECT status FROM issues WHERE id = ${sqlLiteral(activeTimeoutOverride.issueId)}::uuid
      ) i;
    `);
    const finished = !statusRow || !["todo", "in_progress", "in_review"].includes(statusRow.status);
    if (expired || finished) {
      const revertSec = activeTimeoutOverride.revertToSec || defaultTimeoutForAgent(activeTimeoutOverride.agentName);
      await setAgentTimeoutSec(activeTimeoutOverride.agentId, revertSec);
      recordHeal(
        `timeout:reset:${activeTimeoutOverride.issueId}`,
        `Reverted ${activeTimeoutOverride.agentName} timeoutSec -> ${revertSec}s (${expired ? "TTL expired" : `${activeTimeoutOverride.identifier} now ${statusRow?.status || "closed"}`})`
      );
      activeTimeoutOverride = null;
    }
  }

  // Tier 1 auto-bump fallback: if NeurOs Lead or NeurOs Reviewer hits 2+ consecutive
  // failures (e.g. killed mid-turn by timeout before it could post a comment),
  // automatically bump its timeoutSec by +180s (capped at 900s) and resume.
  const thrashingMeta = await runSqlJson(`
    SELECT COALESCE(json_agg(m), '[]'::json)::text FROM (
      SELECT
        i.id AS issue_id,
        i.identifier,
        i.status AS issue_status,
        i.assignee_agent_id AS agent_id,
        a.name AS agent_name,
        COALESCE((a.adapter_config->>'timeoutSec')::int, 300) AS current_timeout_sec
      FROM issues i
      JOIN agents a ON a.id = i.assignee_agent_id
      WHERE i.status IN ('todo', 'in_progress', 'in_review')
        AND a.name IN ('NeurOs Lead', 'NeurOs Reviewer')
        AND a.status <> 'terminated'
        AND COALESCE((a.adapter_config->>'timeoutSec')::int, 300) < ${MAX_DYNAMIC_TIMEOUT_SEC}
        AND NOT EXISTS (
          SELECT 1 FROM heartbeat_runs r
          WHERE r.context_snapshot->>'issueId' = i.id::text
            AND r.status IN ('running', 'queued')
        )
        AND (
          SELECT count(*) FROM (
            SELECT r.status
            FROM heartbeat_runs r
            WHERE r.context_snapshot->>'issueId' = i.id::text
              AND r.status IN ('succeeded', 'failed', 'timed_out')
              AND r.created_at > now() - interval '30 minutes'
            ORDER BY r.created_at DESC
            LIMIT 2
          ) recent
          WHERE recent.status IN ('failed', 'timed_out')
        ) >= 2
    ) m;
  `);

  for (const item of thrashingMeta || []) {
    if (!canHeal(`autobump:${item.issue_id}`, 2)) continue;
    const nextSec = Math.min(MAX_DYNAMIC_TIMEOUT_SEC, Number(item.current_timeout_sec || defaultTimeoutForAgent(item.agent_name)) + 180);
    const applied = await setAgentTimeoutSec(item.agent_id, nextSec);
    const revertToSec = defaultTimeoutForAgent(item.agent_name);
    activeTimeoutOverride = {
      commentId: `autobump:${item.issue_id}:${Date.now()}`,
      issueId: item.issue_id,
      identifier: item.identifier,
      agentId: item.agent_id,
      agentName: item.agent_name,
      timeoutSec: applied,
      revertToSec,
      setBy: "Tier 1 auto-bump",
      appliedAt: Date.now(),
    };
    const nextStatus = item.agent_name === "NeurOs Reviewer" ? "in_review" : "in_progress";
    await clearTaskExecutionLock(item.issue_id, item.agent_id, nextStatus, false);
    await postBoardResumeComment(
      item.issue_id,
      `Structural auto-healer: ${item.agent_name} hit 2 consecutive failures on ${item.identifier}; auto-bumped timeoutSec to ${applied}s (auto-reverts to ${revertToSec}s on completion) and resumed.`
    );
    recordHeal(
      `autobump:${item.issue_id}`,
      `Auto-bumped ${item.agent_name} timeoutSec -> ${applied}s for ${item.identifier} (reverts to ${revertToSec}s)`
    );
  }
}

async function runAutoHealSweep() {
  if (!AUTO_HEAL_ENABLED) return;
  healerState.lastRunAt = new Date().toISOString();
  healerState.lastError = null;
  try {
    // 0a. Sync any Lead/Reviewer [NEUROS_TIMEOUT:<sec>] overrides & auto-revert completed ones
    await syncDynamicTimeouts();

    // 0b. Structural zombie-agent recovery: if an agent is stuck in 'running'/'error'
    // for >60s with ZERO actual running/queued heartbeat_runs, reset it to 'idle'.
    const zombies = await runSqlJson(`
      WITH cleared AS (
        UPDATE agents a
        SET status = 'idle', error_reason = NULL, updated_at = now()
        WHERE a.status IN ('running', 'error')
          AND a.updated_at < now() - interval '60 seconds'
          AND NOT EXISTS (
            SELECT 1 FROM heartbeat_runs r
            WHERE r.agent_id = a.id
              AND r.status IN ('running', 'queued')
          )
        RETURNING a.id, a.name
      )
      SELECT COALESCE(json_agg(cleared), '[]'::json)::text FROM cleared;
    `);
    for (const z of zombies || []) {
      recordHeal(`zombie:${z.id}`, `Reset zombie agent ${z.name} -> idle (0 active runs)`);
    }

    // Option 1: Structural state machine (0 tokens, 0 error-string regexes).
    // Question 1: Open human interaction in issue_thread_interactions? -> Never auto-retry.
    // Question 2: Blocked/stale with NO open human interaction and retry budget left? -> Rotate provider & resume.
    const snapshot = await runSqlJson(`
      SELECT json_build_object(
        'implementerId', (SELECT id FROM agents WHERE name = 'NeurOs Implementer' AND status <> 'terminated' LIMIT 1),
        'reviewerId', (SELECT id FROM agents WHERE name = 'NeurOs Reviewer' AND status <> 'terminated' LIMIT 1),
        'leadId', (SELECT id FROM agents WHERE name = 'NeurOs Lead' AND status <> 'terminated' LIMIT 1),
        'leadWakeups', COALESCE((
          SELECT json_agg(lw) FROM (
            SELECT
              epic.id,
              epic.identifier,
              epic.assignee_agent_id,
              array_agg(child.identifier ORDER BY child.issue_number) AS done_children
            FROM issues epic
            JOIN agents a ON a.id = epic.assignee_agent_id
            JOIN issues child ON child.parent_id = epic.id
            WHERE a.name = 'NeurOs Lead'
              AND a.status = 'idle'
              AND epic.status IN ('todo', 'in_progress', 'in_review', 'blocked')
              AND child.status = 'done'
              AND child.updated_at > epic.updated_at
              AND NOT EXISTS (
                SELECT 1 FROM issue_thread_interactions iti
                WHERE iti.issue_id = epic.id
                  AND iti.status = 'pending'
                  AND iti.resolved_at IS NULL
                  AND iti.dismissed_at IS NULL
              )
              AND NOT EXISTS (
                SELECT 1 FROM heartbeat_runs r
                WHERE r.context_snapshot->>'issueId' = epic.id::text
                  AND r.status IN ('running', 'queued', 'scheduled_retry')
              )
            GROUP BY epic.id, epic.identifier, epic.assignee_agent_id
          ) lw
        ), '[]'::json),
        'recoverableBlocked', COALESCE((
          SELECT json_agg(q) FROM (
            SELECT i.id, i.identifier, i.assignee_agent_id, a.name AS assignee_name
            FROM issues i
            JOIN agents a ON a.id = i.assignee_agent_id
            WHERE i.status = 'blocked'
              AND a.status <> 'terminated'
              AND NOT EXISTS (
                SELECT 1 FROM issue_thread_interactions iti
                WHERE iti.issue_id = i.id
                  AND iti.status = 'pending'
                  AND iti.resolved_at IS NULL
                  AND iti.dismissed_at IS NULL
              )
              AND NOT EXISTS (
                SELECT 1 FROM issue_relations rel
                JOIN issues blocker ON blocker.id = rel.issue_id
                WHERE rel.related_issue_id = i.id
                  AND rel.type = 'blocks'
                  AND blocker.status NOT IN ('done', 'cancelled')
              )
              AND NOT EXISTS (
                SELECT 1 FROM issues child
                WHERE child.parent_id = i.id
                  AND child.status NOT IN ('done', 'cancelled')
              )
          ) q
        ), '[]'::json),
        'misroutedReviews', COALESCE((
          SELECT json_agg(m) FROM (
            SELECT i.id, i.identifier, i.assignee_agent_id
            FROM issues i
            LEFT JOIN agents a ON a.id = i.assignee_agent_id
            WHERE i.status = 'in_review'
              AND (a.name IS NULL OR a.name <> 'NeurOs Reviewer' OR a.status = 'terminated')
          ) m
        ), '[]'::json),
        'staleIdle', COALESCE((
          SELECT json_agg(s) FROM (
            SELECT i.id, i.identifier, i.status, i.assignee_agent_id, a.name AS assignee_name
            FROM issues i
            JOIN agents a ON a.id = i.assignee_agent_id
            WHERE i.status IN ('todo', 'in_progress', 'in_review')
              AND a.status = 'idle'
              AND i.updated_at < now() - interval '5 minutes'
              AND NOT EXISTS (
                SELECT 1 FROM issue_thread_interactions iti
                WHERE iti.issue_id = i.id
                  AND iti.status = 'pending'
                  AND iti.resolved_at IS NULL
                  AND iti.dismissed_at IS NULL
              )
              AND NOT EXISTS (
                SELECT 1 FROM issue_relations rel
                JOIN issues blocker ON blocker.id = rel.issue_id
                WHERE rel.related_issue_id = i.id
                  AND rel.type = 'blocks'
                  AND blocker.status NOT IN ('done', 'cancelled')
              )
              AND NOT EXISTS (
                SELECT 1 FROM heartbeat_runs r
                WHERE r.context_snapshot->>'issueId' = i.id::text
                  AND r.status IN ('running', 'queued', 'scheduled_retry')
              )
          ) s
        ), '[]'::json),
        'thrashingTasks', COALESCE((
          SELECT json_agg(t) FROM (
            SELECT
              i.id,
              i.identifier,
              i.title,
              i.status,
              i.assignee_agent_id,
              a.name AS assignee_name,
              i.parent_id,
              p.identifier AS parent_identifier,
              pa.name AS parent_assignee_name,
              (
                SELECT count(*) FROM (
                  SELECT r.status
                  FROM heartbeat_runs r
                  WHERE r.context_snapshot->>'issueId' = i.id::text
                    AND r.status IN ('succeeded', 'failed', 'timed_out')
                    AND r.created_at > COALESCE(
                      (
                        SELECT max(c.created_at)
                        FROM issue_comments c
                        WHERE c.issue_id = i.id
                          AND c.body LIKE 'Structural auto-healer escalation:%'
                      ),
                      to_timestamp(0)
                    )
                  ORDER BY r.created_at DESC
                  LIMIT 2
                ) recent
                WHERE recent.status IN ('failed', 'timed_out')
              ) AS recent_consecutive_failures
            FROM issues i
            JOIN agents a ON a.id = i.assignee_agent_id
            LEFT JOIN issues p ON p.id = i.parent_id
            LEFT JOIN agents pa ON pa.id = p.assignee_agent_id
            WHERE i.status IN ('todo', 'in_progress')
              AND a.name <> 'NeurOs Lead'
              AND a.status <> 'terminated'
              AND NOT EXISTS (
                SELECT 1 FROM issue_thread_interactions iti
                WHERE iti.issue_id = i.id
                  AND iti.status = 'pending'
                  AND iti.resolved_at IS NULL
                  AND iti.dismissed_at IS NULL
              )
              AND (
                SELECT count(*) FROM (
                  SELECT r.status
                  FROM heartbeat_runs r
                  WHERE r.context_snapshot->>'issueId' = i.id::text
                    AND r.status IN ('succeeded', 'failed', 'timed_out')
                    AND r.created_at > COALESCE(
                      (
                        SELECT max(c.created_at)
                        FROM issue_comments c
                        WHERE c.issue_id = i.id
                          AND c.body LIKE 'Structural auto-healer escalation:%'
                      ),
                      to_timestamp(0)
                    )
                  ORDER BY r.created_at DESC
                  LIMIT 2
                ) recent
                WHERE recent.status IN ('failed', 'timed_out')
              ) >= 2
          ) t
        ), '[]'::json)
      )::text;
    `);
    if (!snapshot) return;

    // 0. Repeated-failure escalation (2+ consecutive failed/timed_out runs -> pause & escalate to NeurOs Lead)
    if (snapshot.leadId) {
      for (const item of snapshot.thrashingTasks || []) {
        if (!canHeal(`escalate:${item.id}`, 2)) continue;
        const hasLeadParent = Boolean(item.parent_id && item.parent_assignee_name === "NeurOs Lead");
        if (hasLeadParent) {
          await clearTaskExecutionLock(item.id, item.assignee_agent_id, "backlog", true);
          await runSqlJson(`
            UPDATE issues
            SET assignee_agent_id = NULL, updated_at = now()
            WHERE id = ${sqlLiteral(item.id)}::uuid;
            SELECT 'true'::text;
          `);
          await postBoardResumeComment(
            item.id,
            `Structural auto-healer escalation: ${item.identifier} failed ${item.recent_consecutive_failures} consecutive runs without completing. Paused in backlog and escalated to NeurOs Lead on ${item.parent_identifier} to decompose into smaller (<=5 min) slices.`
          );
          await runSqlJson(`
            UPDATE issues SET updated_at = now() WHERE id = ${sqlLiteral(item.parent_id)}::uuid;
            SELECT 'true'::text;
          `);
          const res = await postBoardResumeComment(
            item.parent_id,
            `NeurOs Lead escalation: child task ${item.identifier} ("${item.title}") failed ${item.recent_consecutive_failures} consecutive runs and was paused in backlog. Please inspect its workspace/state, split it into smaller granular child tasks (each completable in under 5 minutes), cancel or repurpose ${item.identifier}, and set the first unblocked slice to todo for NeurOs Implementer.`
          );
          if (res.ok) {
            recordHeal(item.id, `Escalated thrashing ${item.identifier} (${item.recent_consecutive_failures} fails) -> NeurOs Lead on ${item.parent_identifier}`);
          }
        } else {
          await clearTaskExecutionLock(item.id, item.assignee_agent_id, "todo", true);
          await runSqlJson(`
            UPDATE issues
            SET assignee_agent_id = ${sqlLiteral(snapshot.leadId)}::uuid, updated_at = now()
            WHERE id = ${sqlLiteral(item.id)}::uuid;
            SELECT 'true'::text;
          `);
          const res = await postBoardResumeComment(
            item.id,
            `Structural auto-healer escalation: ${item.identifier} failed ${item.recent_consecutive_failures} consecutive runs without completing. Reassigned to NeurOs Lead — please inspect its workspace/state, decompose it into smaller granular child tasks (each completable in under 5 minutes), and assign the first unblocked slice to NeurOs Implementer.`
          );
          if (res.ok) {
            recordHeal(item.id, `Escalated standalone thrashing ${item.identifier} (${item.recent_consecutive_failures} fails) -> NeurOs Lead`);
          }
        }
      }
    }

    // 1. Recover any blocked task that has NO open human interaction (bounded to 3 heals/hour)
    for (const item of snapshot.recoverableBlocked || []) {
      if (!canHeal(item.id, 3)) continue;
      const nextStatus = item.assignee_name === "NeurOs Reviewer" ? "in_review" : "todo";
      await clearTaskExecutionLock(item.id, item.assignee_agent_id, nextStatus);
      const res = await postBoardResumeComment(
        item.id,
        "Structural auto-healer: no pending human interaction; cleared stale execution lock/pin and rotated to an available pool provider."
      );
      if (res.ok) {
        recordHeal(item.id, `Recovered blocked ${item.identifier} -> ${nextStatus} & rotated pool`);
      }
    }

    // 2. Auto-route in_review issues to NeurOs Reviewer
    if (snapshot.reviewerId) {
      for (const item of snapshot.misroutedReviews || []) {
        if (!canHeal(item.id, 3)) continue;
        await runSqlJson(`
          UPDATE issues
          SET assignee_agent_id = ${sqlLiteral(snapshot.reviewerId)}::uuid, updated_at = now()
          WHERE id = ${sqlLiteral(item.id)}::uuid;
          SELECT 'true'::text;
        `);
        const res = await wakeAgentForIssue(snapshot.reviewerId, item.id, "auto_heal_route_review");
        if (res.ok) {
          recordHeal(item.id, `Re-routed ${item.identifier} (in_review) -> NeurOs Reviewer`);
        }
      }
    }

    // 3. Auto-wake stale idle todo/in_review issues (>5 min idle, no pending human interaction)
    for (const item of snapshot.staleIdle || []) {
      if (!canHeal(item.id, 2)) continue;
      let res = await wakeAgentForIssue(item.assignee_agent_id, item.id, "auto_heal_stale_idle");
      if (res.skipped) {
        const nextStatus = item.assignee_name === "NeurOs Reviewer" ? "in_review" : "todo";
        await clearTaskExecutionLock(item.id, item.assignee_agent_id, nextStatus);
        res = await postBoardResumeComment(
          item.id,
          `Structural auto-healer: /wakeup skipped (${res.reason || "skipped"}); cleared stale lock and resumed via board comment.`
        );
        if (res.ok) {
          recordHeal(item.id, `Cleared lock & dispatched ${item.identifier} via board comment (after ${res.reason || "skip"})`);
          continue;
        }
      }
      if (res.ok) {
        recordHeal(item.id, `Woke stale ${item.status} issue ${item.identifier}`);
      }
    }

    // 4. Wake NeurOs Lead on parent Epic whenever a child task completes (0 idle tokens)
    for (const epic of snapshot.leadWakeups || []) {
      if (!canHeal(epic.id, 6)) continue;
      const childrenList = (epic.done_children || []).join(", ");
      await runSqlJson(`
        UPDATE issues
        SET status = CASE WHEN status = 'blocked' THEN 'in_progress' ELSE status END,
            updated_at = now()
        WHERE id = ${sqlLiteral(epic.id)}::uuid;
        SELECT 'true'::text;
      `);
      const res = await postBoardResumeComment(
        epic.id,
        `NeurOs Lead trigger: child task(s) completed (${childrenList}). Please verify independent review, integrate/merge into main, realign remaining child tasks if needed, and promote the next unblocked task (or close this epic if complete).`
      );
      if (res.ok) {
        recordHeal(epic.id, `Woke NeurOs Lead on ${epic.identifier} after child completion (${childrenList})`);
      }
    }

    // 5. Tier-2 LLM Watchdog fallback (strict Antigravity -> Codex -> Claude failover,
    //    auto-deprecates after 7d/30 tasks -> dormant, 14d -> deprecated 0-token mode)
    await runTier2Watchdog({
      runSqlJson,
      sqlLiteral,
      clearTaskExecutionLock,
      postBoardResumeComment,
      recordHeal,
      recentTier1Events: healerState.recentActions,
    });
  } catch (err) {
    healerState.lastError = err.message;
    console.error("[auto-healer error]", err.message);
  }
}

server.listen(PORT, HOST, () => {
  const lc = loadLifecycle();
  console.log(`NeurOs Paperclip Queue Dashboard running at http://${HOST}:${PORT}`);
  if (AUTO_HEAL_ENABLED) {
    console.log(`[auto-healer] Tier 1 (0-token, every ${AUTO_HEAL_INTERVAL_MS / 1000}s) + Tier 2 (${lc.mode}, Antigravity->Codex->Claude failover)`);
    setTimeout(runAutoHealSweep, 10_000);
    setInterval(runAutoHealSweep, AUTO_HEAL_INTERVAL_MS);
  }
});
