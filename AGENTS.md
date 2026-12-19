# NeurOs agent instructions

## Read first
Read [CURRENT_MILESTONE.md](CURRENT_MILESTONE.md), [docs/DESIGN_DELTA_V0_2.md](docs/DESIGN_DELTA_V0_2.md), your current assignment, and relevant contracts under `contracts/`. The v0.2 design delta takes precedence over [docs/HIGH_LEVEL_DESIGN.md](docs/HIGH_LEVEL_DESIGN.md).

## Objective
Build and maintain **NeurOs** as a standalone, versioned platform library (like CUDA for agentic workflows):
- **DBOS** owns repeatable, scheduled, checkpointed workflows.
- **Paperclip** owns open-ended tasks, code reviews, and the human inbox.
- **Projects** (such as Trading Council and Interview Helper) live in their own repositories, link NeurOs via `neuros.yaml`, and can still run standalone with the NeurOs service off.

## Repo layout
- `contracts/` — versioned JSON schemas (`manifest.schema.json`, `handoff.schema.json`, `state.schema.json`)
- `sdk/neuros/` — Python library (`workflow`, `step`, `agent`, `artifact`, `approval`, `call`)
- `cli/` — CLI (`neuros new|validate|run|register|status`, all supporting `--json`)
- `capabilities/` — reusable workflow steps shared by 2+ projects
- `templates/` — starter standalone project templates
- `deploy/` & `compose.yaml` — Postgres, DBOS, and Paperclip host setup
- `dashboard/` — local Paperclip queue management UI

## Working rules
- **No domain code in NeurOs.** Projects may depend on NeurOs; NeurOs never depends on a project.
- **Deterministic code first.** Code owns schedules, fetching, validation, retries, and unchanged-input skips; agents run only where judgment is required.
- **One owner per job.** DBOS owns repeatable workflow recovery; Paperclip owns open-ended task recovery and inbox visibility. Never let two systems retry the same job.
- **Standalone rule.** Domain logic in a project's `src/` never imports `neuros`. Every workflow must run locally via `neuros run <workflow>` with the NeurOs service off.
- **Scope rule.** Beyond the six SDK primitives (`workflow`, `step`, `agent`, `artifact`, `approval`, `call`), nothing enters the library until two real projects need it (essential contract/correctness fixes exempt).
- **Security & secrets.** Never commit secrets, credentials, account details, private reports, or local DB files to this public repository. No live brokerage writes.
- **Verification.** Require deterministic checks and independent review on the exact revision. Record execution, validation, and review outcomes separately.

## Self-Closing Flywheel Protocol
All three pooled agents (`NeurOs Lead`, `NeurOs Implementer`, and `NeurOs Reviewer`) have Paperclip issue-creation permissions and must keep the flywheel self-healing and context-preserving without human nudges:
0. **Canonical 1-page `PROJECT_STATE.md`:** Every project repo keeps a single 1-page `PROJECT_STATE.md` (<= 80 lines) at its root. `NeurOs Implementer` and `NeurOs Reviewer` read it first before coding/reviewing; `NeurOs Lead` updates and commits it to `main` on every milestone merge (recording merged SHAs, key modules/interfaces, conventions, and next milestone).
1. **Unblock by spawning a fix task:** If you hit a concrete tooling, environment, or dependency blocker that another task can solve, create a bounded `todo` subtask assigned to `NeurOs Implementer` referencing the blocked parent issue, then mark the parent `blocked` with a link to the fix task.
2. **Close the loop on resolution:** When you finish a fix subtask that was blocking a parent issue, comment on the parent issue and transition it back from `blocked` → `todo` (or `in_review`) so the next heartbeat picks it up automatically.
3. **Auto-handoff for review:** When implementation finishes on a branch with passing checks, assign or create a review task for `NeurOs Reviewer` citing the exact branch and commit SHA.
4. **Never stall on idle `in_review` or `todo`:** During heartbeat checks, claim any open `in_review` or `todo` issue assigned to your role rather than waiting for manual wakes. Only escalate to the human owner for true external blockers (missing credentials, billing/quota approval, or policy decisions).
