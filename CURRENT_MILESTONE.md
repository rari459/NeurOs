# Current milestone

M0 is in progress. The owner authorized implementation and requested ongoing GitHub checkpoints on December 17, 2026. Pause custom development if no meaningful external report has run end to end by December 31, 2026.

- DEV-000 completed the [pinned source assessment](docs/gap-analysis.md). Local behavioral tests are tracked under DEV-001 and DEV-003.
- DEV-001 is in progress. Docker Desktop was started. PostgreSQL 17.12 is accepting connections in an isolated, loopback-only smoke container with a named volume. The smoke database uses trust authentication and is for this single-user bootstrap only. Use the password-based instance in the [local baseline guide](docs/local-baseline.md) for retained work.
- Host Node v24.13.1 meets the pinned release requirement. Claude Code 2.1.304 and Codex CLI 0.177.4 both reported logged-in sessions. Model execution, tool access, billing and quotas remain unverified.
- The first pinned npm launch failed with ECOMPROMISED (cache lock). A retry with a dedicated cache is underway. No Paperclip issue, run or review evidence has been established yet.

## Next bounded action

Complete the pinned Paperclip launch and confirm the health endpoint and external PostgreSQL mode. Then provision NeurOs and execute one safe assignment through each native adapter. Record live evidence and confirm persistence before moving the milestone.

## After M0

- DEV-003 / M1: real code change with deterministic checks, independent native review, revision wake when needed, and duplicate/stale/interruption evidence. See the verification sequence in the baseline guide.
- DEV-010 / M2: meaningful authorized read-only Trading Council report with durable evidence and independent review.
- M3: address demonstrated gaps with the smallest justified changes.
- M4: reuse the same core for a meaningful Interview Helper task.

See [agent handoff](docs/AGENT_HANDOFF.md) for how to resume and record evidence.
