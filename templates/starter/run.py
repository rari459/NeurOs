"""Standalone entry point — works with the NeurOs service off."""

from __future__ import annotations

import sys


def hello() -> None:
    print("Hello from my-project! Edit run.py to implement your workflow.")


def full() -> None:
    from workflows.main import run_full

    result = run_full()
    print(result)


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else "hello"
    if cmd == "hello":
        hello()
    elif cmd == "full":
        full()
    else:
        print(f"Unknown command: {cmd}")
        sys.exit(1)
