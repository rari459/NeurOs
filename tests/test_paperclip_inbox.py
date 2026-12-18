"""End-to-end tests for the DBOS -> Paperclip inbox link (sdk/neuros/paperclip.py).

Verifies:
1. When a workflow hits approval() or fails permanently, it surfaces a single
   deduplicated actionable item in Paperclip without double-posting or
   double-retrying.
2. Deduplication works both in-process and across fresh PaperclipInboxLink
   instances (via the SQL dedupe marker).
3. Local standalone mode degrades safely when Paperclip is disabled or
   unreachable.
"""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from neuros.paperclip import PaperclipInboxLink, _dedupe_marker, format_inbox_description
from neuros.runtime import ApprovalRejected, TokenBudgetExceeded, agent, approval, step, workflow
from neuros.store import StateStore
import neuros.runtime as runtime_mod


# ---------------------------------------------------------------------------
# Stateful fake Paperclip DB backing subprocess.run("docker exec ... psql ...")
# ---------------------------------------------------------------------------


@dataclass
class FakePaperclipDB:
    """In-memory simulation of the Paperclip Postgres `issues` table."""

    issue_prefix: str = "NEU"
    issue_counter: int = 100
    issues: list[dict[str, Any]] = field(default_factory=list)
    exec_calls: int = 0

    def handle_subprocess_run(self, cmd: list[str], **kwargs: Any) -> subprocess.CompletedProcess:
        self.exec_calls += 1
        sql: str = kwargs.get("input", "")

        # Extract dedupe marker if present in the SQL LIKE clause.
        dedupe_match = re.search(r"neuros:dedupe_key=([^'%\s]+)", sql)
        if dedupe_match:
            marker = f"<!-- neuros:dedupe_key={dedupe_match.group(1)} -->"
            for existing in reversed(self.issues):
                if marker in existing["description"]:
                    return subprocess.CompletedProcess(
                        args=cmd, returncode=0, stdout=f"{existing['identifier']}\n", stderr=""
                    )

        # Parse inserted values from the SQL statement.
        # Format in sql:
        #   comp.issue_prefix || '-' || comp.issue_counter,
        #   '<title>',
        #   '<desc>',
        #   '<status>',
        #   '<priority>'
        insert_match = re.search(
            r"comp\.issue_prefix \|\| '-' \|\| comp\.issue_counter,\s*"
            r"'((?:[^']|'')*)',\s*"
            r"'((?:[^']|'')*)',\s*"
            r"'((?:[^']|'')*)',\s*"
            r"'((?:[^']|'')*)'",
            sql,
            re.DOTALL,
        )
        assert insert_match is not None, f"Unexpected SQL:\n{sql}"
        title, desc, status, priority = [g.replace("''", "'") for g in insert_match.groups()]

        self.issue_counter += 1
        identifier = f"{self.issue_prefix}-{self.issue_counter}"
        self.issues.append(
            {
                "identifier": identifier,
                "title": title,
                "description": desc,
                "status": status,
                "priority": priority,
            }
        )
        return subprocess.CompletedProcess(
            args=cmd, returncode=0, stdout=f"{identifier}\n", stderr=""
        )


def _tmp_db(tmp_path: Path) -> str:
    return str(tmp_path / "state.sqlite")


# ---------------------------------------------------------------------------
# Unit tests for PaperclipInboxLink
# ---------------------------------------------------------------------------


def test_from_env_defaults_disabled(monkeypatch):
    monkeypatch.delenv("NEUROS_PAPERCLIP_INBOX", raising=False)
    link = PaperclipInboxLink.from_env()
    assert link.enabled is False
    assert link.db_container == "neuros-db-1"


