# DEV-000 · Paperclip source assessment

Paperclip [v2026.1214.0](https://github.com/paperclipai/paperclip/releases/tag/v2026.1214.0) is pinned to commit `39ab339c76103f7731d7c6a9e81910985f3516a5`. The tag's checked-out root [LICENSE](https://github.com/paperclipai/paperclip/blob/39ab339c76103f7731d7c6a9e81910985f3516a5/LICENSE) is MIT. NeurOs links to upstream and does not vendor its code. The matching npm version resolves on the public registry.

Paths in this table are relative to that pinned source. Test names describe inspected upstream coverage. Record actual local outcomes separately.

| Requirement | Native evidence | Local acceptance still needed |
| --- | --- | --- |
| FR-01 Projects | `server/src/routes/projects.ts`, `server/src/__tests__/project-repositories-persistence.test.ts` | Register NeurOs and later onboard a second external project through the same interfaces. |
| FR-02 Runtimes | `packages/adapters/claude-local/src/server/index.ts`, `packages/adapters/codex-local/src/server/index.ts` and their `server/test.ts` probes | Run a real assigned task with each adapter. Measure access, quota and reported usage. |
| FR-03 Context | `server/src/__tests__/heartbeat-context-summary.test.ts`, `server/src/__tests__/heartbeat-referenced-projects.test.ts`; NeurOs versioned files in Git | Resume in a fresh session using the task and an immutable Git reference. |
| FR-04 Hybrid execution | `server/src/routes/routines.ts`, `server/src/services/issue-execution-policy.ts` | Run native assignment plus a deterministic repository check; exercise interruption and recovery. External callbacks are deferred pending need. |
| FR-05 Collaboration | `docs/guides/execution-policy.md`, `server/src/__tests__/issue-execution-policy-routes.test.ts`, `server/src/__tests__/heartbeat-dependency-native-wakes.test.ts` | Assign Claude as executor and Codex as independent reviewer. Verify automatic rejection, revision and acceptance wakes. |
| FR-06 Reuse | `server/src/__tests__/project-skill-sources.test.ts`, `server/src/__tests__/plugin-managed-routines.test.ts` | Reuse a real capability across two projects. Start with repository scripts and native adapter tools. |
| FR-07 Recovery | `server/src/__tests__/heartbeat-restart-claim-lapse.test.ts`, `server/src/services/native-runtime/native-execution-policy-review-stage-race.test.ts` | Verify duplicate/stale submissions and restart behavior in the actual workflow. |
| FR-09 Evidence | `server/src/services/artifact-review-documents.ts`, `server/src/__tests__/artifact-review-document-routes.test.ts`, `server/src/__tests__/issue-execution-policy-persistence.test.ts` | Link the exact Git revision and check output to the task and show that a fresh session can retrieve them. |
| FR-10 Visibility | `server/src/routes/attention.ts`, `server/src/__tests__/heartbeat-list.test.ts` | Verify project, run history, review and blocker visibility in the running instance. |

Use the [pinned upstream CLI setup](https://github.com/paperclipai/paperclip/blob/39ab339c76103f7731d7c6a9e81910985f3516a5/README.md) on the host so local adapters can access the installed CLIs. Use an isolated Paperclip data directory and a dedicated PostgreSQL volume with loopback-only ports. The [upstream Docker guide](https://github.com/paperclipai/paperclip/blob/39ab339c76103f7731d7c6a9e81910985f3516a5/doc/DOCKER.md) describes the fully containerized alternative.

Start DEV-003 with a native issue execution policy containing one independent review stage. Store the exact revision and evidence in native issue comments or artifacts. Verify that native state moves through review and changes requested and that the implementer wakes again. Bound the experiment to two review rounds in the task brief and inspect whether the pinned runtime can enforce that bound. Add a structured handoff extension only if the exercise exposes a specific gap.
