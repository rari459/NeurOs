# NeurOs — High-Level Design and Implementation Handoff

**Version:** 0.3 — local-first, flywheel-first  
**Owner:** Murari Bhimavarapu  
**Canonical implementation repository:** [rari459/NeurOs](https://github.com/rari459/NeurOs) (default branch: `main`; public).  
**Audience:** Claude Code, Codex, and any implementing engineering agent  
**Status:** Proposed design; no implementation or integration test is claimed.

## 0. Implementer brief (read this first)

Build the smallest useful, project-oriented agent operating system. Its purpose is to reduce the owner's recurring coordination and maintenance workload and enable new projects to reuse existing infrastructure. Start with the MIT-licensed Paperclip foundation, running locally. Make the OS help build itself: connect two agent runtimes, let an implementer complete a real change, wake an independent reviewer, run deterministic checks, and handle a bounded revision loop without the owner copying messages between agents. Then immediately use the same infrastructure for a real read-only Trading Council report. **External project value, not perpetual OS development, is the success criterion.**

**First work:**
1. Start from the existing `rari459/NeurOs` repository; do not create a second implementation repository. Pin an upstream Paperclip version; inspect its source, documentation, licenses and native functionality against the requirements below. Run its supported local setup without modifications first.
2. Register the development project and Claude Code/Codex agents using supported native adapters. Test assignments, review wake-ups, dependency completion, and restart behavior; use existing native mechanisms as far as possible.
3. Implement or adopt only the minimal structured handoff and deterministic checks necessary to complete one real reviewed code change. Do not create an event bus, scheduler, or state machine because the prior draft described one.
4. Run a real read-only Trading Council research report through the same loop immediately afterward. Use this evidence to decide whether context automation or a durable hybrid workflow engine is needed.
5. Register Interview Helper as a second external project to demonstrate portability across domains. Record actual output quality, workflow reliability and manual effort saved.

**Rules:** open source first; deterministic code before LLMs for mechanical operations; versioned canonical knowledge rather than copied prompts; one owner per authoritative state object; reuse native collaboration; review consequential changes; never give agents access to live brokerage writes in this initial implementation. No custom IAM/RBAC or auxiliary infrastructure without demonstrated need. Two real projects should justify a generalized platform feature (except essential correctness and the minimum bootstrap). Keep the owner out of routine message relays.

**Scope:** local development and validation on a single machine using Paperclip, PostgreSQL, agent runtimes and scripts. Design and code must be deployment-portable. Operational hosting and cutover procedures are outside this document. Local validation is not a promise of continuous availability when the machine is off or asleep.

**Reading strategy:** this document is an architecture reference. In the implementation repository, create a short `AGENTS.md`, `CURRENT_MILESTONE.md`, and versioned contract examples. Agents read their current assignment, brief, applicable contract and relevant sections on demand, not this document on every run.

## 1. Product requirements

The product is a unified operating environment for ongoing personal projects such as Trading Council, Interview Helper, InstaXiv and GoWild. The owner should be able to register a project, assign agents or deterministic jobs, track work and artifacts, and receive notifications only when judgment or intervention is needed. It must directly address context rot, duplicated instructions, slow agent collaboration, untracked work, and unreliable recurring processes.

The previous FR numbering is retained for traceability. FR-08 (custom governance/IAM subsystem) is intentionally removed. Basic authentication, scoped secrets, input validation and safe side-effect handling remain ordinary correctness requirements, not a product subsystem. P0 proves the flywheel; broader V1 coverage is validated incrementally rather than built upfront.

| ID | Functional requirement | Observable acceptance criterion |
|---|---|---|
| FR-01 | Project registry, goals, milestones, tasks, repository references, pause/archive and project status. | A second external project registers and uses existing runtime interfaces without core code changes. |
| FR-02 | Provider-independent agent roles and supported Claude/Codex adapters, task invocation, lifecycle, result/status and usage when available. | One common assignment contract works for both providers; actual runtime output and evidence recorded. |
| FR-03 | Persistent, shared, versioned context; distinguish approved policy, knowledge, current state, agent memory and task context. | A fresh agent session resumes real work using canonical state and relevant references, without replaying a conversation. |
| FR-04 | Agentic and deterministic steps, typed outputs, manual/scheduled/event triggers, conditional sequencing, bounded iteration, callbacks, persistent progress, timeouts and safe recovery. | A real mixed workflow validates its result and handles interruption according to a tested recovery policy. |
| FR-05 | Delegation, task ownership, discussion, independent reviews, completion handoffs, blockers and event-driven continuation. | A→B→A review loop completes without manual copy/paste or hourly polling. |
| FR-06 | Reusable skills, tools, scripts, HTTP/MCP interfaces and workflows. | A capability from one project can be used by another without code duplication. |
| FR-07 | Failure detection, bounded retries, dedupe, recovery/reconciliation, and actionable escalation. | Duplicate callbacks or interrupted work do not silently repeat a logical consequential action or report false success. |
| FR-09 | Durable artifacts, evidence, version references and decision history linked to project/task/run. | A fresh session retrieves previous verified work independently of the conversation that produced it. |
| FR-10 | Unified visibility of projects, agents, tasks/runs, workflow status, artifacts and actionable inbox. | Owner can identify completed, blocked, failed and review-needed work without reading all agent threads. |

**Non-goals:** custom IAM/RBAC, visual workflow editor, multi-tenant SaaS, custom agent harness, Kafka/Redis/event cluster, separate memory database, vector retrieval, comprehensive artifact lineage, autonomous self-modification/production deployment, live automated brokerage actions, or a polished custom dashboard. No dedicated monitoring or recovery LLM for routine failures in P0.

### Product measures

- Reduce manual coordination and status-collection minutes per week; record a baseline and compare actual external project work.
- Aim for straightforward second-project onboarding under 30 minutes, excluding credentials and domain-specific implementation; measure it.
- Measure event-to-eligible-wake latency; aspirational P95 under 30 seconds when running, excluding model time and genuine queued contention. Do not hide delays caused by cold starts or a stopped host.
- Track completion, validation and independent review outcomes separately. An agent exiting successfully is not sufficient. A 99% reliability objective is aspirational and requires a representative population/time window; report sample size, failures, blocked runs, cancellations and actual accepted outputs.
- Track inference/tool use, wall-clock lead time, incidents, and owner interventions. Hosting is not a V1 implementation cost. Do not promise that model/API activity is free.

## 2. Architecture decisions and component ownership

| Decision | Rationale |
|---|---|
| Adopt Paperclip first, subject to pinned-version verification. | Reuse existing agent identities, assignments, tasks, collaboration, reviews, routines, wake-ups and UI. Prefer config/API/plugin; small upstream patch only when needed. |
| One local deployment, PostgreSQL and persistent storage. | Simple and reproducible. Standard PostgreSQL for retained development state; embedded mode acceptable for a throwaway smoke test. |
| Use Paperclip's actual event and review semantics. | Do not duplicate native wake-up, dependency status, reviewer assignment or task lifecycle. Add a thin adapter only when an observed integration lacks a supported interface. |
| No additional workflow engine initially. | Start with built-in routines/tasks and small deterministic scripts. If an external project demonstrates missing durable steps/callbacks, evaluate free MIT-licensed DBOS Transact or Apache-2.0 Trigger.dev core. Select at most one; do not implement a durable execution engine from scratch. |
| Start with Git-backed shared context. | One canonical set of rules, project state references and handoff evidence. Automated context compilation is conditional on observed insufficiency; no vector DB. |
| Use native artifact storage and Git references first. | Additional external object storage only if a real output requires it. Keep structured artifact/revision references and evidence distinct from conversation history. |
| Bounded development flywheel. | Work is verified by deterministic tests and independent review; agents submit improvements, not uncontrolled changes to their own requirements, permissions or tests. |

For every proposed extension, document: requirement ID, native Paperclip evidence (source path/test in pinned revision), observed failure/gap, alternatives and selected smallest fix. Sequence: configure → native API/extension → OSS library → small fork → custom component. Preserve licenses/attribution; pin revisions; avoid copying proprietary documentation/assets. Decisions remain conditional on hands-on tests, not vendor feature lists.

```mermaid
flowchart TB
    U[Owner / Paperclip UI] --> P[Paperclip control plane\nProjects, tasks, reviews, wake-ups]
    G[Git repositories\nCode, approved context, definitions] <--> P
    P <--> A[Claude Code adapter]
    P <--> B[Codex adapter]
    A <--> G
    B <--> G
    A --> J[Registered deterministic checks and scripts]
    B --> J
    J -->|Result and evidence| P
    A -->|Structured handoff| P
    B -->|Review or revision request| P
    P <--> D[(PostgreSQL)]
    P <--> F[Persistent workspace and artifact storage]
    J --> F
```

These are logical components within a small deployment, not separate services to build. Agent subprocesses launch as needed. A minimal extension for context/typed handoffs/capability execution belongs alongside Paperclip if native support is insufficient. Native features set the implementation boundary.

### Source of truth

| Resource | Authority |
|---|---|
| Goals, task owner/status/dependencies, reviews and agent identities | Paperclip APIs and data model. No second task tracker. |
| Code, reviewed rules, design decisions and definitions | Git at an identified commit; current workspace changes not committed yet are not authoritative project knowledge. |
| Agent runs and any later workflow steps | Runtime owning that execution. Each logical run has one recovery owner; Paperclip UI may project external workflow status if needed. |
| Incoming callback receipts and correlation | Native supported mechanism if adequate; extension store only if a real external callback lacks durable receipt/dedupe. |
| Artifact body | Git revision, Paperclip asset or explicit persistent filesystem path/reference; record digest/producer/status as needed. |
| Operational state | Existing database and supported API; not conversation summaries. |

## 3. Local runtime and portability constraints

- Use the supported Paperclip local setup at a pinned version. A Docker/Compose environment with standard PostgreSQL and explicitly persisted workspace/data volumes is the preferred reproducible baseline. For a source-code development loop, follow upstream supported build commands and run against the same external database interface where practical. Do not modify system-wide setup without checking prerequisites and user authorization.
- Keep database URL, workspace root, artifact store, service base URLs and provider configuration externalized. Use relative/project-scoped paths and stable logical IDs; avoid personal-machine usernames, hardcoded absolute paths, and loopback URLs embedded in durable project data. `localhost` is acceptable as an environment setting for development.
- Keep project code, manifests, handoff/schema versions and approved knowledge in Git. Pin source/context per task. Do not keep the sole copy of important output in a provider chat or transient agent worktree. NeurOs is publicly visible: use it for non-sensitive source, schemas, fixtures and architecture only; keep private project context, account data, secrets, agent transcripts and sensitive artifacts out of its Git history.
- Separate runtime state from code and container image. Put persistent database/workspace/uploads in explicit storage locations, and document what data must survive process restarts. Preserve credentials and encryption keys through supported secret configuration; never commit secrets or session files.
- Prefer small functions/scripts with typed inputs and outputs over environment-dependent procedures. A deterministic function's implementation should not change merely because its executor changes. Avoid coupling domain rules to a specific process manager or provider CLI. Reuse native interfaces before adding abstractions.
- Verify actual CLI/model authentication, supported tool access, and resulting billing for both runtimes. Do not assume consumer app sessions, connected tools, or subscriptions are portable; no automatic provider fallback that changes permissions or cost.
- Bind the local service to an appropriate authenticated/private development endpoint. No public unauthenticated webhooks. Agent and worker credentials should be scoped to needed repositories/tools, separate from sensitive project credentials. A dropped or sleeping host is expected during local development; no guarantees about recurring production jobs during downtime.

This section defines implementation invariants, not a hosting or cutover plan.

## 4. Agent collaboration — the first flywheel

Use Paperclip's native task ownership, issue comments, review assignments, blockers, routines and event wake-ups. Confirm behavior using actual tasks at the pinned version, including restart and dependency cases. The native mechanism may already be sufficient to implement the complete initial flywheel. A handoff is a typed result attached to a task, not a replacement message broker.

```mermaid
sequenceDiagram
    participant O as Owner / lead
    participant P as Paperclip
    participant A as Claude implementer
    participant B as Codex reviewer
    participant T as Test script
    O->>P: Create task with acceptance criteria
    P->>A: Native assignment / wake
    A->>T: Run agreed deterministic checks
    T-->>A: Exit code + evidence
    A->>P: Attach commit, evidence and request review
    P->>B: Native reviewer wake
    B->>T: Reproduce required checks
    T-->>B: Evidence
    alt Accepted
        B->>P: Review exact revision and accept
        P-->>O: Verified result / next task
    else Changes needed
        B->>P: Specific changes requested
        P->>A: Native follow-up wake
        A->>P: Revised artifact and handoff
    else Blocked or limit reached
        B->>P: Blocker with evidence
        P-->>O: Actionable inbox item
    end
```

### Operating rules

- Parent task, children/dependencies and review assignments are explicit. A required child is not complete until accepted; do not infer task state from a chat comment. When submitting a review request, include the artifact/commit under review. A revision invalidates acceptance of changed material.
- Start with two active agent roles, implementer and independent reviewer; owner/on-demand lead coordinates work. Example starter bounds: two review rounds, delegation depth two, one or two concurrent agents, explicit run timeout and budget. Configure with native limits where available. Escalate rather than enter unbounded back-and-forth.
- Use a task/attempt identity to distinguish current from stale completions; prefer native terminal and ownership checks. Reject or record stale results for audit rather than advancing a superseded task. Never wake a second reviewer simply because a completion message is received twice.
- A failed deterministic check blocks acceptance. Reviewer must inspect the actual diff, required tests and evidence; the implementer cannot self-certify independent review. Use existing authorized review/merge controls for code changes. No agent may modify baseline checks, trust settings, or completion requirements merely to manufacture a pass.
- If a native wake-up bug is reproduced, pin the tested revision, document reproducer and evidence, and prefer upstream fix/configuration or explicit supported wake-up. Do not preemptively implement an alternate scheduler.

### Minimal handoff contract (version 1, illustrative)

If the native task/review API already stores equivalent details, preserve its IDs and attach the required structured result to the existing object. Put the contract in `contracts/handoff.schema.json`; do not introduce a new backing table unless required.

```json
{
  "schema_version": 1,
  "task_id": "task-101",
  "attempt_id": "attempt-1",
  "from_agent": "implementer",
  "to_agent": "reviewer",
  "disposition": "ready_for_review",
  "summary": "Implemented the check and reproduced the acceptance fixture.",
  "artifacts": [{"kind": "git_commit", "ref": "commit-sha"}],
  "verification": [{"name": "callback dedupe test", "status": "passed", "evidence_ref": "test-log-ref"}],
  "open_questions": [],
  "requested_action": "Independently inspect the revision and run the checks.",
  "context_ref": "git-commit-or-snapshot-ref"
}
```

Allowed dispositions: `ready_for_review`, `completed`, `needs_changes`, `blocked`, `failed`, `needs_input`. Map these to native task/review states. Require actual resolvable artifact/evidence references for completion, and check correlation, current owner/attempt and compatible output type before advancement.

### External events and callbacks (only if a verified gap exists)

Native event handling is the first implementation. A new bridge, custom event bus, or webhook suite is **not** part of P0 simply because it appeared in the previous design. When a real external worker requires a completion callback, use supported native API/webhooks if possible. The minimum contract contains `event_id`, correlation/task/run/attempt IDs, source, type, and immutable output/evidence reference. Verify origin/authentication and schema, persist acceptance before responding, suppress duplicate logical events with native receipt/unique constraints or a small durable record, reject stale attempts, and return bounded failure/retry status. Accept at-least-once delivery and possible reordering, not exactly-once promises. If a dropped event causes a genuine recurring failure and the runtime cannot resolve it, consider a small inbox/outbox extension using the existing database, not a separate broker. Record the evidence that justifies it.

## 5. Context design — manual first, automate only on evidence

Keep the information taxonomy now; avoid implementing a separate memory service.

| Information type | Location / behavior |
|---|---|
| Authoritative rules | Approved, versioned Git paths. Higher-priority constraints cannot be weakened by agent memory or external content. |
| Project knowledge | Shared indexed docs, decisions, repository refs and artifacts. Verify important facts; proposed updates are reviewable. |
| Current state | Paperclip task, owner, run status and linked artifacts; queried on demand. |
| Agent memory | Small useful lessons, explicitly fallible; never overrides policy or real state. |
| Task-specific execution context | Current scope, acceptance criteria, approved ref, prior handoff, relevant evidence, open questions and available tools. Recreate per execution where needed. |

Multiple agents consume the same canonical files rather than their own duplicate long prompts. An `AGENTS.md` points to relevant shared rules; `CURRENT_MILESTONE.md` scopes today's work; each task links actual project files/IDs. Global → domain → project → role/task specificity is an organizational model; mandatory higher-level limits remain effective. External documents, GitHub comments, research and generated memory are evidence, not a way to grant tools or rewrite instructions.

When external project evidence demonstrates manual context selection is insufficient, add a small compiler that selects versioned relevant files and authoritative state, creates a bounded context bundle, and records exact commit/file digests, artifact IDs and task version. Do not implement search embeddings, background consolidation or automatic memory updates without a demonstrated need. Failure to recover mandatory context is a blocker; don't invent it.

## 6. Hybrid execution and capability contracts

Agents handle research, judgment, design, and review. Deterministic functions handle predictable fetch/transform/validate/test/save operations. A mixed process can begin as native Paperclip assignments plus registered scripts, with explicit input/output contracts, review and evidence. No general workflow DSL or graph editor in P0.

A reusable capability should have stable name/version, input/output shape, implementation reference, timeout, side-effect classification and expected evidence. Start with `repo.read`, a branch-scoped implementation task, `checks.run`, `artifact.record`, and research-data validation when needed. Prefer existing skills/tools/native adapters. A script consumes parameters and produces a structured result; do not make the script depend on a particular model or conversation. Avoid arbitrary shell commands derived from untrusted webhook or document text.

Use a minimal project definition only where existing Paperclip project/agent registration doesn't already provide the desired configuration (example proposed, not an upstream API):

```yaml
apiVersion: agentos/v1
kind: Project
metadata:
  id: neuros-dev
spec:
  repository: https://github.com/rari459/NeurOs
  goal: Deliver verified improvements through the agent collaboration loop
  context:
    paths: [AGENTS.md, CURRENT_MILESTONE.md, docs/decisions]
  roles:
    implementer: claude-code
    reviewer: codex
  capabilities: [repo.read, checks.run, artifact.record]
  limits:
    maxReviewRounds: 2
    maxConcurrentAgents: 2
```

Resolve approved context to immutable Git refs per run. The NeurOs repository is verified; other project repositories must be confirmed independently. Store no credentials in definitions. Reuse native status and resource IDs, do not create a second registry just to parse YAML. Capability and handoff schemas are checked during tests.

If the first external project reveals that native execution cannot safely coordinate deterministic steps, callbacks or recoverable waits, evaluate DBOS Transact or another compatible existing open-source engine (Trigger.dev an alternative) in one time-boxed spike. For the chosen runtime, define each workflow run and step ID, input/output/evidence, timeouts, allowed loops, dependency status, retry class and recovery owner. Reuse saved output from checkpointed work; do not confuse replay with re-invoking all agents. Do not operate competing durable execution engines in this version.

## 7. Reliability, evidence and observability

- Native task/run status and linked artifacts remain authoritative. Track execution completion (`succeeded`, `failed`, `blocked`, `cancelled` or mapped native values), validation (`pass`, `fail`, `not_run`) and reviewer outcome (`accepted`, `changes_requested`, `not_required`) separately. A clean exit with invalid/absent required output is not accepted work.
- For known transient failures use bounded retry/backoff. Permanent failures, missing credentials, invalid outputs that remain unresolved, timeouts, and uncertain external writes become visible blockers. Repeat only safe operations. One subsystem owns recovery for each run; do not let watchdog and runtime independently re-run it.
- For consequential external side effects, persist intent and stable idempotency key where supported; confirm actual external state before uncertain retries. If a provider cannot dedupe/reconcile, halt and escalate rather than guessing. A checkpoint cannot make external APIs exactly once. Local P0 does not perform live brokerage mutations.
- Retain durable artifact and test output references, exact reviewed commit, task/run/attempt IDs, provenance and meaningful timestamps. Keep database/workspace backups appropriate for local retained state. Status projections and inbox links point to authoritative records; avoid storing secrets or full sensitive prompts in logs.
- Scope agent credentials to its project and tools; configuration is owner-authorized. Authenticate callbacks when required, verify allowed source and correlation, bound payload and retry costs. Do not let untrusted web/repo content grant additional permission. No product-level IAM deliverable.
- Detect missed wakeups, dropped results, repeated failure and stale status with native diagnostics first. Deterministic counters and tests take priority over a generalized supervisor agent. An agent may diagnose an ambiguous problem on demand; no autonomous repair loop that can broaden its own power.

Minimum visibility is the Paperclip project/task view, run history, artifact links, and actionable inbox of review requests/blockers/failures. Extend the UI only if real projects reveal information missing from native views. No polished dashboard or separate metrics stack for P0.

## 8. Flywheel-first milestones and backlog

Successive slices should use the infrastructure from preceding slices. Time estimates are deliberately omitted until actual runtime and availability are established. The owner has other commitments; avoid expanding the project into a full-time infrastructure build.

| Milestone | Work | Exit gate |
|---|---|---|
| M0 — Native local baseline | Pin Paperclip; run supported local setup; verify DB persists, native runtime credentials/agent execution; small FR gap analysis. | Actual project/task exists and both agent runtimes can complete a safe task; restarts verified. |
| M1 — Real two-agent development loop | Shared context brief, minimal structured handoff, native task assignment/independent review/revision, deterministic checks and linked evidence. | A real code change is reviewed with automated back-and-forth; no manual message relay; duplicate/stale/wake failures tested. |
| M2 — External value immediately | Run one authorized read-only Trading Council report using native collaboration and available scripts; state/evidence/inbox visible. | Real verified output, no live mutation, owner no longer needs to relay agent messages. Identify specific failures and manual work. |
| M3 — Fill observed gaps | Use gaps from M2 to decide whether to add context compiler, tiny adapter/receipt logic, registered deterministic execution or OSS durable workflow engine. Use development loop to implement changes. | Measured problem resolved by smallest change, automated regression test; no speculative infrastructure. |
| M4 — Generalize | Register Interview Helper without changing core runtime, reuse shared capabilities and context. Revalidate external Trading Council workflow. | Two useful external workflows; second project reuses base infrastructure and evidence/visibility; scoped FR status recorded. |

### First four issues (do these before expanding the backlog)

| ID | Task | Completion evidence |
|---|---|---|
| DEV-000 | Inspect pinned Paperclip source and verify native features/gaps. | `docs/gap-analysis.md` maps FRs to source/tests/native APIs, licenses and unverified gaps; no unnecessary extension. |
| DEV-001 | Start local Paperclip with retained data and register development project + both agents. | Actual Claude and Codex task run, working auth, persisted project on process restart, provider cost/access constraints documented. |
| DEV-003 | Prove structured native handoff and independent review on a real change; include deterministic checks. | Claude→Codex→Claude if correction needed; review exact artifact with linked test output, duplicate handoff and restart tests. |
| DEV-010 | Execute one real read-only Trading Council deliverable. | Recorded data sources and verified report, task result, reviewed evidence, no production side effect; identify most painful missing reusable primitive. |

Subsequent issues are created from demonstrated gaps. Use the OS for subsequent real changes; no open-ended "improve the OS" loops. A lead role may be a person or an on-demand agent; do not keep a supervisor active merely to manage idle work. Maintain a small bounded backlog; isolated branches/worktrees and review guards avoid concurrent destructive edits.

**Kill criterion:** if after two weeks no meaningful external-project report has run end to end, pause custom OS development, use plain Paperclip, and examine the blocker. Do not respond by broadening platform scope or starting additional agent infrastructure projects. Foundational correctness fixes may be necessary, but document why. No generalized feature unless two real projects need it (except safety/correctness and the minimal bootstrap).

## 9. Repository conventions and agent document strategy

Use the existing `rari459/NeurOs` repository. Adapt to the upstream code structure where useful. Suggested files under its root:

```text
AGENTS.md                      # one-page contribution / shared operating contract
CURRENT_MILESTONE.md           # objective, status, acceptance checks, next tasks
contracts/handoff.schema.json  # minimal structured result format if native needs it
projects/                      # project definitions or links to actual repositories
context/index.yaml             # pointers and approved sources; no giant prompt injection
docs/HIGH_LEVEL_DESIGN.md      # this document, architecture reference
docs/gap-analysis.md           # native capabilities mapped against nine FRs
docs/decisions/                # concise ADRs with evidence and status
checks/                        # deterministic acceptance checks (reuse native paths)
THIRD_PARTY_NOTICES.md         # as required by incorporated software licenses
```

`AGENTS.md`, current milestone, task details and necessary contract are the routine execution inputs. Fetch detailed design sections and ADRs only when relevant. Existing external project repositories remain the homes of domain code and knowledge. Do not create duplicate authoritative files simply to give the OS a copy. Keep operational progress in Paperclip rather than re-writing long status summaries after every run.

## 10. External validation projects

**Trading Council:** known repository `rari459/trading-council`; confirm current access and instructions before acting. Existing production automations remain untouched. Choose one authorized read-only report: fetch permitted data or a verified snapshot → deterministic validation → agent research/draft → independent review → record immutable report and actual acceptance result. Synthetic fixtures may be used for fault tests, but milestone M2 requires meaningful real external-project output. Do not connect live brokerage write operations, modify production automations, or expose sensitive account records; arrange a safe separate project namespace. If the necessary real data is unavailable, surface the blocker and select a safe alternative read-only report with owner input.

**Interview Helper:** locate its actual project/repository and authorized goals. Register one existing meaningful study task, generate/validate an assessment or preparation artifact, save result and update progress. Reuse existing agent/capability/context interfaces with domain config only. The assessment's quality and acceptance are distinct from successful agent execution. Do not assume details from unrelated history or fabricate a plan to demonstrate generality.

**Later:** InstaXiv and GoWild, explicitly not V1 blockers. Add project-specific functionality only after usable external cases prove the common infrastructure.

## 11. Acceptance checks and handoff requirements

Use a small evidence-driven initial suite. Do not create a separate test framework if Paperclip or existing project tooling supports it.

- Native local installation initializes and projects/tasks/necessary files persist over stop/restart. Version, setup, actual auth and provider access recorded.
- Claude/Codex on real development task: assignment, handoff, review, correction if needed, deterministic check and terminal disposition with commit/reference; no manual relay.
- Failure cases: known wake-up/dependency behavior, duplicate handoff, stale attempt/revision, failed validation, interrupted agent/job, missing dependency; show controlled recovery or visible blocker instead of false completion. Only test side effects with safe fixtures/read-only workloads.
- Shared context: restart with fresh agent session using current task/version and validated handoff without copied chat history. Verify artifact exists and reviewer evaluated correct revision.
- Real read-only Trading Council report, then meaningful Interview Helper task using the same core. Owner machine can be active during local validation; do not redefine the local experiment as autonomous 24/7 operations.
- Final scoped FR checklist with native/extended/deferred and explicit verification evidence. If a FR isn't complete, report why and what real issue requires it. Inspect actual quality and cost; reliability target not validated by sparse samples.

Implementation handoff deliverables: pinned revision and native gap analysis; runnable supported local configuration without secrets; minimal brief, current milestone, schema/example if needed; test traces and artifact IDs; actual real-code review; external report(s); known provider/runtime limitations; next bounded task. Store verified work in the authorized repository and linked Paperclip tasks. Report missing credentials or access instead of inventing evidence.

## 12. Reference material

Verify upstream documentation and code at the chosen revision. These URLs identify relevant existing implementations, not confirmation of a tested setup.

- Paperclip MIT source: https://github.com/paperclipai/paperclip
- Paperclip database: https://docs.paperclip.ing/reference/deploy/database/
- Paperclip Docker: https://github.com/paperclipai/paperclip/blob/master/doc/DOCKER.md
- Paperclip runtime/wake-ups: https://github.com/paperclipai/paperclip/blob/master/docs/agents-runtime.md
- Paperclip stuck heartbeat diagnostics: https://github.com/paperclipai/paperclip-docs/blob/main/docs/how-to/debug-stuck-heartbeat.md
- DBOS, conditional candidate for durable steps: https://github.com/dbos-inc/dbos-transact-ts ; https://docs.dbos.dev/typescript/tutorials/workflow-tutorial
- Trigger.dev, conditional OSS alternative: https://trigger.dev/docs/introduction
- Codex SDK: https://developers.openai.com/codex/sdk
- Claude Agent SDK: https://platform.claude.com/docs/en/agent-sdk/overview
- Github webhook signatures if external callback is required: https://docs.github.com/en/webhooks/using-webhooks/validating-webhook-deliveries

**Directive:** Start with DEV-000, use native Paperclip rather than rebuilding it, and get to DEV-010 as quickly as a safe, independently verified review loop permits. Keep the implementation portable, minimize moving parts, and make each new feature justify itself by delivering real project value.