def test_from_env_enabled(monkeypatch):
    monkeypatch.setenv("NEUROS_PAPERCLIP_INBOX", "true")
    monkeypatch.setenv("NEUROS_DB_CONTAINER", "custom-db")
    monkeypatch.setenv("NEUROS_DASHBOARD_URL", "http://127.0.0.1:44444")
    link = PaperclipInboxLink.from_env()
    assert link.enabled is True
    assert link.db_container == "custom-db"
    assert link.dashboard_url == "http://127.0.0.1:44444"


def test_disabled_inbox_returns_none_without_subprocess(monkeypatch):
    called = []

    def fail_if_called(*args, **kwargs):
        called.append(args)
        raise AssertionError("subprocess.run must not be called when inbox is disabled")

    monkeypatch.setattr(subprocess, "run", fail_if_called)
    link = PaperclipInboxLink(enabled=False)
    assert link.post_inbox_item("Title", "Desc", dedupe_key="k1") is None
    assert called == []


@pytest.mark.parametrize(
    "exc",
    [
        FileNotFoundError("docker not found"),
        subprocess.TimeoutExpired(cmd="docker", timeout=10),
        OSError("connection refused"),
    ],
)
def test_unreachable_paperclip_degrades_safely(monkeypatch, exc):
    def raise_err(*args, **kwargs):
        raise exc

    monkeypatch.setattr(subprocess, "run", raise_err)
    link = PaperclipInboxLink(enabled=True)
    assert link.post_inbox_item("Title", "Desc", kind="failure", dedupe_key="k1") is None


def test_nonzero_psql_exit_degrades_safely(monkeypatch):
    def fail_proc(cmd, **kwargs):
        return subprocess.CompletedProcess(args=cmd, returncode=1, stdout="", stderr="container stopped")

    monkeypatch.setattr(subprocess, "run", fail_proc)
    link = PaperclipInboxLink(enabled=True)
    assert link.post_inbox_item("Title", "Desc", kind="failure", dedupe_key="k1") is None


def test_post_inbox_item_deduplicates_in_memory_and_in_db(monkeypatch):
    fake_db = FakePaperclipDB()
    monkeypatch.setattr(subprocess, "run", fake_db.handle_subprocess_run)

    link1 = PaperclipInboxLink(enabled=True)
    first = link1.post_inbox_item("Approval", "Need sign-off", kind="approval", dedupe_key="approval:run-1:deploy")
    assert first == "NEU-101"
    assert len(fake_db.issues) == 1
    assert fake_db.exec_calls == 1
    assert _dedupe_marker("approval:run-1:deploy") in fake_db.issues[0]["description"]
    assert fake_db.issues[0]["status"] == "todo"

    # Same instance: in-memory cache returns immediately without another subprocess call.
    second = link1.post_inbox_item("Approval", "Need sign-off", kind="approval", dedupe_key="approval:run-1:deploy")
    assert second == "NEU-101"
    assert len(fake_db.issues) == 1
    assert fake_db.exec_calls == 1

    # Fresh instance (e.g. after restart / replay): SQL CTE deduplicates and returns NEU-101.
    link2 = PaperclipInboxLink(enabled=True)
    third = link2.post_inbox_item("Approval", "Need sign-off", kind="approval", dedupe_key="approval:run-1:deploy")
    assert third == "NEU-101"
    assert len(fake_db.issues) == 1
    assert fake_db.exec_calls == 2


def test_format_inbox_description_is_actionable():
    desc = format_inbox_description(
        run_id="wf-123",
        project="trading-council",
        workflow="daily_report",
        summary="Approve order batch",
        details={"count": 3},
    )
    assert "trading-council" in desc
    assert "daily_report" in desc
    assert "wf-123" in desc
    assert "Approve order batch" in desc
    assert '"count": 3' in desc


# ---------------------------------------------------------------------------
# End-to-end DBOS workflow -> Paperclip inbox link tests
# ---------------------------------------------------------------------------


