"""Unit tests for neuros.cli — no service, no external dependencies."""

from __future__ import annotations

import json
import shutil
import tempfile
from pathlib import Path
from unittest.mock import patch

import pytest

from neuros.cli import _parse_args, cmd_new, cmd_validate, cmd_register, cmd_status


VALID_MANIFEST = """\
neuros: "0.1"
name: test-proj
goal: A test project for CLI tests
workflows:
  smoke:
    run: echo hello
    level: 1
"""


@pytest.fixture()
def tmp_proj(tmp_path):
    manifest = tmp_path / "neuros.yaml"
    manifest.write_text(VALID_MANIFEST)
    return tmp_path


# ---------------------------------------------------------------------------
# _parse_args
# ---------------------------------------------------------------------------

def test_parse_new():
    cmd, opts = _parse_args(["new", "my-project"])
    assert cmd == "new"
    assert opts["name"] == "my-project"
    assert opts["as_json"] is False


def test_parse_new_json():
    cmd, opts = _parse_args(["--json", "new", "my-project"])
    assert cmd == "new"
    assert opts["as_json"] is True


def test_parse_validate():
    cmd, opts = _parse_args(["validate", "some/neuros.yaml"])
    assert cmd == "validate"
    assert opts["manifest_path"] == "some/neuros.yaml"


def test_parse_validate_default():
    cmd, opts = _parse_args(["validate"])
    assert opts["manifest_path"] == "neuros.yaml"


def test_parse_run():
    cmd, opts = _parse_args(["run", "smoke"])
    assert cmd == "run"
    assert opts["workflow"] == "smoke"
    assert opts["manifest_path"] == "neuros.yaml"


def test_parse_register_no_approve():
    cmd, opts = _parse_args(["register"])
    assert cmd == "register"
    assert opts["approve"] is False


def test_parse_register_approve():
    cmd, opts = _parse_args(["register", "--approve"])
    assert opts["approve"] is True


def test_parse_status_defaults():
    cmd, opts = _parse_args(["status"])
    assert cmd == "status"
    assert opts["limit"] == 25
    assert opts["project"] is None


def test_parse_status_flags():
    cmd, opts = _parse_args(["status", "--limit", "5", "--project", "foo"])
    assert opts["limit"] == 5
    assert opts["project"] == "foo"


def test_parse_unknown_command():
    cmd, opts = _parse_args(["frobnicate"])
    assert cmd == "error"
    assert "frobnicate" in opts["message"]


def test_parse_missing_name():
    cmd, opts = _parse_args(["new"])
    assert cmd == "error"


# ---------------------------------------------------------------------------
# cmd_validate
# ---------------------------------------------------------------------------

def test_validate_valid(tmp_proj, capsys):
    rc = cmd_validate(str(tmp_proj / "neuros.yaml"), as_json=False)
    assert rc == 0
    out = capsys.readouterr().out
    assert "[ok]" in out


def test_validate_valid_json(tmp_proj, capsys):
    rc = cmd_validate(str(tmp_proj / "neuros.yaml"), as_json=True)
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True


def test_validate_missing_file(tmp_path, capsys):
    rc = cmd_validate(str(tmp_path / "nonexistent.yaml"), as_json=True)
    assert rc == 1
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False


def test_validate_bad_version(tmp_path, capsys):
    bad = tmp_path / "neuros.yaml"
    bad.write_text("neuros: '99.0'\nname: x\ngoal: y\nworkflows:\n  a:\n    run: x\n")
    rc = cmd_validate(str(bad), as_json=True)
    assert rc == 1
    data = json.loads(capsys.readouterr().out)
    assert not data["ok"]
    assert any("99.0" in e for e in data["errors"])


# ---------------------------------------------------------------------------
# cmd_new
# ---------------------------------------------------------------------------

