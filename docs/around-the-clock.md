# Around-the-clock readiness

The local flywheel has completed independent reviews. Trading Council has its own Paperclip project and an approved workflow map in NEU-10. No recurring routines are configured yet. Readiness requires proving that a recurring run can complete, recover, or raise an actionable blocker without someone watching the chat.

| Priority | Work | Acceptance check |
| --- | --- | --- |
| 1 | Fix automatic review wake recovery in NEU-9. | A revision submitted while the prior environment lease is closing reaches the independent reviewer after cleanup, with one reviewer run and no manual wake. A lease that never clears becomes an actionable blocker. |
| 2 | Run the first read-only Trading Council shadow routine in NEU-12 and verify it in NEU-13. | An occurrence creates a project-local task with pinned inputs, deterministic checks, an artifact, a durable checkpoint and an independent verdict. A fresh session can recover those records. |
| 3 | Define hourly and daily scheduling behavior. | Each routine has an owner, a timezone, a stable occurrence ID, an overlap rule and a missed-run policy. Test a duplicate trigger and downtime across a scheduled time. Use the same occurrence ID for retries and make catch-up bounded. |
| 4 | Establish an always-on Paperclip runtime. | Paperclip, PostgreSQL and the persistent artifact store start automatically after host reboot, without a desktop session or this chat. Health and a scheduled test run recover. Back up the database, artifacts and required keys and restore them into an isolated instance. |
| 5 | Handle provider limits and credentials without supervision. | Test expiry, provider unavailability and bounded retries. Confirm an exhausted account does not prevent independent eligible work from running. Test quota-aware selection for new pool tasks. Add cross-provider continuation only for work that can resume from a verified checkpoint with an eligible replacement and preserved review independence. |
| 6 | Make failures visible outside the host. | An external health check detects a stopped host. The owner can see missed runs, stale checkpoints, blocked reviews and repeated quota or auth failures in one place. Notify once per unresolved incident with the affected project and next action. Test alerts and delivery recovery. |

Start with NEU-9 and the NEU-12/NEU-13 routine verification. Decide the always-on host in parallel. Verify readiness through the targeted checks in the table. The owner removed the separate seven-day trial, and NEU-22 is cancelled. Trading Council's current authorization covers read-only operation.

The first assignments are live. On NEU-14, Claude submitted a missed-wake diagnosis from pinned Paperclip source, revised it after Codex review, and received final Codex approval on artifact 17d39bed-a11e-4568-94f3-038586e7a14a. The same environment lease condition skipped the reviewer wake on this task. A scoped manual wake resumed each review after cleanup. No native replay path was found in the reviewed source. NEU-9 still needs inspection of the pinned createWakeRecoveryDeferral branch, a regression with actual dispatch counted, and a verified runtime fix. No fix was approved or deployed.

On NEU-15, Codex prepared the manually triggered Trading Council routine configuration and Claude approved its settings against the pinned schema and public snapshot. The routine `65f737e9-a07b-4c81-ae6f-4fba47c6463a` is staged paused in the Trading Council project with zero triggers and zero runs. The pinned routine service creates an assigned issue without an execution review policy, so NEU-12 is held until the independent review gate is verified. Claude is investigating the native path in NEU-16 with Codex as reviewer.

NEU-16 now has an approved diagnosis. The manual routine route cannot install its own review policy before dispatch on this build, and a reviewed child alone does not enforce parent completion. NEU-23 is the isolated candidate to carry the policy into issue creation. The routine remains paused.

NEU-17 compares the pinned build with the open upstream [review wake fix](https://github.com/paperclipai/paperclip/pull/18510) and scopes a regression and compatible change. The upstream patch did not apply cleanly to the pinned version. NEU-18 covers the hourly and daily scheduling rules and their failure cases.

The Compose containers now use `unless-stopped`. A PostgreSQL custom-format backup restored successfully into a disposable container without networking. The restored database contained 16 issues, two projects, one routine, and the completed NEU-3 record. Artifact volume and key recovery, reboot without a desktop session, and an always-on host remain on NEU-19. NEU-20 tracks provider recovery and NEU-21 tracks off-host alerting.

NEU-17 and NEU-18 have submitted results for independent review. The Claude implementer now has a 12-turn, 180-second cap for development tasks after the previous six-turn setting repeatedly interrupted the NEU-17 analysis. NEU-23 initially stopped on missing pinned source. The board staged the requested server, shared types, DB schema, migrations and tests from the exact upstream Git commit and returned the isolated candidate to Codex. No runtime changes from either candidate have been deployed.

The owner requested monitored production operation with writes. Define the production write destinations and approval boundaries before activating them. Paperclip task, checkpoint and artifact writes already work. Repository publication and live brokerage actions are separate scopes. The Trading Council routine remains paused while NEU-23 addresses its review gate. NEU-21 is assigned to Claude, with Codex as reviewer, to specify and verify the monitoring path. Keep alert delivery in a test sink until a real destination is approved.

## Hourly local maintenance

Run `pwsh -NoProfile -File scripts/hourly-maintenance.ps1` on the local NeurOs checkout. It uses a read-only Paperclip lookup and at most one 30-second CLI probe per provider whose local agent has a quota-held task. It reports availability and leaves Paperclip's queued retries unchanged. The probe uses the same Linux service user as the dedicated Claude and Codex agents. It does not probe separately managed pool accounts.

The same command checks the existing `codex/paperclip-baseline` branch and pushes its committed work to the verified NeurOs GitHub origin only when the update is a fast-forward. Working files, other branches and agent workspaces are outside the sync. Use `-Quota` or `-Sync` to run only one part. The hourly check requires the local Codex scheduler and the Docker host to be running.

The hourly automation is active in the local Codex app. Initial verification found Codex available despite a current Paperclip quota hold, skipped Claude because it had no hold, and pushed and verified the checkpoint branch.

## Antigravity smoke test

On December 18, 2026, the [bundled provisioner](local-baseline.md#google-antigravity-runtime) verified and installed Google Antigravity 1.5.19 (Linux x64, build `1.5.19-4821414830800896`). Paperclip's environment test passed for the saved Google subscription and exact model `gemini-4-neon-low`. The native lifecycle retry made the dedicated pilot ready and its original queued [NEU-25](http://localhost:33101/NEU/issues/NEU-25) run proceeded.

Run `bf0d184a-9627-451c-98be-d868beb77b20` succeeded with exit code 0 and backend `acpx_runtime`. Its usage record names `gemini-4-neon-low`. NEU-25 is `done`, and the completion contract links to agent-authored comment `e5cd415a-ef1d-4602-9edb-19ee428fb2a0` with `NEUROS_ANTIGRAVITY_READY`. This validates one native task through the dedicated provider. Cross-provider routing is still limited to the existing Codex and Claude pool.

The board recovered the skipped design review wake on [NEU-24](http://localhost:33101/NEU/issues/NEU-24) once the prior lease cleared. Codex requested changes, and Paperclip reassigned the issue and started Claude run `5e24feb3-e3b4-4808-890c-975e1ad982fd`. Check the issue for a revised artifact and its independent review before sending another wake.
