"""Level-2 Trading Council daily-report workflow.

Orchestrates: data fetch (step) → LLM analysis (agent, cached) → artifact.

Domain logic lives in src/report.py and is free of neuros imports.
The agent function (_call_analyst) is the only point that invokes an LLM;
swap it for a real model call in production.
"""

from __future__ import annotations

from datetime import date
from typing import Any

import neuros
from src.report import (
    build_analysis_prompt,
    fetch_market_data,
    get_watchlist,
    parse_report_output,
)


def _call_analyst(prompt: str) -> tuple[dict, int]:
    """Agent function called by neuros.agent().

    Returns (output_dict, tokens_used).  Replace the stub body with a real
    Claude / model-API call; the token count drives the 0-token-skip cache.
    The stub returns a fixed token count so tests record a stable baseline.
    """
    # Stub output — replace with:
    #   response = anthropic_client.messages.create(...)
    #   return (json.loads(response.content[0].text), response.usage.input_tokens + response.usage.output_tokens)
    output = {
        "summary": f"Stub daily report generated from prompt ({len(prompt)} chars).",
        "signals": [],
        "proposals": [],
    }
    tokens = len(prompt) // 4  # ~1 token per 4 chars: stable, deterministic stub baseline
    return (output, tokens)


_REPORT_SCHEMA = {
    "type": "object",
    "required": ["summary", "signals", "proposals"],
    "properties": {
        "summary": {"type": "string", "minLength": 1},
        "signals": {"type": "array"},
        "proposals": {"type": "array"},
    },
}


@neuros.workflow(name="daily-report", project="trading-council", token_budget=50_000)
def run_daily_report(
    date_str: str | None = None,
    symbols: list[str] | None = None,
) -> dict[str, Any]:
    """DBOS-scheduled read-only daily report for the Trading Council.

    Runs Mon/Thu at 05:52 PT (declared in neuros.yaml).  Identical inputs
    return a 0-token cache hit on the agent step.

    Args:
        date_str: ISO date string (YYYY-MM-DD).  Defaults to today.
        symbols:  Watchlist override.  Defaults to src.report.get_watchlist().

    Returns:
        The neuros artifact record (id, run_id, name, kind, digest, content, …).
    """
    resolved_date = date_str or date.today().isoformat()
    resolved_symbols = symbols or get_watchlist()

    # Deterministic step: data fetch is checkpointed so a crash-resume skips it.
    market_data: dict = neuros.step(
        "fetch-data",
        fn=fetch_market_data,
        args=[resolved_date, resolved_symbols],
    )

    # Agent step: SHA-256 input hash ensures identical inputs cost 0 tokens.
    prompt = build_analysis_prompt(market_data)
    raw_report: dict = neuros.agent(
        "analyze",
        fn=_call_analyst,
        inputs={"prompt": prompt},
        schema=_REPORT_SCHEMA,
    )

    report = parse_report_output(raw_report)

    rec = neuros.artifact(
        "daily-report",
        kind="report",
        content=report,
        metadata={"date": resolved_date, "symbols": resolved_symbols},
    )
    return rec
