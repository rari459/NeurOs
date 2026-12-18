# NeurOs local Paperclip baseline

Use host Node 24.15 or newer on the Node 24 line, Docker with its Linux engine running, and working host Claude Code and Codex CLIs. The pinned source declares Node 24.11 as its minimum, but some dependencies resolved by the npm package require 24.15 or newer. The host installation lets Paperclip use local adapter sessions. Run the commands from PowerShell in the NeurOs checkout.

For a fresh retained database, create a private password and supply it for the container and Paperclip process. Keep the password outside Git and keep the same volume and password across restarts. Use a URL-safe random password.

```powershell
# Load POSTGRES_PASSWORD from your private environment first.
if (-not $env:POSTGRES_PASSWORD) { throw 'Set POSTGRES_PASSWORD first.' }
docker run --detach --name neuros-paperclip-postgres --publish 127.0.0.1:55432:5432 --mount source=neuros-paperclip-postgres,target=/var/lib/postgresql/data --env POSTGRES_USER=paperclip --env POSTGRES_DB=paperclip --env POSTGRES_PASSWORD postgres:17-alpine
docker exec neuros-paperclip-postgres pg_isready -U paperclip -d paperclip
```

The container creation is a one-time step. Use `docker start neuros-paperclip-postgres` to resume it. If the initial verification container `neuros-paperclip-db` occupies port 55432, stop it before starting the fresh retained instance or use another loopback port and update the URL. Preserve the old volume if it already contains evidence.

```powershell
$env:DATABASE_URL = "postgres://paperclip:$($env:POSTGRES_PASSWORD)@127.0.0.1:55432/paperclip"
$env:PORT = '33100'
$pcData = Join-Path $env:LOCALAPPDATA 'NeurOs/paperclip'
$pcCache = Join-Path $env:LOCALAPPDATA 'NeurOs/npm-cache'
npx --cache $pcCache --registry https://registry.npmjs.org --yes paperclipai@2026.1214.0 onboard --yes --no-install-service --bind loopback --data-dir $pcData
```

On subsequent starts, use the same version and data directory with `run --no-repair --data-dir` instead of `onboard`. Keep the data directory private. Verify the actual URL printed on startup and confirm the service listens only on loopback.

## Compose alternative

The repository Compose file uses the matching published Paperclip build with authenticated access, a loopback web port and independent volumes for database and Paperclip state. This route is useful for verifying the server and storage without depending on host npm. Native adapters inside the container require their own supported login. The host Claude and Codex sessions are not shared.

Create a private environment file outside the checkout with individual random values for `NEUROS_DB_PASSWORD`, `NEUROS_AUTH_SECRET` and `NEUROS_ACTION_SECRET`. Use the same file on subsequent starts. Each value can be generated with `[Convert]::ToHexString([Security.Cryptography.RandomNumberGenerator]::GetBytes(32))`.

```powershell
$pcSecrets = Join-Path $env:LOCALAPPDATA 'NeurOs/compose.env'
docker compose --env-file $pcSecrets config --quiet
docker compose --env-file $pcSecrets up -d
docker compose --env-file $pcSecrets ps
Invoke-RestMethod http://localhost:33101/api/health
```

Follow the [pinned upstream first-admin instructions](https://github.com/paperclipai/paperclip/blob/39ab339c76103f7731d7c6a9e81910985f3516a5/doc/DOCKER.md) to finish authenticated setup. Keep bootstrap invites private. The initial image pull includes multiple gigabytes of layers.

On a fresh authenticated/private deployment, open the local Paperclip URL, sign in and select **Claim this instance**. For Codex device login, run the CLI as the same Linux user as the Paperclip server. The published image starts the server as `node`, while a plain `docker exec` defaults to root. The service user's home is on the persistent Paperclip volume.

```powershell
docker compose --env-file $pcSecrets exec --user node paperclip codex login --device-auth
docker compose --env-file $pcSecrets exec --user node paperclip codex login status
```

After login, verify the actual adapter with its marker task. Keep device codes and authentication files outside Git.

## Verification order

1. Record Paperclip version, health, database mode and CLI login statuses without exposing identities or credentials.
2. Create the NeurOs development project. Register Claude Code and Codex with native local adapters, budgets and periodic wakes disabled for the pilot.
3. Assign one small task per adapter. Require a task comment containing a known marker and one successful deterministic check. Record issue and run IDs, usage if reported, and actual results.
4. Stop and restart Paperclip. Confirm the project, issues, run results and evidence persist. Verify database restart separately.
5. Start DEV-003 on an isolated branch. Give Claude a small real change with named checks. Configure Codex as the independent review stage. Require a commit SHA, check evidence and a verdict on that exact SHA. If a defect is found, verify the native return wake and a fresh review of the new SHA.
6. Record duplicate, stale and interrupted cases with test fixtures before relying on unattended execution. Keep the pilot to two review rounds and record an actionable blocker if the cap is reached.

## Readiness check

`scripts/paperclip-ready.mjs` is a read-only Node CLI (no dependencies) that fetches `/api/health`, requires HTTP success and JSON `status` `ok`, and compares the reported build `commit` to the single `ghcr.io/paperclipai/paperclip:sha-<commit>` pin in `compose.yaml`. It writes no files and sends no credentials.

```sh
# Host: defaults to the published origin http://127.0.0.1:${NEUROS_PAPERCLIP_PORT:-33101}
node scripts/paperclip-ready.mjs
# Inside the container, or another explicit origin
node scripts/paperclip-ready.mjs --base-url http://127.0.0.1:3100 --timeout-ms 3000
# Host startup that exposes no build commit: readiness only
node scripts/paperclip-ready.mjs --base-url http://localhost:33100 --no-commit-check
```

Options: `--base-url <url>`, `--timeout-ms <1-60000>` (default 5000, covers the whole request), `--expect-commit <40-hex sha>` (overrides the Compose pin), `--no-commit-check`, `--help`.

Exit codes: `0` ready, `1` not ready (connection failure, timeout, non-2xx, malformed JSON, status not `ok`, missing or wrong commit), `2` usage or configuration error. Expected output:

```text
ready: http://127.0.0.1:3100/api/health status ok, commit <pinned sha>
wrong revision: http://127.0.0.1:3100/api/health reports commit <sha>, expected <pin>
not ready: status "starting" from http://127.0.0.1:3100/api/health
timeout after 3000 ms waiting for http://127.0.0.1:3100/api/health
```

Fixture tests (local HTTP server, no network): `node --test test/*.test.mjs`
