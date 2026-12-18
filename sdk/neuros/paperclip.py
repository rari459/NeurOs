"""Thin DBOS -> Paperclip inbox link for approvals, blockers, and failed runs."""

from __future__ import annotations

import json
import os
import subprocess
from dataclasses import dataclass
from typing import Any


@dataclass
class PaperclipInboxLink:
    """Surfaces DBOS workflow approvals, blockers, and failures into Paperclip."""

    enabled: bool = False
    db_container: str = "neuros-db-1"
    dashboard_url: str = "http://127.0.0.1:33105"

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
    ) -> str | None:
        """Create a blocked/todo inbox issue in Paperclip; returns identifier (e.g. NEU-26) or None."""
        if not self.enabled:
            return None

        status = "blocked" if kind in ("blocker", "failure") else "todo"
        safe_title = title.replace("'", "''")[:200]
        safe_desc = description.replace("'", "''")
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
                '{status}',
                '{priority}'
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
                return proc.stdout.strip().splitlines()[-1].strip()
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
