# Current milestone

M0 is in progress. The owner authorized implementation and requested ongoing GitHub checkpoints on December 17, 2026. Pause custom development if no meaningful external report has run end to end by December 31, 2026.

- DEV-000 completed the [pinned source assessment](docs/gap-analysis.md). Local behavioral tests are tracked under DEV-001 and DEV-003.
- DEV-001 is in progress. PostgreSQL 17.12 returned the test marker `neuros-m0` from the named volume after a Docker container restart. The loopback smoke DB uses trust authentication. The retained Compose profile uses password authentication and internal database networking.
- Claude Code 2.1.304 and Codex CLI 0.177.4 both completed a one-turn host model call and returned their expected markers. Adapter-level execution, tool access, billing and quotas remain open.
- The host launch hit an npm cache lock. Retrying with an isolated cache progressed to downloading the server package. Node v24.13.1 meets the source floor, but npm resolved packages that require Node v24.15 or newer on the Node 24 line.
- The digest-pinned Compose profile passes configuration validation. The pinned Paperclip image is downloading. Paperclip health, migration, project registration, adapter runs and review are pending.

## Next bounded action

Complete the pinned Paperclip launch and confirm the health endpoint and external PostgreSQL mode. Then provision NeurOs and execute one safe assignment through each native adapter. Record live evidence and confirm persistence before moving the milestone.

## After M0

- DEV-003 / M1: real code change with deterministic checks, independent native review, revision wake when needed, and duplicate/stale/interruption evidence. See the verification sequence in the baseline guide.
- DEV-010 / M2: meaningful authorized read-only Trading Council report with durable evidence and independent review.
- M3: address demonstrated gaps with the smallest justified changes.
- M4: reuse the same core for a meaningful Interview Helper task.

See [agent handoff](docs/AGENT_HANDOFF.md) for how to resume and record evidence.
