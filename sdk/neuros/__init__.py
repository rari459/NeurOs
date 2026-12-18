"""NeurOs SDK — standalone platform library for reliable, token-efficient agentic workflows.

Public surface (v0.2 contract):
  workflow   – decorator: durable, checkpointed workflow function
  step       – decorator/function: deterministic code step (checkpointed)
  agent      – function: bounded model step with input-hash caching, schema
                         validation, and token accounting
  artifact   – function: durable typed output record linked to run/inputs
  approval   – function: durable pause/wait surfaced to the Paperclip inbox
  call       – function: invoke another workflow (same or linked project)
"""

from .runtime import (
    RunContext,
    SchemaValidationFailed,
    TokenBudgetExceeded,
    ApprovalRejected,
    agent,
    approval,
    artifact,
    call,
    current_run,
    step,
    workflow,
)

__version__ = "0.2.0"

__all__ = [
    # Six public SDK primitives
    "workflow",
    "step",
    "agent",
    "artifact",
    "approval",
    "call",
    # Runtime utilities
    "current_run",
    "RunContext",
    # Exceptions
    "TokenBudgetExceeded",
    "ApprovalRejected",
    "SchemaValidationFailed",
]
