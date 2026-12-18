# DEV-003 development flywheel pilot

Run after both Paperclip adapters complete their DEV-001 assignments and the instance persists the run evidence across restart. Assign the task through Paperclip with Claude as executor and Codex as the only native reviewer. Use an isolated NeurOs branch and provide both agents access to the same Git commits. Keep merge authority with the owner.

## First real change

Add a read-only command that verifies the pinned Paperclip service is ready. The command should fetch the local `/api/health` endpoint, expect HTTP success and JSON status `ok`, compare the public build commit to the documented pin for Compose, and fail promptly with a clear reason on timeout, malformed results or mismatched revision. A host startup that does not expose a commit may be checked for readiness separately. Document the command and its expected output.

The implementer should verify the ready, not-ready and wrong-commit cases using a local fixture or the running service. The reviewer should reproduce those checks, inspect the actual diff and verify that no credentials or private state are written out. Both agents should record exact Git revisions and command outcomes on the Paperclip issue.

## Native issue policy

Use this policy on issue creation, substituting the registered reviewer's actual agent ID.

```json
{
  "mode": "normal",
  "commentRequired": true,
  "stages": [
    {
      "type": "review",
      "participants": [{ "type": "agent", "agentId": "<codex-agent-id>" }]
    }
  ]
}
```

The executor submits by setting the issue to `done` and including the commit and check evidence. Paperclip should move the issue into `in_review` and wake the reviewer. The reviewer submits a decision in a single `PATCH /api/issues/{id}` with both `status` and `comment`. Use `done` to accept or `in_progress` to return a change request. Comment on the exact commit, including what was checked and what failed. The original executor should wake automatically after a change request. Ensure the reviewer checks the new SHA after revision.

Cap the pilot at two reviews. If the second review still fails or an action has an uncertain result, surface the issue to the owner and stop. The configured policy is a native single-stage review, so the pilot must verify how the review cap is enforced before relying on unattended use. A clean first submission can be accepted. Test the rejection path separately with a controlled fixture if needed.

If the next review wake is skipped while an earlier run releases its environment lease, inspect the issue's wake diagnostics. Wait for cleanup. Once the issue is still in review with the intended reviewer, no active execution and no recovery action, use one issue-scoped manual reviewer wake with a stable idempotency key for that revision. Record that intervention in the results.

## Evidence

Record issue and run IDs, state transitions, wake timing, exact commit SHAs, test evidence, and separate execution, validation and review verdicts. Check stale and duplicate submissions plus recovery after interruption. A completed run with a missing artifact or failing check cannot count as an accepted result. Record which behavior was observed and which remains untested.

## Recovering from a provider quota hold

The owner reports a five-hour quota window for these Claude and Codex accounts. Use it as an estimate for when to check availability. Provider messages can also describe other limits. Keep explicit provider reset timestamps and avoid launching runs while capacity is exhausted.

The pinned Paperclip version interprets a time-only reset such as `try again at 10:05 AM` with no time zone as UTC. A new rejection at or just after that interpreted clock time can roll the next retry forward by a full day. Compare the recorded retry with the first quota error and the owner's expected reset window.

1. Confirm capacity has returned with one small, read-only model call under the same runtime account. If it is still limited, keep the task held.
2. Inspect the issue's active run. If the work is running or queued, wait for that run. If the issue has a scheduled retry, use Paperclip's normal Retry action once.
3. If the promoted run is immediately cancelled with `provider_limit_wait` before provider work starts, verify the replacement run is still `scheduled_retry` and the same issue, assignee and review stage own it. Cancel only that parked run through `POST /api/heartbeat-runs/{runId}/cancel`. For an exact retry, call `POST /api/agents/{agentId}/wakeup` with `reason: "retry_failed_run"`, the failed review run's `failedRunId`, and a stable idempotency key. The source run carries the review context.
4. Inspect the resumed run and task verdict. If another provider limit is reported, stop manual retries and record the blocker. Keep Paperclip as the recovery owner.
