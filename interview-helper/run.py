"""Standalone entry point — works with the NeurOs service off.

Usage:
    python run.py prep-session [--role ROLE] [--company COMPANY] [--description TEXT]
"""

from __future__ import annotations

import argparse
import json
import sys


def cmd_prep_session(role: str | None, company: str | None, description: str | None) -> None:
    from workflows.prep_session import run_prep_session

    result = run_prep_session(role=role or None, company=company or None, description=description or None)
    print(json.dumps(result, indent=2, default=str))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="run.py", description="Interview Helper NeurOs workflows")
    sub = parser.add_subparsers(dest="command")

    ps = sub.add_parser("prep-session", help="Run an interview prep session")
    ps.add_argument("--role", default="", help="Job title (default: Software Engineer)")
    ps.add_argument("--company", default="", help="Company name (default: Acme Corp)")
    ps.add_argument("--description", default="", help="Job description text")

    args = parser.parse_args(argv)
    if args.command == "prep-session":
        cmd_prep_session(
            args.role or None,
            args.company or None,
            args.description or None,
        )
        return 0

    parser.print_help()
    return 1


if __name__ == "__main__":
    sys.exit(main())
