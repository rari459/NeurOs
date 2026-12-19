"""Standalone entry point — works with the NeurOs service off.

Usage:
    python run.py daily-report [--date YYYY-MM-DD] [--symbols AAPL,NVDA]
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import date


def cmd_daily_report(date_str: str, symbols: list[str] | None) -> None:
    from workflows.daily_report import run_daily_report

    result = run_daily_report(date_str=date_str, symbols=symbols or None)
    print(json.dumps(result, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run.py", description="Trading Council NeurOs workflows")
    sub = parser.add_subparsers(dest="command")

    dr = sub.add_parser("daily-report", help="Run the daily research report")
    dr.add_argument("--date", default=date.today().isoformat(), help="ISO date (default: today)")
    dr.add_argument("--symbols", default="", help="Comma-separated watchlist override")

    args = parser.parse_args(argv)
    if args.command == "daily-report":
        symbols = [s.strip() for s in args.symbols.split(",") if s.strip()] or None
        cmd_daily_report(args.date, symbols)
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
