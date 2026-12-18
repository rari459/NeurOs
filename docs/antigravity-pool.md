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
- These checks exercised pool allocation and persistence with fixture accounts. A three-provider run with live subscriptions and an independent review of this patch remain pending. The live Codex and Claude pool was still enabled in usage-aware mode at revision 2 after the checks.

## Handoff

The candidate is isolated from the live pool. For live acceptance, use a fresh Paperclip instance with independent database and app volumes, install the router and connect test accounts for all three providers. Run one marker issue per provider in a round-robin pool, then follow up on each issue. Verify the six completed runs, their actual provider backends and account pins, and the agent-authored marker comments before considering a deployment. Keep authentication data and raw run logs local.
