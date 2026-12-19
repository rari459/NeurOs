"""Durable local/service state store for NeurOs runs, steps, artifacts, cache, and registry."""

from __future__ import annotations

import hashlib
import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def stable_digest(obj: Any) -> str:
    encoded = json.dumps(obj, sort_keys=True, default=str, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


class StateStore:
    """SQLite-backed durable metadata store for NeurOs runs, step cache, artifacts, and registry."""

    def __init__(self, db_path: str | Path = ".neuros/state.sqlite") -> None:
        self.db_path = Path(db_path)
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._init_schema()

    @contextmanager
    def _connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_schema(self) -> None:
        with self._connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    project TEXT NOT NULL,
                    workflow TEXT NOT NULL,
                    status TEXT NOT NULL,
                    backend TEXT NOT NULL,
                    input_digest TEXT,
                    started_at TEXT NOT NULL,
                    finished_at TEXT,
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    error TEXT,
                    paperclip_issue_id TEXT
                );

                CREATE TABLE IF NOT EXISTS run_steps (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    run_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    status TEXT NOT NULL,
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    model TEXT,
                    input_digest TEXT,
                    output_digest TEXT,
                    output_json TEXT,
                    created_at TEXT NOT NULL,
                    UNIQUE(run_id, name)
                );

                CREATE TABLE IF NOT EXISTS agent_cache (
                    cache_key TEXT PRIMARY KEY,
                    role TEXT NOT NULL,
                    model TEXT,
                    output_json TEXT NOT NULL,
                    tokens_used INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS artifacts (
                    id TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    name TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    digest TEXT NOT NULL,
                    content_json TEXT NOT NULL,
                    metadata_json TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS approvals (
                    approval_key TEXT PRIMARY KEY,
                    run_id TEXT NOT NULL,
                    summary TEXT NOT NULL,
                    details_json TEXT,
                    status TEXT NOT NULL,
                    decided_by TEXT,
                    decided_at TEXT,
                    paperclip_issue_id TEXT,
                    created_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS registered_projects (
                    name TEXT PRIMARY KEY,
                    repo_path TEXT NOT NULL,
                    manifest_json TEXT NOT NULL,
                    approved_by TEXT,
                    registered_at TEXT NOT NULL
                );
                """
            )

    # --- Runs ---

    def start_run(
        self,
        run_id: str,
        project: str,
        workflow: str,
        backend: str,
        input_digest: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO runs (run_id, project, workflow, status, backend, input_digest, started_at, tokens_used)
                VALUES (?, ?, ?, 'running', ?, ?, ?, 0)
                ON CONFLICT(run_id) DO UPDATE SET status = 'running', error = NULL
                """,
                (run_id, project, workflow, backend, input_digest, utc_now()),
            )

    def finish_run(
        self,
        run_id: str,
        status: str,
        error: str | None = None,
        paperclip_issue_id: str | None = None,
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE runs
                SET status = ?,
                    finished_at = ?,
                    error = ?,
                    paperclip_issue_id = COALESCE(?, paperclip_issue_id),
                    tokens_used = COALESCE((SELECT SUM(tokens_used) FROM run_steps WHERE run_id = ?), 0)
                WHERE run_id = ?
                """,
                (status, utc_now(), error, paperclip_issue_id, run_id, run_id),
            )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id = ?", (run_id,)).fetchone()
            if not row:
                return None
            steps = [
                dict(s)
                for s in conn.execute(
                    "SELECT name, kind, status, tokens_used, model, input_digest, output_digest FROM run_steps WHERE run_id = ? ORDER BY id",
                    (run_id,),
                ).fetchall()
            ]
            data = dict(row)
            data["schema_version"] = 1
            data["steps"] = steps
            return data

    def list_runs(self, limit: int = 25, project: str | None = None) -> list[dict[str, Any]]:
        with self._connect() as conn:
            if project:
                rows = conn.execute(
                    "SELECT * FROM runs WHERE project = ? ORDER BY started_at DESC LIMIT ?",
                    (project, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    "SELECT * FROM runs ORDER BY started_at DESC LIMIT ?",
                    (limit,),
                ).fetchall()
            results = []
            for r in rows:
                item = dict(r)
                item["steps"] = [
                    dict(s)
                    for s in conn.execute(
                        "SELECT name, kind, status, tokens_used, model FROM run_steps WHERE run_id = ? ORDER BY id",
                        (item["run_id"],),
                    ).fetchall()
                ]
                results.append(item)
            return results

    def get_run_tokens(self, run_id: str) -> int:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT COALESCE(SUM(tokens_used), 0) AS total FROM run_steps WHERE run_id = ?",
                (run_id,),
            ).fetchone()
            return int(row["total"]) if row else 0

    # --- Steps & Crash-Resume Checkpoints ---

    def get_step_checkpoint(self, run_id: str, name: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT * FROM run_steps WHERE run_id = ? AND name = ? AND status IN ('completed', 'skipped_cached')",
                (run_id, name),
            ).fetchone()
            if not row:
                return None
            d = dict(row)
            d["output"] = json.loads(d["output_json"]) if d["output_json"] is not None else None
            return d

    def record_step(
        self,
        run_id: str,
        name: str,
        kind: str,
        status: str,
        output: Any = None,
        tokens_used: int = 0,
        model: str | None = None,
        input_digest: str | None = None,
    ) -> None:
        out_json = json.dumps(output, default=str)
        out_digest = stable_digest(output)
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO run_steps (run_id, name, kind, status, tokens_used, model, input_digest, output_digest, output_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(run_id, name) DO UPDATE SET
                    status = excluded.status,
                    tokens_used = excluded.tokens_used,
                    model = excluded.model,
                    input_digest = excluded.input_digest,
                    output_digest = excluded.output_digest,
                    output_json = excluded.output_json
                """,
                (run_id, name, kind, status, tokens_used, model, input_digest, out_digest, out_json, utc_now()),
            )
            conn.execute(
                """
                UPDATE runs
                SET tokens_used = COALESCE((SELECT SUM(tokens_used) FROM run_steps WHERE run_id = ?), 0)
                WHERE run_id = ?
                """,
                (run_id, run_id),
            )

    # --- Agent Input-Hash Cache (0-token unchanged-input skip) ---

    def get_cached_agent_result(self, cache_key: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM agent_cache WHERE cache_key = ?", (cache_key,)).fetchone()
            if not row:
                return None
            return {
                "output": json.loads(row["output_json"]),
                "model": row["model"],
                "original_tokens": row["tokens_used"],
                "created_at": row["created_at"],
            }

    def save_cached_agent_result(
        self, cache_key: str, role: str, model: str | None, output: Any, tokens_used: int
    ) -> None:
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO agent_cache (cache_key, role, model, output_json, tokens_used, created_at)
                VALUES (?, ?, ?, ?, ?, ?)
                ON CONFLICT(cache_key) DO UPDATE SET
                    output_json = excluded.output_json,
                    tokens_used = excluded.tokens_used,
                    created_at = excluded.created_at
                """,
                (cache_key, role, model, json.dumps(output, default=str), tokens_used, utc_now()),
            )

    # --- Artifacts ---

    def save_artifact(
        self,
        artifact_id: str,
        run_id: str,
        name: str,
        kind: str,
        content: Any,
        metadata: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        digest = stable_digest(content)
        created = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO artifacts (id, run_id, name, kind, digest, content_json, metadata_json, created_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(id) DO UPDATE SET
                    digest = excluded.digest,
                    content_json = excluded.content_json,
                    metadata_json = excluded.metadata_json
                """,
                (
                    artifact_id,
                    run_id,
                    name,
                    kind,
                    digest,
                    json.dumps(content, default=str),
                    json.dumps(metadata or {}, default=str),
                    created,
                ),
            )
        return {
            "id": artifact_id,
            "run_id": run_id,
            "name": name,
            "kind": kind,
            "digest": digest,
            "content": content,
            "metadata": metadata or {},
            "created_at": created,
        }

    # --- Approvals ---

    def get_approval(self, approval_key: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM approvals WHERE approval_key = ?", (approval_key,)).fetchone()
            return dict(row) if row else None

    def create_approval(
        self,
        approval_key: str,
        run_id: str,
        summary: str,
        details: dict[str, Any] | None = None,
        paperclip_issue_id: str | None = None,
    ) -> dict[str, Any]:
        created = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO approvals (approval_key, run_id, summary, details_json, status, paperclip_issue_id, created_at)
                VALUES (?, ?, ?, ?, 'pending', ?, ?)
                ON CONFLICT(approval_key) DO NOTHING
                """,
                (approval_key, run_id, summary, json.dumps(details or {}, default=str), paperclip_issue_id, created),
            )
        return self.get_approval(approval_key) or {}

    def resolve_approval(self, approval_key: str, approved: bool, decided_by: str = "owner") -> dict[str, Any] | None:
        status = "approved" if approved else "rejected"
        with self._connect() as conn:
            conn.execute(
                """
                UPDATE approvals
                SET status = ?, decided_by = ?, decided_at = ?
                WHERE approval_key = ?
                """,
                (status, decided_by, utc_now(), approval_key),
            )
        return self.get_approval(approval_key)

    # --- Project Registry ---

    def get_registered_project(self, name: str) -> dict[str, Any] | None:
        with self._connect() as conn:
            row = conn.execute("SELECT * FROM registered_projects WHERE name = ?", (name,)).fetchone()
            if not row:
                return None
            d = dict(row)
            d["manifest"] = json.loads(d["manifest_json"])
            return d

    def register_project(
        self, name: str, repo_path: str, manifest: dict[str, Any], approved_by: str = "owner"
    ) -> dict[str, Any]:
        now = utc_now()
        with self._connect() as conn:
            conn.execute(
                """
                INSERT INTO registered_projects (name, repo_path, manifest_json, approved_by, registered_at)
                VALUES (?, ?, ?, ?, ?)
                ON CONFLICT(name) DO UPDATE SET
                    repo_path = excluded.repo_path,
                    manifest_json = excluded.manifest_json,
                    approved_by = excluded.approved_by,
                    registered_at = excluded.registered_at
                """,
                (name, str(Path(repo_path).resolve()), json.dumps(manifest), approved_by, now),
            )
        return self.get_registered_project(name) or {}

    def list_registered_projects(self) -> list[dict[str, Any]]:
        with self._connect() as conn:
            rows = conn.execute("SELECT * FROM registered_projects ORDER BY name").fetchall()
            out = []
            for r in rows:
                d = dict(r)
                d["manifest"] = json.loads(d["manifest_json"])
                out.append(d)
            return out

    # --- Token & Acceptance Metrics ---

    def summary_metrics(self) -> dict[str, Any]:
        with self._connect() as conn:
            total_runs = conn.execute("SELECT COUNT(*) FROM runs").fetchone()[0]
            completed = conn.execute("SELECT COUNT(*) FROM runs WHERE status = 'completed'").fetchone()[0]
            zero_token_runs = conn.execute(
                "SELECT COUNT(*) FROM runs WHERE status IN ('completed', 'skipped_unchanged') AND tokens_used = 0"
            ).fetchone()[0]
            total_tokens = conn.execute("SELECT COALESCE(SUM(tokens_used), 0) FROM runs").fetchone()[0]
            waiting = conn.execute("SELECT COUNT(*) FROM runs WHERE status = 'waiting_approval'").fetchone()[0]
            failed = conn.execute("SELECT COUNT(*) FROM runs WHERE status IN ('failed', 'blocked')").fetchone()[0]
            return {
                "total_runs": total_runs,
                "completed_runs": completed,
                "waiting_approval": waiting,
                "failed_or_blocked": failed,
                "total_tokens": total_tokens,
                "tokens_per_accepted_result": round(total_tokens / completed, 1) if completed else 0.0,
                "zero_token_run_share": round(zero_token_runs / total_runs, 3) if total_runs else 0.0,
            }
