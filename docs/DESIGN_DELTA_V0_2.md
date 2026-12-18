# NeurOs design delta: v0.1 to v0.2

Dec 18, 2026 · Murari Bhimavarapu · **Status: Approved**

## Summary

NeurOs is a platform and standalone Python library that projects build on — the way applications build on CUDA. It has its own repo, a versioned contract (`neuros.yaml`), a thin SDK, a CLI, and a durable workflow runtime backed by DBOS alongside Paperclip.

This document amends [HIGH_LEVEL_DESIGN.md](HIGH_LEVEL_DESIGN.md) and takes precedence wherever the two disagree.

### Goals

1. **Reliable agentic workflows.** Schedulable, checkpointed, durable, linkable, and composable workflows backed by DBOS + PostgreSQL (with a zero-service local mode).
2. **Token efficiency.** Deterministic code owns orchestration, checks, retries, and unchanged-input skips; agents run only where judgment is required.

### Approved architectural decisions

- **NeurOs is a standalone library and repo.** Projects depend on NeurOs; NeurOs never depends on any project or carries domain code.
- **DBOS owns repeatable, scheduled workflows** (schedules, checkpoints, durability, retries, composition).
- **Paperclip owns open-ended work and the inbox** (feature development, reviews, and surfaced DBOS approvals/blockers/failures).
- **Each project owns its `neuros.yaml` manifest** at its own repo root with a pinned contract version (`neuros: "0.1"`).
- **One persistent host** running Docker Compose (PostgreSQL, DBOS, Paperclip).
- **Standalone guarantee:** Every project workflow runs locally by hand with the NeurOs service off.

## Public surface (v0.1 contract)

### CLI commands (all support `--json`)
- `neuros new <name>` — scaffold a standalone project from template
- `neuros validate` — validate `neuros.yaml`, schemas, and contract version
- `neuros run <workflow>` — run a workflow locally (no service required)
- `neuros register` — diff and register project + schedules (with approval gate)
- `neuros status` — inspect running, blocked, failed, or waiting runs and token metrics

### Python SDK primitives
- `workflow` — declare a durable, checkpointed workflow
- `step` — deterministic code step (checkpointed)
- `agent` — bounded model/agent step with schema validation, input-hash skip, and token accounting
- `artifact` — durable typed output record linked to run/inputs
- `approval` — durable pause/wait surfaced to the Paperclip inbox
- `call` — invoke another workflow (same project or linked project, version-pinned)

## Build order

1. **Host setup:** PostgreSQL + DBOS + Paperclip with verified persistence and backup/restore.
2. **Contract + thin Python SDK + CLI:** `contracts/`, `sdk/`, `cli/` (`validate`, `run`, `register`, `status`), DBOS → Paperclip inbox link, and crash-resume test.
3. **Link Trading Council (Level 2):** Token baseline, `neuros.yaml`, DBOS-scheduled read-only daily report, 0-token unchanged-input skip, standalone test.
4. **Paperclip build loop:** Close skipped-reviewer-wake gap (`NEU-9`/`NEU-17`).
5. **Link Interview Helper:** Onboard in under 30 minutes with zero NeurOs core changes.
6. **Composition & shared capabilities:** `approval`, `call`, and `capabilities/` extracted from patterns both projects need.
7. **Scaffolding:** `neuros new` and `templates/`.