def test_dbos_workflow_approval_surfaces_single_deduplicated_item(tmp_path, monkeypatch):
    """When a DBOS workflow hits approval(), exactly one actionable Paperclip item
    is created (no double-posting by workflow() and no double-retrying on replay).
    """
    db = _tmp_db(tmp_path)
    fake_db = FakePaperclipDB()
    monkeypatch.setenv("NEUROS_PAPERCLIP_INBOX", "1")
    monkeypatch.setattr(subprocess, "run", fake_db.handle_subprocess_run)

    # Simulate active DBOS workflow with a stable workflow_id.
    fixed_wid = "dbos-wf-approval-001"
    monkeypatch.setattr(runtime_mod, "_dbos_is_active", lambda: True)
    monkeypatch.setattr(runtime_mod, "_dbos_workflow_id", lambda: fixed_wid)

    executions = [0]

    @workflow(name="deploy_release", project="trading-council", db_path=db)
    def deploy_release():
        executions[0] += 1
        approval("prod-deploy", "Approve production deploy?", details={"env": "prod"})
        return {"deployed": True}

    # First run: hits approval(), creates 1 Paperclip item, raises ApprovalRejected.
    with pytest.raises(ApprovalRejected) as exc_info:
        deploy_release()

    assert executions[0] == 1  # No double-retry
    assert exc_info.value.paperclip_issue_id == "NEU-101"
    assert len(fake_db.issues) == 1
    issue = fake_db.issues[0]
    assert issue["status"] == "todo"
    assert "prod-deploy" in issue["title"]
    assert fixed_wid in issue["description"]
    assert "trading-council" in issue["description"]

    # StateStore records the exact same Paperclip issue ID on both run and approval.
    store = StateStore(db)
    run = store.get_run(fixed_wid)
    assert run is not None
    assert run["backend"] == "dbos"
    assert run["status"] == "waiting_approval"
    assert run["paperclip_issue_id"] == "NEU-101"
    rec = store.get_approval(f"{fixed_wid}:prod-deploy")
    assert rec is not None
    assert rec["status"] == "pending"
    assert rec["paperclip_issue_id"] == "NEU-101"

    # Replay with the same DBOS workflow_id while still pending: must NOT create a second item.
    with pytest.raises(ApprovalRejected) as exc_info_2:
        deploy_release()

    assert executions[0] == 2
    assert exc_info_2.value.paperclip_issue_id == "NEU-101"
    assert len(fake_db.issues) == 1  # Still exactly 1 Paperclip issue!


def test_dbos_workflow_permanent_failure_surfaces_single_deduplicated_item(tmp_path, monkeypatch):
    """When a DBOS workflow fails permanently, it surfaces a single deduplicated
    blocked item in Paperclip without double-retrying.
    """
    db = _tmp_db(tmp_path)
    fake_db = FakePaperclipDB()
    monkeypatch.setenv("NEUROS_PAPERCLIP_INBOX", "1")
    monkeypatch.setattr(subprocess, "run", fake_db.handle_subprocess_run)

    fixed_wid = "dbos-wf-fail-001"
    monkeypatch.setattr(runtime_mod, "_dbos_is_active", lambda: True)
    monkeypatch.setattr(runtime_mod, "_dbos_workflow_id", lambda: fixed_wid)

    attempts = [0]

    @workflow(name="sync_positions", project="trading-council", db_path=db)
    def sync_positions():
        attempts[0] += 1
        raise RuntimeError("upstream schema mismatch")

    with pytest.raises(RuntimeError, match="upstream schema mismatch"):
        sync_positions()

    assert attempts[0] == 1  # No double-retry
    assert len(fake_db.issues) == 1
    issue = fake_db.issues[0]
    assert issue["status"] == "blocked"
    assert "sync_positions" in issue["title"]
    assert "upstream schema mismatch" in issue["description"]
    assert fixed_wid in issue["description"]

    store = StateStore(db)
    run = store.get_run(fixed_wid)
    assert run is not None
    assert run["status"] == "failed"
    assert run["paperclip_issue_id"] == "NEU-101"

    # Re-triggering the exact same failed DBOS workflow_id deduplicates in Paperclip.
    with pytest.raises(RuntimeError, match="upstream schema mismatch"):
        sync_positions()

    assert len(fake_db.issues) == 1


