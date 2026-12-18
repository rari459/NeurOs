# Agent handoff and quota continuity

## Purpose
Allow another agent or a fresh session to resume verified work without replaying a conversation or requiring the owner to relay messages. This file describes a manual bootstrap protocol; it is not an implemented automated flywheel.

## Resume checkpoint

- Canonical repository: https://github.com/rari459/NeurOs.
- Implementation branch: codex/paperclip-baseline. Open draft PR: https://github.com/rari459/NeurOs/pull/1.
- Scope: the owner authorized implementation and ongoing checkpoints. Start with CURRENT_MILESTONE.md and its linked setup and verification guide.
- Source pin: Paperclip v2026.1214.0 at 39ab339c76103f7731d7c6a9e81910985f3516a5.
- No live brokerage writes or changes to production automations are in scope.
## Checkpoint before yielding
Use the authoritative Paperclip task once available. During bootstrap, update CURRENT_MILESTONE.md with concise facts and links. Include:
1. Current assignment, scope, acceptance criteria and owner authorization boundaries.
2. Repository, branch, exact commit under review, and any uncommitted work that must be preserved.
3. Pinned upstream revision and context references.
4. What actually changed, artifact paths/IDs and test commands/results/evidence.
5. Execution, validation and independent review outcomes separately.
6. Blockers, missing credentials/access, uncertainties and any in-flight process/task/attempt IDs.
7. Retry/review budget already consumed, recovery owner and any action whose result is uncertain.
8. One bounded next action and explicit stop conditions.

Never store tokens, session files, private prompts or account data here. Reference an approved private location when necessary. Commit/push authorized non-sensitive checkpoint changes; do not report unpublished work as remotely available.

## Resuming agent
Read the latest owner instruction, AGENTS.md and CURRENT_MILESTONE.md. Inspect Git state and authoritative task/run records; verify referenced artifacts exist and match the reviewed revision. Do not repeat a potentially consequential action merely because a prior agent stopped. If required context, permissions or evidence is missing, surface that specific blocker.

## Target automated flywheel
Native assignment → implementer change → deterministic checks → typed handoff with immutable references → independent reviewer → acceptance, bounded revision, or actionable blocker. Verify native wake-up, duplicate/stale completion and restart behavior. Add a handoff schema only if native fields are insufficient, and add infrastructure only for observed gaps.
