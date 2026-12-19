"""Standalone tests for the Interview Helper Level-2 NeurOs integration.

Runs entirely in local mode — no DBOS service, no network, no external APIs.
Exercises: domain logic, Level-2 workflow, 0-token skip, and manifest validation.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

# Make interview-helper/ importable so domain and workflow modules resolve.
_IH_ROOT = Path(__file__).resolve().parent.parent / "interview-helper"
if str(_IH_ROOT) not in sys.path:
    sys.path.insert(0, str(_IH_ROOT))

from src.interview import (
    build_prep_prompt,
    fetch_job_context,
    get_default_role_config,
    parse_prep_output,
)
from neuros.store import StateStore


# ---------------------------------------------------------------------------
# Domain logic (src/interview.py) — no neuros required
# ---------------------------------------------------------------------------


def test_get_default_role_config_shape():
    cfg = get_default_role_config()
    assert "role" in cfg
    assert "company" in cfg
    assert "description" in cfg
    assert cfg["role"]


def test_fetch_job_context_shape():
    ctx = fetch_job_context("Staff Engineer", "NeurOs Inc", "Python and distributed systems at scale")
    assert ctx["role"] == "Staff Engineer"
    assert ctx["company"] == "NeurOs Inc"
    assert isinstance(ctx["keywords"], list)
    assert "Python" in ctx["keywords"]


def test_fetch_job_context_deterministic():
    a = fetch_job_context("SWE", "Acme", "Python cloud backend")
    b = fetch_job_context("SWE", "Acme", "Python cloud backend")
    assert a == b


def test_build_prep_prompt_contains_role():
    ctx = fetch_job_context("ML Engineer", "DeepThought", "Python ML distributed systems")
    prompt = build_prep_prompt(ctx)
    assert "ML Engineer" in prompt
    assert "DeepThought" in prompt
    assert "JSON" in prompt


def test_parse_prep_output_valid():
    raw = {
        "themes": ["system design"],
        "questions": [{"question": "Design a cache.", "framework": "STAR"}],
        "tips": ["Quantify scale."],
    }
    out = parse_prep_output(raw)
    assert out["questions"][0]["question"] == "Design a cache."
    assert len(out["tips"]) == 1


def test_parse_prep_output_missing_questions_raises():
    with pytest.raises(ValueError, match="questions"):
        parse_prep_output({"themes": [], "tips": []})


# ---------------------------------------------------------------------------
# Domain code has no neuros imports
# ---------------------------------------------------------------------------


def test_src_interview_no_neuros_import():
    import importlib.util
    spec = importlib.util.spec_from_file_location("_check_interview", _IH_ROOT / "src" / "interview.py")
    src = spec.loader.get_source("_check_interview")  # type: ignore[union-attr]
    assert "import neuros" not in src
    assert "from neuros" not in src


# ---------------------------------------------------------------------------
# Level-2 workflow — local mode (NeurOs service off)
# ---------------------------------------------------------------------------


def test_workflow_runs_and_records_artifact(tmp_path):
    import neuros
    from src.interview import fetch_job_context, build_prep_prompt, parse_prep_output
    from workflows.prep_session import _call_coach, _PREP_SCHEMA

    db = str(tmp_path / "state.sqlite")

    @neuros.workflow(name="prep-session", project="interview-helper", token_budget=40_000, db_path=db)
    def _test_workflow(role: str, company: str, description: str):
        import neuros as _n
        ctx = _n.step("fetch-context", fn=fetch_job_context, args=[role, company, description])
        prompt = build_prep_prompt(ctx)
        raw = _n.agent("coach", fn=_call_coach, inputs={"prompt": prompt}, schema=_PREP_SCHEMA)
        from src.interview import parse_prep_output as _parse
        prep = _parse(raw)
        return _n.artifact("prep-session", kind="interview-prep", content=prep,
                            metadata={"role": role, "company": company})

    rec = _test_workflow("Backend Engineer", "NeurOs Inc", "Python distributed systems at scale")

    assert rec["kind"] == "interview-prep"
    assert rec["content"]["questions"]
    assert "role" in rec["metadata"]

    store = StateStore(db)
    runs = store.list_runs(project="interview-helper")
    assert len(runs) == 1
    assert runs[0]["status"] == "completed"

    tokens_first = runs[0]["tokens_used"]
    assert tokens_first > 0, "first run must charge tokens"


# ---------------------------------------------------------------------------
# 0-token cache hit on repeated identical inputs
# ---------------------------------------------------------------------------


def test_zero_token_cache_hit(tmp_path):
    import neuros
    from src.interview import fetch_job_context, build_prep_prompt, parse_prep_output
    from workflows.prep_session import _call_coach, _PREP_SCHEMA

    db = str(tmp_path / "state.sqlite")

    @neuros.workflow(name="prep-session", project="interview-helper", token_budget=40_000, db_path=db)
    def _wf(role: str, company: str, description: str):
        import neuros as _n
        ctx = _n.step("fetch-context", fn=fetch_job_context, args=[role, company, description])
        prompt = build_prep_prompt(ctx)
        raw = _n.agent("coach", fn=_call_coach, inputs={"prompt": prompt}, schema=_PREP_SCHEMA)
        from src.interview import parse_prep_output as _parse
        prep = _parse(raw)
        return _n.artifact("prep-session", kind="interview-prep", content=prep,
                            metadata={"role": role})

    role, company, description = "SWE", "Acme", "Python cloud backend distributed systems"

    # First run — agent executes, tokens > 0.
    _wf(role, company, description)
    store = StateStore(db)
    runs = store.list_runs(project="interview-helper")
    baseline_tokens = runs[0]["tokens_used"]
    assert baseline_tokens > 0, f"expected token baseline > 0, got {baseline_tokens}"

    # Second run — identical inputs → 0-token cache hit.
    _wf(role, company, description)
    runs2 = store.list_runs(project="interview-helper")
    second_run = runs2[0]  # most recent first
    assert second_run["tokens_used"] == 0, (
        f"expected 0 tokens on cache hit, got {second_run['tokens_used']}"
    )
    coach_step = next(s for s in second_run["steps"] if s["name"] == "coach")
    assert coach_step["status"] == "skipped_cached"

    print(f"\nTOKEN BASELINE: first_run={baseline_tokens}, second_run(cache_hit)=0")


# ---------------------------------------------------------------------------
# Manifest validation
# ---------------------------------------------------------------------------


def test_manifest_valid():
    from neuros.contracts import validate_manifest

    manifest_path = _IH_ROOT / "neuros.yaml"
    result = validate_manifest(manifest_path)
    assert result["ok"] is True, result.get("errors")


def test_manifest_has_prep_session_workflow():
    manifest_path = _IH_ROOT / "neuros.yaml"
    with open(manifest_path) as f:
        manifest = yaml.safe_load(f)

    assert "prep-session" in manifest["workflows"]
    wf = manifest["workflows"]["prep-session"]
    assert wf.get("level") == 2
    assert wf.get("entrypoint"), "Level-2 workflow must declare an entrypoint"


def test_manifest_no_schedule_required():
    """Interview prep is on-demand; no cron schedule is expected."""
    manifest_path = _IH_ROOT / "neuros.yaml"
    with open(manifest_path) as f:
        manifest = yaml.safe_load(f)
    wf = manifest["workflows"]["prep-session"]
    assert "schedule" not in wf, "on-demand workflow should not have a cron schedule"


# ---------------------------------------------------------------------------
# CLI registration (dry-run, no --approve)
# ---------------------------------------------------------------------------


def _sdk_pythonpath() -> str:
    """Return a PYTHONPATH that includes both sdk/ and installed site-packages."""
    import os, sys
    sdk = str(Path(__file__).resolve().parent.parent / "sdk")
    # Inherit any PYTHONPATH already set (carries site-packages from the runner).
    existing = os.environ.get("PYTHONPATH", "")
    return f"{sdk}:{existing}" if existing else sdk


def test_cli_validate_passes(tmp_path):
    """neuros validate should exit 0 for the interview-helper manifest."""
    import subprocess, sys
    result = subprocess.run(
        [sys.executable, "-m", "neuros.cli", "validate", str(_IH_ROOT / "neuros.yaml")],
        capture_output=True, text=True,
        cwd=str(_IH_ROOT),
        env={**__import__("os").environ, "PYTHONPATH": _sdk_pythonpath()},
    )
    assert result.returncode == 0, result.stderr


def test_cli_register_dry_run(tmp_path):
    """neuros register without --approve should exit 0 and not mark registered=True."""
    import subprocess, sys, os, json as _json
    env = {**os.environ, "PYTHONPATH": _sdk_pythonpath()}
    result = subprocess.run(
        [sys.executable, "-m", "neuros.cli", "register", str(_IH_ROOT / "neuros.yaml"), "--json"],
        capture_output=True, text=True,
        cwd=str(tmp_path),  # fresh cwd → no pre-existing .neuros/state.sqlite
        env=env,
    )
    assert result.returncode == 0, result.stderr
    data = _json.loads(result.stdout)
    # Either a fresh create diff (project not yet registered) OR a no_change (already registered).
    # In both cases, registered must not be True — no --approve was passed.
    assert data.get("registered") is not True, f"unexpected registration without --approve: {data}"
    assert data.get("ok") in (True, False)  # either path is acceptable