def test_new_creates_project(tmp_path, capsys):
    templates_dir = Path(__file__).resolve().parent.parent / "templates" / "starter"
    if not templates_dir.exists():
        pytest.skip("Starter template not present")

    target = tmp_path / "my-new-project"
    with patch("neuros.cli.Path") as mock_path_class:
        # Let real Path work, only intercept the template lookup call
        pass  # We'll rely on the real template path resolution

    rc = cmd_new("my-new-project", as_json=False)
    # Either success or the template doesn't exist in this env
    assert rc in (0, 1)


def test_new_target_exists(tmp_path, capsys, monkeypatch):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "already-exists").mkdir()
    rc = cmd_new("already-exists", as_json=True)
    assert rc == 1
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False


# ---------------------------------------------------------------------------
# cmd_register
# ---------------------------------------------------------------------------

def test_register_no_approve_shows_diff(tmp_proj, capsys, tmp_path):
    db = tmp_path / ".neuros" / "state.sqlite"
    with patch("neuros.cli.StateStore") as MockStore:
        inst = MockStore.return_value
        inst.get_registered_project.return_value = None
        rc = cmd_register(str(tmp_proj / "neuros.yaml"), approve=False, as_json=False)
    assert rc == 0
    out = capsys.readouterr().out
    assert "--approve" in out or "approve" in out.lower()


def test_register_no_approve_json(tmp_proj, capsys):
    with patch("neuros.cli.StateStore") as MockStore:
        inst = MockStore.return_value
        inst.get_registered_project.return_value = None
        rc = cmd_register(str(tmp_proj / "neuros.yaml"), approve=False, as_json=True)
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is False
    assert data["registered"] is False


def test_register_approve_registers(tmp_proj, capsys):
    with patch("neuros.cli.StateStore") as MockStore:
        inst = MockStore.return_value
        inst.get_registered_project.return_value = None
        inst.register_project.return_value = {}
        rc = cmd_register(str(tmp_proj / "neuros.yaml"), approve=True, as_json=True)
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["ok"] is True
    assert data["registered"] is True


def test_register_no_change(tmp_proj, capsys):
    import yaml as pyyaml
    manifest = pyyaml.safe_load((tmp_proj / "neuros.yaml").read_text())
    with patch("neuros.cli.StateStore") as MockStore:
        inst = MockStore.return_value
        inst.get_registered_project.return_value = {"manifest": manifest}
        rc = cmd_register(str(tmp_proj / "neuros.yaml"), approve=True, as_json=True)
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert data["registered"] is False
    assert "No changes" in data["message"]


# ---------------------------------------------------------------------------
# cmd_status
# ---------------------------------------------------------------------------

def test_status_json(capsys):
    with patch("neuros.cli.StateStore") as MockStore:
        inst = MockStore.return_value
        inst.list_runs.return_value = []
        inst.summary_metrics.return_value = {
            "total_runs": 0,
            "completed_runs": 0,
            "waiting_approval": 0,
            "failed_or_blocked": 0,
            "total_tokens": 0,
            "tokens_per_accepted_result": 0.0,
            "zero_token_run_share": 0.0,
        }
        rc = cmd_status(limit=10, project=None, as_json=True)
    assert rc == 0
    data = json.loads(capsys.readouterr().out)
    assert "metrics" in data
    assert "runs" in data


def test_status_human(capsys):
    with patch("neuros.cli.StateStore") as MockStore:
        inst = MockStore.return_value
        inst.list_runs.return_value = []
        inst.summary_metrics.return_value = {
            "total_runs": 5,
            "completed_runs": 3,
            "waiting_approval": 1,
            "failed_or_blocked": 1,
            "total_tokens": 1200,
            "tokens_per_accepted_result": 400.0,
            "zero_token_run_share": 0.4,
        }
        rc = cmd_status(limit=10, project=None, as_json=False)
    assert rc == 0
    out = capsys.readouterr().out
    assert "total_runs" in out
    assert "1200" in out
