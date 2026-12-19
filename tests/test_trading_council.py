"""Standalone tests for the Trading Council Level-2 NeurOs integration.

Runs entirely in local mode — no DBOS service, no network, no brokerage.
Exercises: domain logic, Level-2 workflow, 0-token skip, and manifest validation.
"""

from __future__ import annotations

import sys
from pathlib import Path

import pytest
import yaml

# Make trading-council/ importable without colliding with other project fixtures' `src` package.
_TC_ROOT = Path(__file__).resolve().parent.parent / "trading-council"
if str(_TC_ROOT) in sys.path:
    sys.path.remove(str(_TC_ROOT))
sys.path.insert(0, str(_TC_ROOT))
for _mod in [k for k in list(sys.modules) if k in ("src", "workflows") or k.startswith(("src.", "workflows."))]:
    del sys.modules[_mod]

from src.report import (
    build_analysis_prompt,
    fetch_market_data,
    get_watchlist,
    parse_report_output,
)
from workflows.daily_report import run_daily_report, _call_analyst, _REPORT_SCHEMA
from neuros.store import StateStore


# ---------------------------------------------------------------------------
# Domain logic (src/report.py) — no neuros required
# ---------------------------------------------------------------------------


def test_get_watchlist_returns_symbols():
    syms = get_watchlist()
    assert len(syms) >= 1
    assert all(isinstance(s, str) and s.isupper() for s in syms)


def test_fetch_market_data_shape():
    data = fetch_market_data("2026-12-18", ["AAPL", "NVDA"])
    assert data["date"] == "2026-12-18"
    assert set(data["symbols"]) == {"AAPL", "NVDA"}
    for sym in ["AAPL", "NVDA"]:
        assert "close" in data["prices"][sym]
        assert "change_pct" in data["prices"][sym]


def test_fetch_market_data_deterministic():
    a = fetch_market_data("2026-12-18", ["AAPL"])
    b = fetch_market_data("2026-12-18", ["AAPL"])
    assert a == b


def test_build_analysis_prompt_contains_symbol():
    data = fetch_market_data("2026-12-18", ["MSFT"])
    prompt = build_analysis_prompt(data)
    assert "MSFT" in prompt
    assert "2026-12-18" in prompt
    assert "JSON" in prompt


def test_parse_report_output_valid():
    raw = {"summary": "Flat session.", "signals": [{"symbol": "AAPL", "direction": "hold", "note": ""}], "proposals": []}
    out = parse_report_output(raw)
    assert out["summary"] == "Flat session."
    assert len(out["signals"]) == 1


def test_parse_report_output_missing_summary_raises():
    with pytest.raises(ValueError, match="summary"):
        parse_report_output({"signals": [], "proposals": []})


# ---------------------------------------------------------------------------
# Domain code has no neuros imports
# ---------------------------------------------------------------------------


def test_src_report_no_neuros_import():
    import importlib.util
    spec = importlib.util.spec_from_file_location("_check_report", _TC_ROOT / "src" / "report.py")
    src = spec.loader.get_source("_check_report")  # type: ignore[union-attr]
    assert "import neuros" not in src
    assert "from neuros" not in src


# ---------------------------------------------------------------------------
# Level-2 workflow — local mode (NeurOs service off)
# ---------------------------------------------------------------------------


