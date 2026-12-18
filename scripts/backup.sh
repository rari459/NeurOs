#!/usr/bin/env bash
# Dump both NeurOs Postgres databases (paperclip and neuros/DBOS) to SQL files.
# Both databases live on the same 'postgres' named volume; this script dumps each
# one independently so either can be selectively restored.
#
# Usage: scripts/backup.sh [--env-file <path>] [--out-dir <dir>]
#
# The resulting directory contains:
#   paperclip.sql  — Paperclip application state
#   neuros.sql     — DBOS workflow state
#   manifest.json  — timestamp and database list
set -euo pipefail

ENV_FILE=""
OUT_DIR=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env-file)
      [[ $# -ge 2 ]] || { printf 'backup.sh: missing value for --env-file\n' >&2; exit 2; }
      ENV_FILE="$2"; shift 2 ;;
    --out-dir)
      [[ $# -ge 2 ]] || { printf 'backup.sh: missing value for --out-dir\n' >&2; exit 2; }
      OUT_DIR="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,/^set /{ /^#/p }' "$0" | sed 's/^# \?//'
      exit 0 ;;
    *)
      printf 'backup.sh: unknown option: %s\n' "$1" >&2; exit 2 ;;
  esac
done

TIMESTAMP="$(date -u +%Y%m%dT%H%M%SZ)"
OUT_DIR="${OUT_DIR:-./backup/${TIMESTAMP}}"
mkdir -p "$OUT_DIR"

COMPOSE_ARGS=()
[[ -n "$ENV_FILE" ]] && COMPOSE_ARGS+=(--env-file "$ENV_FILE")

printf 'Backing up to %s ...\n' "$OUT_DIR"

for DB in paperclip neuros; do
  printf '  %s ...\n' "$DB"
  docker compose "${COMPOSE_ARGS[@]}" exec -T db \
    pg_dump -U postgres --no-privileges --no-owner "$DB" \
    > "${OUT_DIR}/${DB}.sql"
done

printf '{"timestamp":"%s","out_dir":"%s","databases":["paperclip","neuros"]}\n' \
  "$TIMESTAMP" "$OUT_DIR" > "${OUT_DIR}/manifest.json"

printf 'Backup complete: %s\n' "$OUT_DIR"
