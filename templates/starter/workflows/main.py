"""Level-2 workflow implementation using the NeurOs SDK primitives."""

from __future__ import annotations

from typing import Any


def run_full(run_id: str | None = None, store: Any = None) -> dict[str, Any]:
    """Main workflow entrypoint — replace with your logic."""
    # In a real workflow you would use @neuros.workflow / @neuros.step / @neuros.agent.
    # For the starter, we keep it dependency-free so it works without the service.
    return {"status": "ok", "message": "Starter workflow ran successfully."}