def test_dbos_workflow_token_budget_failure_surfaces_single_item(tmp_path, monkeypatch):
    db = _tmp_db(tmp_path)
    fake_db = FakePaperclipDB()
    monkeypatch.setenv("NEUROS_PAPERCLIP_INBOX", "1")
    monkeypatch.setattr(subprocess, "run", fake_db.handle_subprocess_run)

    fixed_wid = "dbos-wf-budget-001"
    monkeypatch.setattr(runtime_mod, "_dbos_is_active", lambda: True)
    monkeypatch.setattr(runtime_mod, "_dbos_workflow_id", lambda: fixed_wid)

    @workflow(name="analyze_market", project="trading-council", db_path=db, token_budget=50)
    def analyze_market():
        return agent("llm", fn=lambda: ("out", 200), inputs={}, cache=False)

    with pytest.raises(TokenBudgetExceeded):
        analyze_market()

    assert len(fake_db.issues) == 1
    assert fake_db.issues[0]["status"] == "blocked"
    assert "TokenBudgetExceeded" in fake_db.issues[0]["title"]


def test_local_standalone_mode_degrades_safely_when_paperclip_off(tmp_path, monkeypatch):
    """Standalone local mode works cleanly when Paperclip is off or unreachable."""
    db = _tmp_db(tmp_path)
    monkeypatch.setenv("NEUROS_PAPERCLIP_INBOX", "0")

    def fail_if_called(*args, **kwargs):
        raise AssertionError("docker/psql must not be called in standalone mode")

    monkeypatch.setattr(subprocess, "run", fail_if_called)

    @workflow(name="local_ok", project="standalone", db_path=db)
    def local_ok():
        return step("compute", fn=lambda x: x * 2, args=[21])

    assert local_ok() == 42

    @workflow(name="local_approval", project="standalone", db_path=db)
    def local_approval():
        approval("gate", "Manual check")

    with pytest.raises(ApprovalRejected) as exc_info:
        local_approval()
    assert exc_info.value.paperclip_issue_id is None

    @workflow(name="local_fail", project="standalone", db_path=db)
    def local_fail():
        raise ValueError("bad input")

    with pytest.raises(ValueError, match="bad input"):
        local_fail()

    store = StateStore(db)
    runs = {r["workflow"]: r for r in store.list_runs()}
    assert runs["local_ok"]["status"] == "completed"
    assert runs["local_approval"]["status"] == "waiting_approval"
    assert runs["local_approval"]["paperclip_issue_id"] is None
    assert runs["local_fail"]["status"] == "failed"
    assert runs["local_fail"]["paperclip_issue_id"] is None


def test_local_standalone_mode_degrades_safely_when_paperclip_unreachable(tmp_path, monkeypatch):
    """Even if NEUROS_PAPERCLIP_INBOX=1, an unreachable Paperclip host must not
    break local workflow execution or StateStore recording.
    """
    db = _tmp_db(tmp_path)
    monkeypatch.setenv("NEUROS_PAPERCLIP_INBOX", "1")
    monkeypatch.setattr(
        subprocess,
        "run",
        lambda *a, **kw: (_ for _ in ()).throw(FileNotFoundError("docker not installed")),
    )

    @workflow(name="degraded_approval", project="standalone", db_path=db)
    def degraded_approval():
        approval("gate", "Approve?")

    with pytest.raises(ApprovalRejected) as exc_info:
        degraded_approval()
    assert exc_info.value.paperclip_issue_id is None

    store = StateStore(db)
    runs = store.list_runs()
    assert len(runs) == 1
    assert runs[0]["status"] == "waiting_approval"
    assert runs[0]["paperclip_issue_id"] is None