def test_workflow_runs_and_records_artifact(tmp_path):
    # run_daily_report already imported at module top
    import neuros.runtime as rt

    # Patch db_path so each test gets an isolated SQLite store.
    orig_init = rt.workflow.__wrapped__ if hasattr(rt.workflow, "__wrapped__") else None

    db = str(tmp_path / "state.sqlite")
    # Run via the workflow module directly; patch the store path via monkeypatching
    # the StateStore constructor argument through the runtime's _current_run default.
    # Easier: re-wrap the workflow with an explicit db_path.
    import neuros
    from src.report import get_watchlist, fetch_market_data, build_analysis_prompt
    from workflows.daily_report import _call_analyst, _REPORT_SCHEMA

    @neuros.workflow(name="daily-report", project="trading-council", token_budget=50_000, db_path=db)
    def _test_workflow(date_str: str, symbols: list[str]):
        import neuros as _n
        market_data = _n.step("fetch-data", fn=fetch_market_data, args=[date_str, symbols])
        prompt = build_analysis_prompt(market_data)
        raw = _n.agent("analyze", fn=_call_analyst, inputs={"prompt": prompt}, schema=_REPORT_SCHEMA)
        from src.report import parse_report_output
        report = parse_report_output(raw)
        return _n.artifact("daily-report", kind="report", content=report,
                            metadata={"date": date_str, "symbols": symbols})

    syms = ["AAPL", "NVDA"]
    rec = _test_workflow("2026-12-18", syms)

    assert rec["kind"] == "report"
    assert rec["content"]["summary"]
    assert "date" in rec["metadata"]

    store = StateStore(db)
    runs = store.list_runs(project="trading-council")
    assert len(runs) == 1
    assert runs[0]["status"] == "completed"

    tokens_first = runs[0]["tokens_used"]
    assert tokens_first > 0, "first run must charge tokens"


# ---------------------------------------------------------------------------
# Token baseline: record first-run token count
# ---------------------------------------------------------------------------


def test_token_baseline_recorded(tmp_path):
    """First run charges tokens; second run with same inputs costs 0 (cache hit)."""
    import neuros

    db = str(tmp_path / "state.sqlite")

    @neuros.workflow(name="daily-report", project="trading-council", token_budget=50_000, db_path=db)
    def _wf(date_str: str, symbols: list[str]):
        import neuros as _n
        data = _n.step("fetch-data", fn=fetch_market_data, args=[date_str, symbols])
        prompt = build_analysis_prompt(data)
        raw = _n.agent("analyze", fn=_call_analyst, inputs={"prompt": prompt}, schema=_REPORT_SCHEMA)
        report = parse_report_output(raw)
        return _n.artifact("daily-report", kind="report", content=report,
                            metadata={"date": date_str})

    date_str = "2026-12-18"
    symbols = ["AAPL", "MSFT", "NVDA", "META", "AMZN"]

    # First run — agent executes, tokens > 0.
    _wf(date_str, symbols)
    store = StateStore(db)
    runs = store.list_runs(project="trading-council")
    baseline_tokens = runs[0]["tokens_used"]
    assert baseline_tokens > 0, f"expected token baseline > 0, got {baseline_tokens}"

    # Second run — identical inputs → 0-token cache hit.
    _wf(date_str, symbols)
    runs2 = store.list_runs(project="trading-council")
    second_run = runs2[0]  # most recent first
    assert second_run["tokens_used"] == 0, (
        f"expected 0 tokens on cache hit, got {second_run['tokens_used']}"
    )
    analyze_step = next(s for s in second_run["steps"] if s["name"] == "analyze")
    assert analyze_step["status"] == "skipped_cached"

    # Emit baseline for docs.
    print(f"\nTOKEN BASELINE: first_run={baseline_tokens}, second_run(cache_hit)=0")


# ---------------------------------------------------------------------------
# Manifest validation
# ---------------------------------------------------------------------------


def test_manifest_valid():
    from neuros.contracts import validate_manifest

    manifest_path = _TC_ROOT / "neuros.yaml"
    result = validate_manifest(manifest_path)
    assert result["ok"] is True, result.get("errors")


def test_manifest_schedule_declared():
    manifest_path = _TC_ROOT / "neuros.yaml"
    with open(manifest_path) as f:
        manifest = yaml.safe_load(f)

    wf = manifest["workflows"]["daily-report"]
    assert "schedule" in wf, "daily-report must declare a cron schedule"
    assert wf.get("level") == 2
    assert wf.get("timezone") == "America/Los_Angeles"


def test_manifest_no_level1_fallback():
    """The daily-report must be a Level-2 workflow with an SDK entrypoint."""
    manifest_path = _TC_ROOT / "neuros.yaml"
    with open(manifest_path) as f:
        manifest = yaml.safe_load(f)
    wf = manifest["workflows"]["daily-report"]
    assert wf.get("level") == 2
    assert wf.get("entrypoint"), "Level-2 workflow must declare an entrypoint"
