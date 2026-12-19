import fs from "node:fs";
import path from "node:path";
import os from "node:os";
import { spawn } from "node:child_process";

const STATE_DIR = process.env.NEUROS_STATE_DIR || path.join(os.homedir(), "AppData", "Local", "NeurOs");
const LIFECYCLE_PATH = path.join(STATE_DIR, "healer-lifecycle.json");

const DORMANT_DAYS = Number(process.env.TIER2_DORMANT_DAYS || 7);
const DEPRECATE_DAYS = Number(process.env.TIER2_DEPRECATE_DAYS || 14);
const MIN_TASKS_FOR_GRADUATION = Number(process.env.TIER2_MIN_TASKS || 30);
const STALL_MINUTES = Number(process.env.TIER2_STALL_MINUTES || 5);
const TIER2_TIMEOUT_MS = Number(process.env.TIER2_TIMEOUT_MS || 90_000);
const PAPERCLIP_CONTAINER = process.env.PAPERCLIP_CONTAINER || "neuros-paperclip-1";

function defaultLifecycle() {
  return {
    mode: "active", // "active" | "dormant" | "deprecated"
    startedAt: new Date().toISOString(),
    lastTier2At: null,
    tier1Rescues: 0,
    tier2Rescues: 0,
    seenFingerprints: {},
    incidents: [],
    lastEvaluation: null,
  };
}

export function loadLifecycle() {
  try {
    if (fs.existsSync(LIFECYCLE_PATH)) {
      const parsed = JSON.parse(fs.readFileSync(LIFECYCLE_PATH, "utf8"));
      return { ...defaultLifecycle(), ...parsed };
    }
  } catch (err) {
    console.error("[tier2] failed to load lifecycle file:", err.message);
  }
  const init = defaultLifecycle();
  saveLifecycle(init);
  return init;
}

export function saveLifecycle(state) {
  try {
    fs.mkdirSync(STATE_DIR, { recursive: true });
    fs.writeFileSync(LIFECYCLE_PATH, JSON.stringify(state, null, 2), "utf8");
  } catch (err) {
    console.error("[tier2] failed to save lifecycle file:", err.message);
  }
}

export function recordTier1Rescue() {
  const state = loadLifecycle();
  state.tier1Rescues = (state.tier1Rescues || 0) + 1;
  saveLifecycle(state);
}

export function setTier2Mode(mode) {
  if (!["active", "dormant", "deprecated"].includes(mode)) {
    throw new Error(`Invalid mode: ${mode}`);
  }
  const state = loadLifecycle();
  state.mode = mode;
  if (mode === "active") {
    // Reset graduation clock on manual re-enable
    state.startedAt = new Date().toISOString();
  }
  saveLifecycle(state);
  return state;
}

export function evaluateDeprecation(completedTasksSinceBaseline) {
  const state = loadLifecycle();
  const baselineIso = state.lastTier2At || state.startedAt || new Date().toISOString();
  const daysSince = Math.max(0, (Date.now() - Date.parse(baselineIso)) / (1000 * 60 * 60 * 24));
  const completed = Number(completedTasksSinceBaseline || 0);

  let transitioned = null;
  if (state.mode === "active" && daysSince >= DORMANT_DAYS && completed >= MIN_TASKS_FOR_GRADUATION) {
    state.mode = "dormant";
    transitioned = "active -> dormant";
  } else if (state.mode === "dormant" && daysSince >= DEPRECATE_DAYS && completed >= MIN_TASKS_FOR_GRADUATION) {
    state.mode = "deprecated";
    transitioned = "dormant -> deprecated";
  }

  state.lastEvaluation = {
    at: new Date().toISOString(),
    daysSinceLastTier2: Number(daysSince.toFixed(2)),
    completedTasksSinceBaseline: completed,
    dormantTargetDays: DORMANT_DAYS,
    deprecateTargetDays: DEPRECATE_DAYS,
    minTasksTarget: MIN_TASKS_FOR_GRADUATION,
  };
  saveLifecycle(state);
  return { state, transitioned };
}

function extractJsonObject(raw) {
  const text = String(raw || "").trim();
  const fenceMatch = text.match(/```(?:json)?\s*([\s\S]*?)```/i);
  const candidate = fenceMatch ? fenceMatch[1].trim() : text;
  const start = candidate.indexOf("{");
  const end = candidate.lastIndexOf("}");
  if (start < 0 || end < start) {
    throw new Error(`Did not return JSON: ${text.slice(0, 200)}`);
  }
  return JSON.parse(candidate.slice(start, end + 1));
}

