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
| 7 | Pass a read-only soak test before relying on recurring runs. | Run the hourly and daily shadow schedules for seven consecutive days. Record occurrences expected, completed, recovered and escalated, manual interventions and provider cost where reported. Include one deliberate restart, one interrupted run and one unavailable-provider case. Require no silent misses, duplicate logical results or unreviewed accepted artifacts. |

Start with NEU-9 and the NEU-12/NEU-13 shadow path. Decide the always-on host in parallel. Production activation is a separate decision once the shadow evidence supports it. The Trading Council pilot is limited to read-only operation.
