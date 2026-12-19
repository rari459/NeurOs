"""Domain logic for the Trading Council daily report.

No neuros imports — this module is independently testable and usable.
All market access is read-only research; no brokerage writes here.
"""

from __future__ import annotations

from datetime import date


WATCHLIST: list[str] = ["AAPL", "MSFT", "NVDA", "META", "AMZN"]


def get_watchlist() -> list[str]:
    """Return the default read-only research watchlist."""
    return list(WATCHLIST)


def fetch_market_data(date_str: str, symbols: list[str]) -> dict:
    """Fetch read-only market data for the given date and symbols.

    Production implementation calls a market data provider. This stub returns
    a deterministic placeholder so the workflow runs offline and in tests
    without network access or brokerage credentials.
    """
    return {
        "date": date_str,
        "symbols": symbols,
        "prices": {sym: _stub_price(sym, date_str) for sym in symbols},
        "note": "stub — replace with real market-data provider",
    }


def _stub_price(symbol: str, date_str: str) -> dict:
    base = sum(ord(c) for c in symbol) + sum(int(d) for d in date_str if d.isdigit())
    close = round(100 + (base % 400), 2)
    return {"close": close, "change_pct": round((base % 10) - 5, 2)}


def build_analysis_prompt(market_data: dict) -> str:
    """Format market data into a concise LLM prompt for the daily report."""
    lines = [
        f"Trading Council daily report — {market_data['date']}",
        "",
        "Watchlist snapshot (read-only research; no orders):",
    ]
    for sym, price in market_data["prices"].items():
        lines.append(f"  {sym}: ${price['close']}  ({price['change_pct']:+.2f}%)")
    lines += [
        "",
        "Task: Summarise the session, flag any thesis changes, and list open proposals.",
        "Output JSON: {summary: str, signals: [{symbol, direction, note}], proposals: [str]}",
    ]
    return "\n".join(lines)


def parse_report_output(raw: dict) -> dict:
    """Validate and normalise the agent's JSON output."""
    summary = str(raw.get("summary", "")).strip()
    signals = [
        {"symbol": s.get("symbol", ""), "direction": s.get("direction", ""), "note": s.get("note", "")}
        for s in raw.get("signals", [])
        if isinstance(s, dict)
    ]
    proposals = [str(p) for p in raw.get("proposals", []) if isinstance(p, str)]
    if not summary:
        raise ValueError("Agent output missing 'summary' field")
    return {"summary": summary, "signals": signals, "proposals": proposals}