function runProviderCommand(cmd, args, promptText) {
  return new Promise((resolve, reject) => {
    const child = spawn(cmd, args, {
      stdio: ["pipe", "pipe", "pipe"],
      windowsHide: true,
    });
    let stdout = "";
    let stderr = "";
    let settled = false;
    const timer = setTimeout(() => {
      if (!settled) {
        settled = true;
        try { child.kill(); } catch {}
        reject(new Error(`timed out after ${TIER2_TIMEOUT_MS}ms`));
      }
    }, TIER2_TIMEOUT_MS);

    child.stdout.on("data", (d) => { stdout += d.toString("utf8"); });
    child.stderr.on("data", (d) => { stderr += d.toString("utf8"); });
    child.on("error", (err) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        reject(err);
      }
    });
    child.on("close", (code) => {
      if (settled) return;
      settled = true;
      clearTimeout(timer);
      if (code !== 0) {
        return reject(new Error(`exited ${code}: ${(stderr || stdout).trim().slice(0, 260)}`));
      }
      try {
        resolve(extractJsonObject(stdout));
      } catch (err) {
        reject(new Error(`JSON parse failed: ${err.message}`));
      }
    });

    child.stdin.write(promptText);
    child.stdin.end();
  });
}

// Strict priority-order failover matching Paperclip pool:
// 1. Antigravity (gemini CLI) -> 2. Codex -> 3. Claude (container, then host fallback)
async function callTier2WithFailover(promptText) {
  const providers = [
    {
      name: "antigravity",
      cmd: "docker",
      args: ["exec", "-i", "-u", "node", PAPERCLIP_CONTAINER, "gemini", "-p", "", "--output-format", "text"],
    },
    {
      name: "codex",
      cmd: "docker",
      args: ["exec", "-i", "-u", "node", PAPERCLIP_CONTAINER, "codex", "exec", "--skip-git-repo-check", "-"],
    },
    {
      name: "claude",
      cmd: "docker",
      args: ["exec", "-i", "-u", "node", PAPERCLIP_CONTAINER, "claude", "-p", "--output-format", "text", "--max-turns", "1"],
    },
    {
      name: "claude_host",
      cmd: "claude",
      args: ["-p", "--output-format", "text", "--max-turns", "1"],
    },
  ];

  const failures = [];
  for (const p of providers) {
    try {
      const parsed = await runProviderCommand(p.cmd, p.args, promptText);
      return { plan: parsed, providerUsed: p.name, failoverErrors: failures };
    } catch (err) {
      failures.push(`${p.name}: ${err.message}`);
    }
  }
  throw new Error(`All Tier 2 providers failed (${failures.join(" | ")})`);
}

function buildTier2Prompt(diagnosticSnapshot) {
  return [
    "You are the NeurOs Tier-2 Auto-Healer Watchdog.",
    "The deterministic 0-token Tier-1 state machine failed to restore forward progress on an active Paperclip queue.",
    `Condition tripped: >= 1 active issue with no pending human interaction, and 0 running/queued heartbeat_runs for > ${STALL_MINUTES} minutes.`,
    "",
    "Analyze the live DB snapshot below and return STRICT JSON ONLY (no prose outside JSON) matching this schema:",
    "{",
    '  "fingerprint": "short_snake_case_identifier_for_this_failure_class",',
    '  "diagnosis": "1-2 sentence explanation of why Tier 1 missed this stall",',
    '  "actions": [',
    '    { "type": "reset_agent_idle", "agentId": "<uuid>" },',
    '    { "type": "clear_lock_and_comment", "issueId": "<uuid>", "agentId": "<uuid>", "nextStatus": "todo|in_review|in_progress", "comment": "<resume note>" },',
    '    { "type": "reassign_and_comment", "issueId": "<uuid>", "agentId": "<uuid>", "nextStatus": "todo|in_review", "comment": "<note>" },',
    '    { "type": "escalate_to_lead", "issueId": "<uuid>", "parentId": "<uuid or null>", "reason": "<why Lead should decompose>" },',
    '    { "type": "no_op", "reason": "<why no action is needed>" }',
    "  ],",
    '  "tier1FixSpec": {',
    '    "needed": true,',
    '    "title": "Short imperative fix title for NeurOs Tier 1 auto-healer",',
    '    "description": "Exact structural SQL/JS rule to add to dashboard/server.mjs so Tier 1 catches this failure class at 0 tokens forever (no brittle error-string regexes). Include verification steps and git push to rari459/NeurOs."',
    "  }",
    "}",
    "",
    "Rules:",
    "- Use ONLY exact UUIDs from the snapshot.",
    "- Prefer `clear_lock_and_comment` (posting a board comment wakes agents even when /wakeup skips on issue_dependencies_blocked).",
    "- Never touch issues with pending human interactions.",
    "- Set `tier1FixSpec.needed = true` whenever a new structural rule in dashboard/server.mjs would prevent Tier 2 from ever needing to handle this class of stall again.",
    "",
    "LIVE SNAPSHOT:",
    JSON.stringify(diagnosticSnapshot, null, 2),
  ].join("\n");
}

