#!/usr/bin/env bash
# Restore NeurOs Postgres databases from a backup created by backup.sh.
# Drops and recreates each database before loading its dump.
#
# WARNING: Stop the Paperclip service before restoring the 'paperclip' database
#          to avoid active-connection conflicts:
#            docker compose [--env-file <path>] stop paperclip
#
# Usage: scripts/restore.sh [--env-file <path>] --backup-dir <dir>
set -euo pipefail

ENV_FILE=""
BACKUP_DIR=""

while [[ $# -gt 0 ]]; do
  case "$1" in
    --env-file)
      [[ $# -ge 2 ]] || { printf 'restore.sh: missing value for --env-file\n' >&2; exit 2; }
      ENV_FILE="$2"; shift 2 ;;
    --backup-dir)
      [[ $# -ge 2 ]] || { printf 'restore.sh: missing value for --backup-dir\n' >&2; exit 2; }
      BACKUP_DIR="$2"; shift 2 ;;
    -h|--help)
      sed -n '2,/^set /{ /^#/p }' "$0" | sed 's/^# \?//'
      exit 0 ;;
    *)
      printf 'restore.sh: unknown option: %s\n' "$1" >&2; exit 2 ;;
  esac
done

[[ -n "$BACKUP_DIR" ]] || { printf 'restore.sh: --backup-dir is required\n' >&2; exit 2; }
[[ -d "$BACKUP_DIR" ]] || { printf 'restore.sh: backup directory not found: %s\n' "$BACKUP_DIR" >&2; exit 1; }

for DB in paperclip neuros; do
  DUMP="${BACKUP_DIR}/${DB}.sql"
  [[ -f "$DUMP" ]] || { printf 'restore.sh: missing dump: %s\n' "$DUMP" >&2; exit 1; }
done

COMPOSE_ARGS=()
[[ -n "$ENV_FILE" ]] && COMPOSE_ARGS+=(--env-file "$ENV_FILE")

printf 'Restoring from %s ...\n' "$BACKUP_DIR"

for DB in paperclip neuros; do
  DUMP="${BACKUP_DIR}/${DB}.sql"
  printf '  %s ...\n' "$DB"

  # Terminate existing connections before dropping the database.
  docker compose "${COMPOSE_ARGS[@]}" exec -T db psql -U postgres -d postgres -c \
    "SELECT pg_terminate_backend(pid) FROM pg_stat_activity WHERE datname = '${DB}' AND pid <> pg_backend_pid();" \
    > /dev/null

  docker compose "${COMPOSE_ARGS[@]}" exec -T db psql -U postgres -d postgres -c \
    "DROP DATABASE IF EXISTS ${DB};" > /dev/null

  docker compose "${COMPOSE_ARGS[@]}" exec -T db psql -U postgres -d postgres -c \
    "CREATE DATABASE ${DB} OWNER paperclip;" > /dev/null

  docker compose "${COMPOSE_ARGS[@]}" exec -T db psql -U postgres -d "$DB" < "$DUMP"
  printf '  %s restored\n' "$DB"
done

printf 'Restore complete.\n'
