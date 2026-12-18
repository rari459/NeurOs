#!/usr/bin/env bash
set -euo pipefail

# Deterministic workspace bootstrap for NeurOs pool agents.
# Ensures the target workspace is a clean, up-to-date NeurOs git checkout
# on the requested base or task branch before task execution.

DEFAULT_WORKSPACE="${NEUROS_WORKSPACE:-/paperclip/neuros/neuros-v02}"
DEFAULT_REPO="${NEUROS_REPO_URL:-https://github.com/rari459/NeurOs.git}"
DEFAULT_BASE_BRANCH="${NEUROS_BASE_BRANCH:-main}"

WORKSPACE="$DEFAULT_WORKSPACE"
REPO="$DEFAULT_REPO"
BASE_BRANCH="$DEFAULT_BASE_BRANCH"
TASK_BRANCH="${NEUROS_TASK_BRANCH:-}"
FORCE_CLEAN=0
JSON_OUTPUT=0

usage() {
  cat <<'EOF'
Usage: bootstrap-workspace.sh [options]

Ensure a NeurOs workspace is a clean, up-to-date git checkout before task execution.

Options:
  --workspace <dir>       Target workspace directory (default: $NEUROS_WORKSPACE or /paperclip/neuros/neuros-v02)
  --repo <url>            Expected git repository URL (default: $NEUROS_REPO_URL or https://github.com/rari459/NeurOs.git)
  --base-branch <branch>  Base branch to sync from origin (default: $NEUROS_BASE_BRANCH or main)
  --branch <branch>       Optional task branch to create/reset from origin/<base-branch>
  --force-clean           Discard uncommitted changes and untracked files in an existing checkout
  --json                  Emit a single-line JSON result to stdout
  -h, --help              Show this help message
EOF
}

sanitize_url() {
  # Strip userinfo (user[:pass]@) from URLs before printing to avoid credential leaks.
  local url="$1"
  if [[ "$url" =~ ^([a-zA-Z][a-zA-Z0-9+.-]*://)[^/@]+@(.*)$ ]]; then
    printf '%s***@%s' "${BASH_REMATCH[1]}" "${BASH_REMATCH[2]}"
  else
    printf '%s' "$url"
  fi
}

json_escape() {
  local s="$1"
  s="${s//\\/\\\\}"
  s="${s//\"/\\\"}"
  s="${s//$'\n'/\\n}"
  s="${s//$'\r'/\\r}"
  s="${s//$'\t'/\\t}"
  printf '%s' "$s"
}

die() {
  local code="$1"
  shift
  printf 'bootstrap-workspace: %s\n' "$*" >&2
  exit "$code"
}

while [[ $# -gt 0 ]]; do
  case "$1" in
    --workspace)
      [[ $# -ge 2 ]] || die 2 "missing value for --workspace"
      WORKSPACE="$2"
      shift 2
      ;;
    --repo)
      [[ $# -ge 2 ]] || die 2 "missing value for --repo"
      REPO="$2"
      shift 2
      ;;
    --base-branch)
      [[ $# -ge 2 ]] || die 2 "missing value for --base-branch"
      BASE_BRANCH="$2"
      shift 2
      ;;
    --branch)
      [[ $# -ge 2 ]] || die 2 "missing value for --branch"
      TASK_BRANCH="$2"
      shift 2
      ;;
    --force-clean)
      FORCE_CLEAN=1
      shift
      ;;
    --json)
      JSON_OUTPUT=1
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    *)
      die 2 "unknown option: $1"
      ;;
  esac
done

[[ -n "$WORKSPACE" ]] || die 2 "--workspace must not be empty"
[[ -n "$REPO" ]] || die 2 "--repo must not be empty"
[[ -n "$BASE_BRANCH" ]] || die 2 "--base-branch must not be empty"
command -v git >/dev/null 2>&1 || die 1 "git is required but not installed"

SAFE_REPO="$(sanitize_url "$REPO")"
ACTION=""

is_dir_empty() {
  local dir="$1"
  [[ -z "$(ls -A "$dir" 2>/dev/null)" ]]
}

if [[ ! -e "$WORKSPACE" ]]; then
  mkdir -p "$(dirname "$WORKSPACE")"
  git clone --quiet --origin origin --branch "$BASE_BRANCH" "$REPO" "$WORKSPACE"
  ACTION="cloned"
elif [[ ! -d "$WORKSPACE" ]]; then
  die 1 "workspace path exists and is not a directory: $WORKSPACE"
elif is_dir_empty "$WORKSPACE"; then
  git clone --quiet --origin origin --branch "$BASE_BRANCH" "$REPO" "$WORKSPACE"
  ACTION="cloned"
else
  if ! git -C "$WORKSPACE" rev-parse --is-inside-work-tree >/dev/null 2>&1; then
    die 1 "workspace exists, is non-empty, and is not a git repository: $WORKSPACE"
  fi

  EXISTING_ORIGIN="$(git -C "$WORKSPACE" remote get-url origin 2>/dev/null || true)"
  if [[ -z "$EXISTING_ORIGIN" ]]; then
    die 1 "existing git repository has no 'origin' remote: $WORKSPACE"
  fi
  if [[ "$EXISTING_ORIGIN" != "$REPO" ]]; then
    SAFE_EXISTING="$(sanitize_url "$EXISTING_ORIGIN")"
    die 1 "origin remote mismatch in $WORKSPACE: expected $SAFE_REPO, found $SAFE_EXISTING"
  fi

  if [[ -n "$(git -C "$WORKSPACE" status --porcelain)" ]]; then
    if [[ "$FORCE_CLEAN" -eq 1 ]]; then
      git -C "$WORKSPACE" reset --quiet --hard HEAD
      git -C "$WORKSPACE" clean -qfd
    else
      die 1 "workspace has uncommitted changes or untracked files: $WORKSPACE (re-run with --force-clean to discard)"
    fi
  fi

  git -C "$WORKSPACE" fetch --quiet --prune origin
  if ! git -C "$WORKSPACE" rev-parse --verify "refs/remotes/origin/$BASE_BRANCH" >/dev/null 2>&1; then
    die 1 "base branch 'origin/$BASE_BRANCH' not found in $SAFE_REPO"
  fi

  git -C "$WORKSPACE" checkout --quiet -B "$BASE_BRANCH" "origin/$BASE_BRANCH"
  ACTION="synced"
fi

TARGET_BRANCH="$BASE_BRANCH"
if [[ -n "$TASK_BRANCH" ]]; then
  git -C "$WORKSPACE" checkout --quiet -B "$TASK_BRANCH" "origin/$BASE_BRANCH"
  TARGET_BRANCH="$TASK_BRANCH"
fi

if [[ -n "$(git -C "$WORKSPACE" status --porcelain)" ]]; then
  die 1 "workspace is not clean after bootstrap: $WORKSPACE"
fi

COMMIT="$(git -C "$WORKSPACE" rev-parse HEAD)"
CURRENT_BRANCH="$(git -C "$WORKSPACE" rev-parse --abbrev-ref HEAD)"

if [[ "$JSON_OUTPUT" -eq 1 ]]; then
  printf '{"action":"%s","workspace":"%s","repo":"%s","baseBranch":"%s","branch":"%s","commit":"%s","clean":true}\n' \
    "$(json_escape "$ACTION")" \
    "$(json_escape "$WORKSPACE")" \
    "$(json_escape "$SAFE_REPO")" \
    "$(json_escape "$BASE_BRANCH")" \
    "$(json_escape "$CURRENT_BRANCH")" \
    "$(json_escape "$COMMIT")"
else
  printf 'ready: %s %s on %s (%s)\n' "$ACTION" "$WORKSPACE" "$CURRENT_BRANCH" "$COMMIT"
fi
