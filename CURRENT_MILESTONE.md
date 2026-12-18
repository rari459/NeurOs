# Current milestone

M0 is in progress. The owner authorized implementation and requested ongoing GitHub checkpoints on December 17, 2026. Pause custom development if no meaningful external report has run end to end by December 31, 2026.

- DEV-000 completed the [pinned source assessment](docs/gap-analysis.md). Local behavioral tests are tracked under DEV-001 and DEV-003.
- DEV-001 is in progress. PostgreSQL 17.12 returned the test marker `neuros-m0` from the named volume after a Docker container restart. The loopback smoke DB uses trust authentication. The retained Compose profile uses password authentication and internal database networking.
- Claude Code 2.1.304 and Codex CLI 0.177.4 both completed a one-turn host model call and returned their expected markers. Adapter-level execution, tool access, billing and quotas remain open.
- The isolated npm cache resolved the initial lock failure. Paperclip v2026.1214.0 applied 519 migrations and returned `status: ok` with external PostgreSQL at `http://127.0.0.1:33100`. The packaged host instance reported the NeurOs working directory's commit in health. Verify the package version for this route. The verified standalone Node v24.15.0 binary is available locally for a restart with the newer dependency floor.
- Created the NeurOs development project and both native local agents. NEU-1 passed after setting Claude's adapter engine to `cli`. The bundled ACP lane had refused the default model because its Claude executable was too old. Native retry run `6da9122b-3c5c-4741-a771-5017e873787c` succeeded, the expected marker comment exists, and the issue reached `done`. Submitting the same retry idempotency key twice returned the same receipt and one Claude retry run.
- NEU-2 is under diagnosis. The default Codex ACP model `gpt-6.2-astra` failed under the bundled runtime with `model_not_supported`. The host CLI lane then failed on a Windows `EPERM` linking the managed Codex auth file. The next bounded retry uses the native ACP lane and explicitly requests `gpt-6-sol` with the same account.
- The digest-pinned authenticated Compose profile passes configuration validation. Its image download is still in progress.

## Next bounded action

Inspect NEU-2 for the requested task comment, deterministic check and final run status. Confirm both issues survive a Paperclip restart. If the runs verify, start [the native review pilot](docs/flywheel-pilot.md).

## After M0

- DEV-003 / M1: real code change with deterministic checks, independent native review, revision wake when needed, and duplicate/stale/interruption evidence. See the verification sequence in the baseline guide.
- DEV-010 / M2: meaningful authorized read-only Trading Council report with durable evidence and independent review.
- M3: address demonstrated gaps with the smallest justified changes.
- M4: reuse the same core for a meaningful Interview Helper task.

See [agent handoff](docs/AGENT_HANDOFF.md) for how to resume and record evidence.
