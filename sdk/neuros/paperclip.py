"""Thin DBOS -> Paperclip inbox link for approvals, blockers, and failed runs."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass, field
from typing import Any


def _dedupe_marker(dedupe_key: str) -> str:
    """Return the canonical HTML comment marker embedded in Paperclip issue descriptions."""
    return f"<!-- neuros:dedupe_key={dedupe_key} -->"


def _escape_sql_literal(value: str) -> str:
    return value.replace("'", "''")


def _escape_like_pattern(value: str) -> str:
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


@dataclass
class PaperclipInboxLink:
    """Surfaces DBOS workflow approvals, blockers, and failures into Paperclip."""

    enabled: bool = False
    db_container: str = "neuros-db-1"
    dashboard_url: str = "http://127.0.0.1:33105"
    _posted: dict[str, str] = field(default_factory=dict, init=False, repr=False)

    @classmethod
    def from_env(cls) -> "PaperclipInboxLink":
        return cls(
            enabled=os.environ.get("NEUROS_PAPERCLIP_INBOX", "0").lower() in ("1", "true", "yes"),
            db_container=os.environ.get("NEUROS_DB_CONTAINER", "neuros-db-1"),
            dashboard_url=os.environ.get("NEUROS_DASHBOARD_URL", "http://127.0.0.1:33105"),
        )

    def post_inbox_item(
        self,
        title: str,
        description: str,
        kind: str = "approval",
        priority: str = "high",
        dedupe_key: str | None = None,
    ) -> str | None:
        """Create a deduplicated blocked/todo inbox issue in Paperclip.

        Returns the Paperclip issue identifier (e.g. ``NEU-26``) or ``None``
        when disabled or when Paperclip is unreachable.

        When ``dedupe_key`` is supplied, an existing Paperclip issue carrying
        the same dedupe marker is returned instead of creating a duplicate.
        """
        if not self.enabled:
            return None

        if dedupe_key and dedupe_key in self._posted:
            return self._posted[dedupe_key]

        full_description = description
        if dedupe_key:
            marker = _dedupe_marker(dedupe_key)
            if marker not in full_description:
                full_description = f"{full_description}\n\n{marker}"

        status = "blocked" if kind in ("blocker", "failure") else "todo"
        safe_title = _escape_sql_literal(title)[:200]
        safe_desc = _escape_sql_literal(full_description)
        safe_status = _escape_sql_literal(status)
        safe_priority = _escape_sql_literal(priority)

        if dedupe_key:
            marker_like = _escape_sql_literal(_escape_like_pattern(_dedupe_marker(dedupe_key)))
            sql = f"""
                WITH existing AS (
                  SELECT identifier FROM issues
                  WHERE description LIKE '%{marker_like}%' ESCAPE '\\'
                  ORDER BY created_at DESC
                  LIMIT 1
                ),
                comp AS (
                  UPDATE companies
                  SET issue_counter = issue_counter + 1, updated_at = now()
                  WHERE id = (SELECT id FROM companies LIMIT 1)
                    AND NOT EXISTS (SELECT 1 FROM existing)
                  RETURNING id, issue_prefix, issue_counter
                ),
                inserted AS (
                  INSERT INTO issues (company_id, issue_number, identifier, title, description, status, priority)
                  SELECT
                    comp.id,
                    comp.issue_counter,
                    comp.issue_prefix || '-' || comp.issue_counter,
                    '{safe_title}',
                    '{safe_desc}',
                    '{safe_status}',
                    '{safe_priority}'
                  FROM comp
                  RETURNING identifier
                )
                SELECT identifier FROM existing
                UNION ALL
                SELECT identifier FROM inserted
                LIMIT 1;
            """
        else:
            sql = f"""
                WITH comp AS (
                  UPDATE companies
                  SET issue_counter = issue_counter + 1, updated_at = now()
                  WHERE id = (SELECT id FROM companies LIMIT 1)
                  RETURNING id, issue_prefix, issue_counter
                ),
                inserted AS (
                  INSERT INTO issues (company_id, issue_number, identifier, title, description, status, priority)
                  SELECT
                    comp.id,
                    comp.issue_counter,
                    comp.issue_prefix || '-' || comp.issue_counter,
                    '{safe_title}',
                    '{safe_desc}',
                    '{safe_status}',
                    '{safe_priority}'
                  FROM comp
                  RETURNING identifier
                )
                SELECT identifier FROM inserted;
            """
        try:
            proc = subprocess.run(
                [
                    "docker",
                    "exec",
                    "-i",
                    self.db_container,
                    "psql",
                    "-U",
                    "paperclip",
                    "-d",
                    "paperclip",
                    "-t",
                    "-A",
                    "-v",
                    "ON_ERROR_STOP=1",
                ],
                input=sql,
                text=True,
                capture_output=True,
                timeout=10,
                check=False,
            )
            if proc.returncode == 0 and proc.stdout.strip():
                identifier = proc.stdout.strip().splitlines()[-1].strip()
                if dedupe_key and identifier:
                    self._posted[dedupe_key] = identifier
                return identifier
        except Exception:
            return None
        return None


def format_inbox_description(run_id: str, project: str, workflow: str, summary: str, details: dict[str, Any] | None = None) -> str:
    lines = [
        f"**NeurOs DBOS Workflow Escalation**",
        f"- Project: `{project}`",
        f"- Workflow: `{workflow}`",
        f"- Run ID: `{run_id}`",
        "",
        summary,
    ]
    if details:
        lines.extend(["", "```json", json.dumps(details, indent=2, default=str), "```"])
    return "\n".join(lines)