let tier2InFlight = false;

export async function runTier2Watchdog({
  runSqlJson,
  sqlLiteral,
  clearTaskExecutionLock,
  postBoardResumeComment,
  recordHeal,
  recentTier1Events,
}) {
  if (tier2InFlight) return { ran: false, reason: "in_flight" };

  const lifecycle = loadLifecycle();
  const baselineIso = lifecycle.lastTier2At || lifecycle.startedAt || new Date().toISOString();

  // Check global progress invariant + completed tasks since baseline in 1 SQL query
  const diag = await runSqlJson(`
    SELECT json_build_object(
      'completedSinceBaseline', (
        SELECT count(*) FROM issues
        WHERE status = 'done' AND updated_at > ${sqlLiteral(baselineIso)}::timestamptz
      ),
      'activeRunCount', (
        SELECT count(*) FROM heartbeat_runs
        WHERE status IN ('running', 'queued')
      ),
      'minutesSinceLastRunActivity', COALESCE((
        SELECT round(EXTRACT(EPOCH FROM (now() - max(COALESCE(finished_at, updated_at, created_at)))) / 60.0, 2)
        FROM heartbeat_runs
      ), 999),
      'leadId', (SELECT id FROM agents WHERE name = 'NeurOs Lead' AND status <> 'terminated' LIMIT 1),
      'implementerId', (SELECT id FROM agents WHERE name = 'NeurOs Implementer' AND status <> 'terminated' LIMIT 1),
      'neurosProjectId', (SELECT id FROM projects WHERE lower(name) LIKE '%neuros%' ORDER BY created_at ASC LIMIT 1),
      'agents', COALESCE((
        SELECT json_agg(a) FROM (
          SELECT id, name, status, left(coalesce(error_reason, ''), 120) AS error_reason, updated_at
          FROM agents WHERE status <> 'terminated'
        ) a
      ), '[]'::json),
      'activeIssues', COALESCE((
        SELECT json_agg(i) FROM (
          SELECT
            iss.id,
            iss.identifier,
            left(iss.title, 90) AS title,
            iss.status,
            iss.assignee_agent_id,
            ag.name AS assignee_name,
            iss.parent_id,
            p.identifier AS parent_identifier,
            (iss.execution_run_id IS NOT NULL) AS has_exec_lock,
            iss.updated_at
          FROM issues iss
          LEFT JOIN agents ag ON ag.id = iss.assignee_agent_id
          LEFT JOIN issues p ON p.id = iss.parent_id
          WHERE iss.status IN ('todo', 'in_progress', 'in_review')
            AND NOT EXISTS (
              SELECT 1 FROM issue_thread_interactions iti
              WHERE iti.issue_id = iss.id
                AND iti.status = 'pending'
                AND iti.resolved_at IS NULL
                AND iti.dismissed_at IS NULL
            )
          ORDER BY iss.updated_at ASC
          LIMIT 15
        ) i
      ), '[]'::json),
      'recentRuns', COALESCE((
        SELECT json_agg(r) FROM (
          SELECT
            hr.status,
            ag.name AS agent,
            iss.identifier,
            hr.context_snapshot->'aiConnection'->>'provider' AS provider,
            left(coalesce(hr.error, ''), 160) AS error,
            hr.started_at,
            hr.finished_at
          FROM heartbeat_runs hr
          LEFT JOIN agents ag ON ag.id = hr.agent_id
          LEFT JOIN issues iss ON iss.id::text = hr.context_snapshot->>'issueId'
          ORDER BY hr.created_at DESC
          LIMIT 10
        ) r
      ), '[]'::json),
      'recentWakeups', COALESCE((
        SELECT json_agg(w) FROM (
          SELECT
            aw.status,
            aw.reason,
            left(coalesce(aw.error, ''), 120) AS error,
            ag.name AS agent,
            aw.created_at
          FROM agent_wakeup_requests aw
          LEFT JOIN agents ag ON ag.id = aw.agent_id
          ORDER BY aw.created_at DESC
          LIMIT 10
        ) w
      ), '[]'::json)
    )::text;
  `);

  if (!diag) return { ran: false, reason: "no_diag" };

  // Evaluate auto-deprecation progression on every sweep
  const { state: evalState, transitioned } = evaluateDeprecation(diag.completedSinceBaseline);
  if (transitioned) {
    recordHeal("tier2:lifecycle", `Tier 2 lifecycle transitioned: ${transitioned}`);
  }

  if (evalState.mode === "deprecated") {
    return { ran: false, reason: "deprecated" };
  }

  const activeIssues = diag.activeIssues || [];
  const stalled =
    activeIssues.length > 0 &&
    Number(diag.activeRunCount || 0) === 0 &&
    Number(diag.minutesSinceLastRunActivity || 0) >= STALL_MINUTES;

  if (!stalled) {
    return { ran: false, reason: "not_stalled" };
  }

  if (evalState.mode === "dormant") {
    recordHeal(
      "tier2:dormant_stall",
      `[Tier 2 DORMANT] Stall detected (${activeIssues.length} active issues, ${diag.minutesSinceLastRunActivity}m idle) — not executing in dormant mode.`
    );
    return { ran: false, reason: "dormant_shadow" };
  }

  tier2InFlight = true;
  try {
    const prompt = buildTier2Prompt({
      agents: diag.agents,
      activeIssues,
      recentRuns: diag.recentRuns,
      recentWakeups: diag.recentWakeups,
      recentTier1Events: (recentTier1Events || []).slice(0, 8),
    });

    const { plan, providerUsed } = await callTier2WithFailover(prompt);
    const fingerprint = String(plan.fingerprint || "unknown_stall").replace(/[^a-z0-9_-]/gi, "_").slice(0, 64);
    const diagnosis = String(plan.diagnosis || "Tier 2 watchdog rescue").slice(0, 400);
    const executed = [];

    for (const act of Array.isArray(plan.actions) ? plan.actions : []) {
      if (!act || !act.type) continue;
      if (act.type === "reset_agent_idle" && act.agentId) {
        await runSqlJson(`
          UPDATE agents SET status = 'idle', error_reason = NULL, updated_at = now()
          WHERE id = ${sqlLiteral(act.agentId)}::uuid;
          SELECT 'true'::text;
        `);
        executed.push(`reset_agent_idle(${act.agentId.slice(0, 8)})`);
      } else if (act.type === "clear_lock_and_comment" && act.issueId && act.agentId) {
        const nextStatus = ["todo", "in_review", "in_progress"].includes(act.nextStatus) ? act.nextStatus : "todo";
        await clearTaskExecutionLock(act.issueId, act.agentId, nextStatus, true);
        const res = await postBoardResumeComment(
          act.issueId,
          `[Tier 2 Auto-Healer] ${act.comment || diagnosis}`
        );
        executed.push(`clear_lock_and_comment(${act.issueId.slice(0, 8)}, ok=${res.ok})`);
      } else if (act.type === "reassign_and_comment" && act.issueId && act.agentId) {
        const nextStatus = ["todo", "in_review"].includes(act.nextStatus) ? act.nextStatus : "todo";
        await clearTaskExecutionLock(act.issueId, act.agentId, nextStatus, true);
        await runSqlJson(`
          UPDATE issues
          SET assignee_agent_id = ${sqlLiteral(act.agentId)}::uuid, status = ${sqlLiteral(nextStatus)}, updated_at = now()
          WHERE id = ${sqlLiteral(act.issueId)}::uuid;
          SELECT 'true'::text;
        `);
        const res = await postBoardResumeComment(
          act.issueId,
          `[Tier 2 Auto-Healer] ${act.comment || diagnosis}`
        );
        executed.push(`reassign_and_comment(${act.issueId.slice(0, 8)}, ok=${res.ok})`);
      } else if (act.type === "escalate_to_lead" && act.issueId && diag.leadId) {
        if (act.parentId) {
          await clearTaskExecutionLock(act.issueId, diag.implementerId || diag.leadId, "backlog", true);
          await runSqlJson(`
            UPDATE issues SET assignee_agent_id = NULL, updated_at = now() WHERE id = ${sqlLiteral(act.issueId)}::uuid;
            SELECT 'true'::text;
          `);
          await postBoardResumeComment(
            act.parentId,
            `[Tier 2 Auto-Healer -> NeurOs Lead] Escalating child ${act.issueId}: ${act.reason || diagnosis}`
          );
          executed.push(`escalate_to_lead(${act.issueId.slice(0, 8)} -> parent)`);
        } else {
          await clearTaskExecutionLock(act.issueId, diag.leadId, "todo", true);
          await runSqlJson(`
            UPDATE issues SET assignee_agent_id = ${sqlLiteral(diag.leadId)}::uuid, updated_at = now() WHERE id = ${sqlLiteral(act.issueId)}::uuid;
            SELECT 'true'::text;
          `);
          await postBoardResumeComment(
            act.issueId,
            `[Tier 2 Auto-Healer -> NeurOs Lead] ${act.reason || diagnosis}`
          );
          executed.push(`escalate_to_lead(${act.issueId.slice(0, 8)} standalone)`);
        }
      } else if (act.type === "no_op") {
        executed.push(`no_op(${act.reason || "none"})`);
      }
    }

    // Auto-create deduplicated NeurOs self-improvement task to graduate this fix into Tier 1
    let createdFixIdentifier = null;
    const latestState = loadLifecycle();
    if (
      plan.tier1FixSpec?.needed &&
      diag.implementerId &&
      !latestState.seenFingerprints[fingerprint]
    ) {
      const fixTitle = `[Auto-Healer Tier 1] ${String(plan.tier1FixSpec.title || fingerprint).slice(0, 120)}`;
      const fixDesc = [
        `Auto-generated by NeurOs Tier-2 Watchdog after rescuing a stall missed by Tier 1.`,
        "",
        `**Fingerprint:** \`${fingerprint}\``,
        `**Diagnosis:** ${diagnosis}`,
        `**Actions taken by Tier 2:** ${executed.join(", ") || "none"}`,
        "",
        "### Required Tier 1 Fix",
        String(plan.tier1FixSpec.description || "Add a structural 0-token rule in dashboard/server.mjs so Tier 1 handles this automatically."),
        "",
        "### Definition of Done",
        "1. Implement the structural rule in `dashboard/server.mjs` (0 tokens, no brittle error-string regexes).",
        "2. Verify with `node --check dashboard/server.mjs` and existing tests.",
        "3. Submit to `NeurOs Reviewer` and push approved commit to `https://github.com/rari459/NeurOs` `main`.",
      ].join("\n");

      const created = await runSqlJson(`
        WITH comp AS (
          UPDATE companies
          SET issue_counter = issue_counter + 1, updated_at = now()
          WHERE id = (SELECT id FROM companies LIMIT 1)
          RETURNING id, issue_prefix, issue_counter
        ),
        inserted AS (
          INSERT INTO issues (
            company_id, project_id, title, description, status, priority,
            assignee_agent_id, issue_number, identifier, request_depth
          )
          SELECT
            comp.id,
            ${diag.neurosProjectId ? `${sqlLiteral(diag.neurosProjectId)}::uuid` : "NULL"},
            ${sqlLiteral(fixTitle)},
            ${sqlLiteral(fixDesc)},
            'todo',
            'high',
            ${sqlLiteral(diag.implementerId)}::uuid,
            comp.issue_counter,
            comp.issue_prefix || '-' || comp.issue_counter,
            0
          FROM comp
          RETURNING id, identifier
        )
        SELECT row_to_json(inserted)::text FROM inserted;
      `);
      if (created?.identifier) {
        createdFixIdentifier = created.identifier;
        latestState.seenFingerprints[fingerprint] = {
          issueIdentifier: created.identifier,
          createdAt: new Date().toISOString(),
        };
      }
    }

    latestState.tier2Rescues = (latestState.tier2Rescues || 0) + 1;
    latestState.lastTier2At = new Date().toISOString();
    latestState.incidents = [
      {
        at: latestState.lastTier2At,
        providerUsed,
        fingerprint,
        diagnosis,
        executed,
        createdFixIdentifier,
      },
      ...(latestState.incidents || []),
    ].slice(0, 30);
    saveLifecycle(latestState);

    recordHeal(
      `tier2:${fingerprint}`,
      `[Tier 2 via ${providerUsed}] ${diagnosis} | actions=[${executed.join("; ")}]${createdFixIdentifier ? ` | opened ${createdFixIdentifier}` : ""}`
    );

    return { ran: true, providerUsed, fingerprint, diagnosis, executed, createdFixIdentifier };
  } catch (err) {
    recordHeal("tier2:error", `[Tier 2 error] ${err.message}`);
    return { ran: false, error: err.message };
  } finally {
    tier2InFlight = false;
  }
}
