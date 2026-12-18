# Current milestone

M0 is in progress. The owner authorized implementation and requested ongoing GitHub checkpoints on December 17, 2026. Pause custom development if no meaningful external report has run end to end by December 31, 2026.

- DEV-000 completed the [pinned source assessment](docs/gap-analysis.md). Local behavioral tests are tracked under DEV-001 and DEV-003.
- DEV-001 is in progress. PostgreSQL 17.12 returned the test marker `neuros-m0` from the named volume after a Docker container restart. The loopback smoke DB uses trust authentication. The retained Compose profile uses password authentication and internal database networking.
- Claude Code 2.1.304 and Codex CLI 0.177.4 both completed a one-turn host model call and returned their expected markers. Adapter-level execution, tool access, billing and quotas remain open.
- The isolated npm cache resolved the initial lock failure. Paperclip v2026.1214.0 applied 519 migrations and returned `status: ok` with external PostgreSQL at `http://127.0.0.1:33100`. The packaged host instance reported the NeurOs working directory's commit in health. Verify the package version for this route. The verified standalone Node v24.15.0 binary is available locally for a restart with the newer dependency floor.
- Created the NeurOs development project and both native local agents. NEU-1 passed after setting Claude's adapter engine to `cli`. The bundled ACP lane had refused the default model because its Claude executable was too old. Native retry run `6da9122b-3c5c-4741-a771-5017e873787c` succeeded, the expected marker comment exists, and the issue reached `done`. Submitting the same retry idempotency key twice returned the same receipt and one Claude retry run.
- NEU-2 is blocked. The default Codex ACP model `gpt-6.2-astra` failed under the bundled runtime with `model_not_supported`. The host CLI lane failed on a Windows `EPERM` linking the managed Codex auth file. The ACP run with `gpt-6-sol` emitted no events after adapter invocation and exceeded the three-minute smoke budget. It was cancelled through the board API, run `9d41e6de-5263-4eb3-9009-7da228f8e0bf`. The host instance also logged project-tools MCP schema conversion errors. The link between those errors and the stall is unproven.
- The digest-pinned Compose profile is live at `http://localhost:33101`. Anonymous health reported authenticated mode, status `ok` and the exact Paperclip commit. The database probe returned `retained-compose-m0` after restarting the Compose database, and Paperclip health recovered. This is a separate instance with its own database and no configured provider sessions.
- After stopping the host server, PostgreSQL still returned both issue rows and the successful Claude and cancelled Codex run records. The restart under Node v24.15.0 passed the startup doctor checks and connected to PostgreSQL. The restarted host returned HTTP health ok. Fetching NEU-1 through the issue and comments APIs recovered its done status, expected marker and Node version. NEU-2 remained in progress without its marker after run cancellation. Linux Compose includes Codex CLI 0.174.0 and Claude Code 2.1.337. The Linux service-user Codex CLI reports a ChatGPT login. An ephemeral read-only invocation returned NEUROS_LINUX_CODEX_READY and exited 0. Linux Claude reports a Claude Pro login and returned NEUROS_LINUX_CLAUDE_READY in a one-turn check. The owner claimed Linux Paperclip and its NeurOs company exists. Both providers are authenticated.
- Both pilot agents were configured with a monthly Paperclip budget of 500 cents. This is an application setting. Remaining provider subscription quota and actual billing were not verified.

After restart, two Windows Codex runs exited successfully but reported that their task updates could not reach the host API. The check returned Node v24.15.0. NEU-2 never reached done. The board paused the Windows reviewer to stop repeat attempts and recorded the blocker on NEU-2. Linux login and inference passed independently; its assigned-task verification is pending.

The Linux Codex reviewer independently inspected commit 9840454eb432f3814c6544957e1ca6b3d093ac1d in the isolated checkout. It approved the origin configuration, confirmed the exact commit, and reported a passing git diff --check. This was a direct CLI static review. Native issue assignment, automatic wake and recorded review disposition remain pending.

Linux board provisioning completed. The existing NeurOs company now has a development project and two dedicated agents. The Linux reviewer issue NEU-1 (a208e165-e942-4897-908f-31b8bb4dd456, run 576f5b58-0839-4a46-97aa-2b4994054c1d) and implementer issue NEU-2 (0559fd4c-fa7a-47bf-86da-76c57a0ec7da, run 1b19c532-23e4-4891-a369-bd5e0fa03c66) both reached done with their authenticated agent comment, expected marker and node version. Both issue statuses and marker comments persisted across the Compose service restart. M0 is verified on Linux.

## Next bounded action

Use the authenticated Linux Compose instance to isolate the Windows symlink failure. DEV-003 is assigned as Linux Paperclip issue NEU-3 (20535930-e37d-474b-b425-08b47ba754c1). The native policy has one Codex review stage. Watch for Claude submission, automatic reviewer wake and an exact-SHA verdict before advancing. The isolated pilot checkout is on the persistent Linux volume at /paperclip/neuros/review-pilot. Run the DEV-001 marker task and check that the task comment and terminal status persist. Verify each provider through Paperclip before relying on the review loop. The successful host Claude run remains useful evidence. Both adapters must pass on the chosen pilot instance before starting [the native review pilot](docs/flywheel-pilot.md).

## After M0

- DEV-003 / M1: real code change with deterministic checks, independent native review, revision wake when needed, and duplicate/stale/interruption evidence. See the verification sequence in the baseline guide.
- DEV-010 / M2: meaningful authorized read-only Trading Council report with durable evidence and independent review.
- M3: address demonstrated gaps with the smallest justified changes.
- M4: reuse the same core for a meaningful Interview Helper task.

See [agent handoff](docs/AGENT_HANDOFF.md) for how to resume and record evidence.
