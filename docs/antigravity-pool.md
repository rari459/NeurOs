# Antigravity connection pool candidate

No upstream pool fix was found on December 18, 2026. [Upstream master at c2b219d](https://github.com/paperclipai/paperclip/blob/c2b219dfe1e7106470863bbb1814f3ac79f94634/packages/shared/src/ai-connection-router.ts) still accepts only Claude and Grok ACP members. [The pool guide](https://docs.paperclip.ing/experimental/task-pinned-ai-routing/) also omits Google. Standalone Antigravity already completed NEU-25.

The [candidate patch](../patches/paperclip/antigravity-connection-pool.patch) applies to the MIT-licensed Paperclip source pinned by NeurOs at `39ab339c76103f7731d7c6a9e81910985f3516a5`. Apply it in a separate Paperclip checkout.

```sh
git apply --check /path/to/NeurOs/patches/paperclip/antigravity-connection-pool.patch
git apply /path/to/NeurOs/patches/paperclip/antigravity-connection-pool.patch
pnpm exec vitest run server/src/__tests__/ai-connection-router.test.ts
```

The patch admits Google connections through the Antigravity harness on Paperclip Runner. Pool setup requires an explicit Google model from the selected account. Follow-ups retain the account and harness chosen on the first run. The candidate reuses Paperclip's existing access checks and the router plugin contract. Google usage reporting is still unavailable through the pool usage service.

## Verification

- The patch applied cleanly to the pinned source. Shared and UI TypeScript checks passed with the pinned source fixture and generated Storybook catalog available.
- All 35 server routing tests passed in a network-disabled Linux container with a fresh embedded PostgreSQL database. The new integration test used fixture connections for Codex, Claude and a Google subscription. Three new task keys rotated through all three members. Each follow-up retained its member and binding, and none advanced the rotation cursor. The test also rejected a mismatched Google harness and a legacy adapter.
- The optional UI replay-masking suite could not load a Node built-in in the image's browser transform. The stock image reproduced the same error. The server routing test passed independently of that UI suite.
- These checks exercised pool allocation and persistence with fixture accounts. At the time of the initial fixture run, live inference and independent review were pending. The live Codex and Claude pool was still enabled in usage-aware mode at revision 2 after the checks.

## Handoff

The candidate is isolated from the live pool. For live acceptance, use a fresh Paperclip instance with independent database and app volumes, install the router and connect test accounts for all three providers. Run one marker issue per provider in a round-robin pool, then follow up on each issue. Verify the six completed runs, their actual provider backends and account pins, and the agent-authored marker comments before considering a deployment. Keep authentication data and raw run logs local.

## Independent review and circular routing

Claude Code independently reviewed revision `b31c0bd` and requested changes. The revisions on this branch enforce Google harness compatibility on both new and persisted allocations, checks model ID syntax, rejects a separate Google effort override, and extends the regression to existing pins after a pool reorder and model edit. Google model entitlement is still decided by the provider at run time.

The isolated router uses the requested member order `Antigravity → Codex → Claude → Antigravity`. In usage-aware mode it preserves circular order among eligible members, even when Google exposes no usage reading. A measured quota limit or a recorded cooldown after a provider quota failure skips that member on the next allocation. Google uses recorded Antigravity ACP refusals for the same agent and grant. A refusal with no reported reset suppresses new allocations to that account for one hour. This estimate is not evidence the provider has reset. A task with an existing pin keeps its provider and waits if its account is exhausted. If every member is blocked, Paperclip defers allocation.

## Isolated instance

Port 33102 uses a separate Compose project and fresh named volumes. Set `NEUROS_PAPERCLIP_PORT=33102` in a private environment file with three independent secrets, following the [baseline setup](local-baseline.md#compose-alternative). Build the candidate from this checkout with the public reference router package directory from [commit 8084c639](https://github.com/paperclipai/paperclip/tree/8084c639f4797ee6c887ffb0605f57f63bf31f59).

```powershell
docker build --build-context "reference-router=$routerSource" -f deploy/antigravity-pool/Dockerfile -t neuros-paperclip-antigravity-pool:isolated .
docker compose --project-name neuros-antigravity-pool --env-file $testSecrets -f compose.yaml -f deploy/antigravity-pool/compose.override.yaml up -d
Invoke-RestMethod http://localhost:33102/api/health
```

Use only the test instance to enable experimental routing, install the local plugin from `/opt/neuros/router`, and provision Antigravity. Connect each subscription through the test company's Plugins page. Configure the enabled usage-aware pool at a 100% threshold with Antigravity first, Codex second and Claude third. Use the verified standalone Antigravity model and a model enabled on each test subscription. Keep idle wakes disabled and use one concurrent run on the test agent. Record a first task per provider, a wraparound task, and one follow-up per provider.

## Claude review closeout

Claude Code initially requested changes, then approved the final review delta at `a9ac34b428e697f8aaf97fec9e00dfa9318ee9b5` with no remaining patch-level blockers. That approval followed revisions for saved-model pinning, quota evidence, and a bounded hold when there is no reported reset. It did not verify live providers. The isolated router passed 53 tests, including rotation, wraparound, quota skips, and pinned follow-up behavior.

The candidate image is running on port 33102 in Compose project `neuros-antigravity-pool`, with fresh database and Paperclip volumes. Health passed and the Antigravity 1.5.19 runtime verified as the isolated service user. The instance is waiting for its first board claim and the three subscription connections. No live test task has run. The live pool on port 33101 was verified separately as enabled at revision 2 with Codex and Claude.

All 35 server routing tests also passed on the reviewed revision. The integration fixture rotated three provider bindings, kept the original account and model across follow-ups and a pool edit, and surfaced a saved Google quota refusal with no reset as a one-hour skip signal. These tests used an isolated, network-disabled container and fixture credentials. Live acceptance remains blocked on sign-in at http://localhost:33102.

## Python runtime for the NeurOs SDK

The stock image ships Python 3.13 without `pip`, `venv` or `ensurepip`, so `python3 -m pip` fails and the v0.2 SDK cannot be tested inside the runner. The candidate Dockerfile installs `python3-pip` and `python3-venv` and creates `/opt/neuros/venv`. It pins `dbos`, `pyyaml`, `jsonschema` and `pytest` through build arguments. The venv is owned by the `node` runtime user and is first on `PATH`. Debian marks system Python as externally managed, so keep packages in that venv.

Rebuild with the same command as above, then recreate the service so it uses the new image:

```sh
docker build --build-context "reference-router=$routerSource" -f deploy/antigravity-pool/Dockerfile -t neuros-paperclip-antigravity-pool:isolated .
docker compose --project-name neuros-antigravity-pool --env-file $testSecrets -f compose.yaml -f deploy/antigravity-pool/compose.override.yaml up -d --force-recreate paperclip
docker compose --project-name neuros-antigravity-pool exec paperclip python -c "import dbos; print(dbos.__version__)"
```

For the main instance, set `NEUROS_PAPERCLIP_IMAGE=neuros-paperclip-antigravity-pool:isolated` in its private environment file before running `up -d --force-recreate paperclip`. Inside the runner, run the SDK tests from a checkout with `python -m pytest`. Override a pin with `--build-arg NEUROS_DBOS_VERSION=<version>`. The build fails if any pinned module cannot be imported.

## Production rollout

Production uses one authenticated Paperclip instance on port 33101. The owner authorized deploying the reviewed patch with the existing database and application volumes. A private database dump and application archive were captured before the rollout. The original router worker was saved for rollback. The production agent retained its existing pool, assignments, saved accounts, and task pins. The only pool is enabled in usage-aware mode at revision 3, with Antigravity, Codex and Claude in that order and the existing 90% threshold.

| Provider | Production task | Successful run | Backend |
| --- | --- | --- | --- |
| Antigravity | NEU-37 | `d6a0d1af-8096-4850-bbd0-6dcb1703058e` | `acpx_runtime` |
| Codex | NEU-41 | `0aba2bb3-7a87-4aca-9f69-a46cca4b24b0` | `codex_app_server` |
| Claude | NEU-35 | `1cc47580-7a5f-41f3-9e21-d4ddbe447376` | `acpx_runtime` |

The production task pins advanced from Antigravity to Claude while Codex reported usage above the configured threshold. After the reset, Codex was eligible again. The local board client submitted NEU-41, Paperclip selected Codex, and the agent posted the requested completion marker. The deployed image also passed all 53 router tests with fixture hard limits and cooldowns. No account was deliberately drained to exhaustion.

For task intake, attach a write-enabled [Paperclip Assistant connection](https://docs.paperclip.ing/experimental/assistant-connections/) to a compatible external assistant and use `paperclip_create_task`. The Paperclip host advertises `paperclip:write`. Use the existing pooled agent as the assignee for automatic routing. An unassigned task stays on the board until assigned. Authorizing an external assistant to submit work is separate from the subscription saved for Paperclip to execute work.

The production image tag is `neuros-paperclip-antigravity-pool:724cf4d`. It contains the same reviewed routing worker and the pinned NeurOs Python environment from the current deployment recipe. The app was recreated without interrupting a queued or running task, the service user imported DBOS and the pinned dependencies, and Paperclip health returned ready on the original volumes. The Dockerfile now normalizes both patch files before applying them so Windows CRLF checkouts build without changing the patch contents.
