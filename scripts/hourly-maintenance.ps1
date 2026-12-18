[CmdletBinding()]
param(
    [switch] $Quota,
    [switch] $Sync
)

$ErrorActionPreference = 'Stop'
$ProgressPreference = 'SilentlyContinue'
$PSNativeCommandUseErrorActionPreference = $false

if (!$Quota -and !$Sync) {
    $Quota = $true
    $Sync = $true
}

function Get-QuotaStatus {
    $query = @'
SELECT DISTINCT a.adapter_type
FROM issues i
JOIN heartbeat_runs r ON r.id = i.execution_run_id
JOIN agents a ON a.id = r.agent_id
LEFT JOIN heartbeat_runs source ON source.id = r.retry_of_run_id
WHERE i.status IN ('todo', 'in_progress', 'in_review', 'blocked')
  AND r.status = 'scheduled_retry'
  AND a.status NOT IN ('paused', 'terminated')
  AND a.adapter_type IN ('codex_local', 'claude_local')
  AND (a.runtime_config->'aiConnection' IS NULL OR a.runtime_config->'aiConnection' = 'null'::jsonb)
  AND source.error_code IN ('provider_quota', 'provider_limit_wait', 'native_provider_usage_limit')
ORDER BY a.adapter_type;
'@
    $held = @(docker exec neuros-db-1 psql -X -v ON_ERROR_STOP=1 -U paperclip -d paperclip -Atc $query 2>$null)
    if ($LASTEXITCODE -ne 0) { throw 'Paperclip quota-hold lookup failed.' }

    foreach ($adapter in @('codex_local', 'claude_local')) {
        $provider = if ($adapter -eq 'codex_local') { 'Codex' } else { 'Claude' }
        if ($adapter -notin $held) {
            [pscustomobject] @{ provider = $provider; quota = 'no_hold'; probed = $false }
            continue
        }

        $prompt = 'Reply exactly NEUROS_QUOTA_READY. Do not call tools.'
        $argsList = if ($adapter -eq 'codex_local') {
            @('codex', 'exec', '--ephemeral', '--sandbox', 'read-only', '--skip-git-repo-check', $prompt)
        } else {
            @('claude', '-p', $prompt, '--max-turns', '1', '--tools=', '--no-session-persistence')
        }
        $output = @(docker exec --user node --workdir /tmp neuros-paperclip-1 timeout 30 @argsList 2>&1)
        $exitCode = $LASTEXITCODE
        $lines = @($output | ForEach-Object { "$_".Trim() })
        $result = if ($exitCode -eq 0 -and $lines -contains 'NEUROS_QUOTA_READY') {
            'available'
        } elseif (($lines -join ' ') -match '(?i)usage limit|rate limit|quota.{0,20}exceeded|limit reached|too many requests') {
            'limited'
        } else {
            'unverified'
        }
        [pscustomobject] @{ provider = $provider; quota = $result; probed = $true }
    }
}

function Sync-CheckpointBranch {
    $repo = Split-Path $PSScriptRoot -Parent
    $branch = 'codex/paperclip-baseline'
    $ref = "refs/heads/$branch"
    $expected = 'https://github.com/rari459/NeurOs.git'
    $fetchUrl = git -C $repo remote get-url origin
    $pushUrl = git -C $repo remote get-url --push origin
    if ($LASTEXITCODE -ne 0 -or $fetchUrl -ne $expected -or $pushUrl -ne $expected) {
        throw 'NeurOs origin does not match the authorized repository.'
    }

    $local = git -C $repo rev-parse --verify $ref
    if ($LASTEXITCODE -ne 0) { throw 'The checkpoint branch is missing locally.' }
    $remoteRow = git -C $repo ls-remote --exit-code origin $ref
    if ($LASTEXITCODE -ne 0 -or !$remoteRow) { throw 'Could not verify the existing remote checkpoint branch.' }
    $remote = ($remoteRow -split '\s+')[0]
    if ($local -eq $remote) {
        return [pscustomobject] @{ branch = $branch; sync = 'current'; commit = $local }
    }

    git -C $repo fetch --no-tags origin $ref | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Could not fetch the remote checkpoint.' }
    $remote = git -C $repo rev-parse --verify FETCH_HEAD
    if ($LASTEXITCODE -ne 0) { throw 'Could not resolve the fetched checkpoint.' }
    git -C $repo merge-base --is-ancestor $remote $local
    if ($LASTEXITCODE -eq 1) {
        git -C $repo merge-base --is-ancestor $local $remote
        if ($LASTEXITCODE -eq 0) {
            return [pscustomobject] @{ branch = $branch; sync = 'remote_ahead'; commit = $remote }
        }
        throw 'Checkpoint history diverged or could not be verified.'
    }
    if ($LASTEXITCODE -ne 0) { throw 'Checkpoint ancestry could not be verified.' }

    git -C $repo push origin "${local}:$ref" | Out-Null
    if ($LASTEXITCODE -ne 0) { throw 'Checkpoint push failed.' }
    $verified = git -C $repo ls-remote --exit-code origin $ref
    if ($LASTEXITCODE -ne 0 -or ($verified -split '\s+')[0] -ne $local) {
        throw 'Could not verify the pushed checkpoint.'
    }
    [pscustomobject] @{ branch = $branch; sync = 'pushed'; commit = $local }
}

$report = [ordered] @{}
if ($Quota) {
    try { $report.quota = @(Get-QuotaStatus) } catch { $report.quotaError = $_.Exception.Message }
}
if ($Sync) {
    try { $report.git = Sync-CheckpointBranch } catch { $report.gitError = $_.Exception.Message }
}
$report | ConvertTo-Json -Depth 5 -Compress
if ($report.Contains('quotaError') -or $report.Contains('gitError')) { exit 1 }
