"""NeurOs Python runtime: workflow, step, agent, artifact, approval, call primitives.

DBOS checkpointing is used when the ``dbos`` package is importable; otherwise the
runtime falls back to standalone local mode backed by StateStore (SQLite).

Public surface exported from ``neuros``:
  workflow   – decorator: durable, checkpointed workflow function
  step       – decorator/function: deterministic code step (checkpointed)
  agent      – function: bounded model step with input-hash caching, schema
                         validation, and token accounting
  artifact   – function: durable typed output record linked to run/inputs
  approval   – function: durable pause/wait surfaced to the Paperclip inbox
  call       – function: invoke another workflow (same or linked project)
"""

from __future__ import annotations

import contextvars
import functools
import uuid
from dataclasses import dataclass, field
from typing import Any, Callable

try:
    import jsonschema  # type: ignore[import]
except ImportError:
    jsonschema = None  # type: ignore[assignment]

from .store import StateStore, stable_digest
from .paperclip import PaperclipInboxLink, format_inbox_description

# ---------------------------------------------------------------------------
# Optional DBOS import
# ---------------------------------------------------------------------------

try:
    from dbos import DBOS as _DBOS, SetWorkflowID as _SetWorkflowID  # type: ignore[import]
    from dbos._registrations import _dbos_global_registry as _dbos_reg  # type: ignore[import]
    _DBOS_AVAILABLE = True

    def _dbos_is_active() -> bool:
        return getattr(_dbos_reg, "dbos", None) is not None

    def _dbos_workflow_id() -> str | None:
        if not _dbos_is_active():
            return None
        try:
            return _DBOS.workflow_id  # type: ignore[attr-defined]
        except Exception:
            return None

    class _DBOSCtx:
        def __init__(self, wid: str) -> None:
            self._ctx = _SetWorkflowID(wid) if _dbos_is_active() else None

        def __enter__(self):
            if self._ctx is not None:
                self._ctx.__enter__()
            return self

        def __exit__(self, *a):
            if self._ctx is not None:
                return self._ctx.__exit__(*a)

except ImportError:
    _DBOS_AVAILABLE = False

    def _dbos_is_active() -> bool:  # type: ignore[misc]
        return False

    def _dbos_workflow_id() -> str | None:  # type: ignore[misc]
        return None

    class _DBOSCtx:  # type: ignore[no-redef]
        def __init__(self, wid: str) -> None:
            pass

        def __enter__(self):
            return self

        def __exit__(self, *a):
            pass


# ---------------------------------------------------------------------------
# Exceptions
# ---------------------------------------------------------------------------


class TokenBudgetExceeded(RuntimeError):
    """Raised when the run-level or step-level token budget is exhausted."""


class ApprovalRejected(RuntimeError):
    """Raised when an approval gate is pending or explicitly rejected."""

    def __init__(self, message: str, *, paperclip_issue_id: str | None = None) -> None:
        super().__init__(message)
        self.paperclip_issue_id = paperclip_issue_id


class SchemaValidationFailed(ValueError):
    """Raised when agent output fails schema validation after all retries."""


# ---------------------------------------------------------------------------
# Run context
# ---------------------------------------------------------------------------


@dataclass
class RunContext:
    """Mutable per-run state threaded via contextvars."""

    run_id: str
    project: str
    workflow_name: str
    store: StateStore
    inbox: PaperclipInboxLink
    token_budget: int | None = None
    tokens_used: int = field(default=0)
    backend: str = "local"


_current_run: contextvars.ContextVar[RunContext | None] = contextvars.ContextVar(
    "_neuros_run", default=None
)


def current_run() -> RunContext | None:
    """Return the active RunContext, or None if called outside a workflow."""
    return _current_run.get()


def _require_run() -> RunContext:
    ctx = _current_run.get()
    if ctx is None:
        raise RuntimeError(
            "No active NeurOs run. This function must be called inside a @workflow function."
        )
    return ctx


# ---------------------------------------------------------------------------
# workflow decorator
# ---------------------------------------------------------------------------


def workflow(
    fn: Callable | None = None,
    *,
    name: str | None = None,
    project: str | None = None,
    version: str | None = None,
    token_budget: int | None = None,
    db_path: str | None = None,
):
    """Declare a durable, checkpointed workflow function.

    Supports DBOS checkpointing when ``dbos`` is installed; otherwise runs in
    standalone local mode using StateStore.

    Usage::

        @workflow
        def daily_report(symbol: str) -> dict:
            data = step("fetch", fn=fetch_prices, args=[symbol])
            result = agent("analyze", fn=call_llm, inputs={"data": data})
            return result

        # With options:
        @workflow(name="daily-report", project="trading-council", token_budget=10_000)
        def daily_report(symbol: str) -> dict:
            ...

    ``fn(**inputs)`` may return ``(output, tokens_used: int)`` or just ``output``.
    """

    def _decorate(func: Callable) -> Callable:
        wf_name = name or func.__name__

        # Apply DBOS.workflow() at decoration time so DBOS can register the function.
        dbos_func = func
        if _DBOS_AVAILABLE:
            try:
                dbos_func = _DBOS.workflow()(func)  # type: ignore[attr-defined]
            except Exception:
                dbos_func = func  # graceful fallback if DBOS isn't initialised yet

        @functools.wraps(func)
        def wrapper(*args, **kwargs):
            use_dbos = _dbos_is_active()
            backend = "dbos" if use_dbos else "local"

            # In DBOS mode use the DBOS-assigned workflow ID; otherwise generate one.
            run_id = _dbos_workflow_id() or str(uuid.uuid4())

            proj = project or "unknown"
            store = StateStore(db_path or ".neuros/state.sqlite")
            inbox = PaperclipInboxLink.from_env()
            input_digest = stable_digest({"args": list(args), "kwargs": kwargs})

            ctx = RunContext(
                run_id=run_id,
                project=proj,
                workflow_name=wf_name,
                store=store,
                inbox=inbox,
                token_budget=token_budget,
                tokens_used=0,
                backend=backend,
            )

            store.start_run(
                run_id=run_id,
                project=proj,
                workflow=wf_name,
                backend=backend,
                input_digest=input_digest,
            )

            token = _current_run.set(ctx)
            try:
                result = dbos_func(*args, **kwargs) if use_dbos else func(*args, **kwargs)
                store.finish_run(run_id, "completed")
                return result
            except ApprovalRejected as exc:
                error_msg = str(exc)
                # approval() already surfaced the deduplicated Paperclip inbox item.
                store.finish_run(
                    run_id,
                    "waiting_approval",
                    error=error_msg,
                    paperclip_issue_id=exc.paperclip_issue_id,
                )
                raise
            except TokenBudgetExceeded as exc:
                error_msg = str(exc)
                issue_id = inbox.post_inbox_item(
                    title=f"[NeurOs] {wf_name}: {type(exc).__name__}",
                    description=format_inbox_description(run_id, proj, wf_name, error_msg),
                    kind="failure",
                    dedupe_key=f"failure:{run_id}:{type(exc).__name__}",
                )
                store.finish_run(run_id, "failed", error=error_msg, paperclip_issue_id=issue_id)
                raise
            except Exception as exc:
                error_msg = f"{type(exc).__name__}: {exc}"
                issue_id = inbox.post_inbox_item(
                    title=f"[NeurOs] {wf_name}: unhandled error",
                    description=format_inbox_description(run_id, proj, wf_name, error_msg),
                    kind="failure",
                    dedupe_key=f"failure:{run_id}:{type(exc).__name__}",
                )
                store.finish_run(run_id, "failed", error=error_msg, paperclip_issue_id=issue_id)
                raise
            finally:
                _current_run.reset(token)

        wrapper._neuros_workflow = True  # type: ignore[attr-defined]
        wrapper._neuros_name = wf_name  # type: ignore[attr-defined]
        wrapper._neuros_project = project or "unknown"  # type: ignore[attr-defined]
        wrapper._neuros_version = version  # type: ignore[attr-defined]
        return wrapper

    if fn is not None:
        # Called as @workflow without arguments.
        return _decorate(fn)
    # Called as @workflow(...) with keyword arguments.
    return _decorate


# ---------------------------------------------------------------------------
# step decorator / function
# ---------------------------------------------------------------------------


def step(
    fn_or_name: "Callable | str | None" = None,
    *,
    fn: Callable | None = None,
    args: list | None = None,
    kwargs: dict | None = None,
):
    """Checkpoint a deterministic code step.

    Two usage modes:

    1. **Decorator** – name defaults to the function name::

        @step
        def fetch_prices(symbol: str) -> list:
            ...

        @step("fetch-prices")          # explicit name
        def fetch_prices(symbol: str) -> list:
            ...

    2. **Function call** within a workflow::

        prices = step("fetch-prices", fn=fetch_prices, args=[symbol])

    In local mode a completed step is checkpointed in StateStore; on replay the
    stored output is returned without re-executing.  In DBOS mode DBOS handles
    the checkpoint natively via its ``@DBOS.step()`` decorator.
    """
    # Function-call mode: step("name", fn=fn, args=[...], kwargs={...})
    if isinstance(fn_or_name, str) and fn is not None:
        return _run_step(fn_or_name, fn, *(args or []), **(kwargs or {}))

    # Decorator mode
    def _decorate(func: Callable) -> Callable:
        step_name = fn_or_name if isinstance(fn_or_name, str) else func.__name__

        dbos_func = func
        if _DBOS_AVAILABLE:
            try:
                dbos_func = _DBOS.step()(func)  # type: ignore[attr-defined]
            except Exception:
                dbos_func = func

        @functools.wraps(func)
        def wrapper(*a, **kw):
            target = dbos_func if _dbos_is_active() else func
            return _run_step(step_name, target, *a, **kw)

        wrapper._neuros_step = True  # type: ignore[attr-defined]
        wrapper._neuros_name = step_name  # type: ignore[attr-defined]
        return wrapper

    if callable(fn_or_name):
        # @step without arguments
        return _decorate(fn_or_name)
    # @step("name") with a string name
    return _decorate


def _run_step(name: str, fn: Callable, *args: Any, **kwargs: Any) -> Any:
    """Execute a named step with local checkpointing (no-op passthrough in DBOS mode)."""
    ctx = _require_run()

    if ctx.backend == "local":
        checkpoint = ctx.store.get_step_checkpoint(ctx.run_id, name)
        if checkpoint is not None:
            return checkpoint["output"]

    result = fn(*args, **kwargs)

    if ctx.backend == "local":
        ctx.store.record_step(ctx.run_id, name, "step", "completed", output=result)

    return result


# ---------------------------------------------------------------------------
# agent function
# ---------------------------------------------------------------------------


def agent(
    name: str,
    fn: Callable[..., Any],
    inputs: dict[str, Any],
    *,
    role: str | None = None,
    schema: dict | None = None,
    model: str | None = None,
    max_retries: int = 3,
    cache: bool = True,
    budget: int | None = None,
) -> Any:
    """Run a bounded agent step with SHA-256 input-hash caching, schema validation,
    and token accounting.

    ``fn`` is called as ``fn(**inputs)`` and should return either:

    - A plain value — ``tokens_used`` defaults to 0 (useful for tests), or
    - A tuple ``(output, tokens_used: int)``.

    When ``cache=True`` (the default) and identical ``(role, inputs, model)`` have
    been seen before, the cached output is returned immediately with 0 tokens
    charged to the run budget.

    ``schema`` must be a valid JSON Schema (Draft 2020-12).  When provided the
    output is validated before being accepted; on failure the step is retried up
    to ``max_retries`` times before raising ``SchemaValidationFailed``.

    ``budget`` overrides the run-level ``token_budget`` for this single step.
    """
    ctx = _require_run()
    _role = role or name
    cache_key = stable_digest({"role": _role, "inputs": inputs, "model": model})

    # 1. SHA-256 input-hash cache check (0-token skip on unchanged inputs).
    if cache:
        cached = ctx.store.get_cached_agent_result(cache_key)
        if cached is not None:
            ctx.store.record_step(
                ctx.run_id,
                name,
                "agent",
                "skipped_cached",
                output=cached["output"],
                tokens_used=0,
                model=cached.get("model"),
                input_digest=cache_key,
            )
            return cached["output"]

    # 2. Local step checkpoint (crash-resume within the same run).
    if ctx.backend == "local":
        checkpoint = ctx.store.get_step_checkpoint(ctx.run_id, name)
        if checkpoint is not None:
            return checkpoint["output"]

    # 3. Execute with schema-validation retries.
    output: Any = None
    tokens: int = 0
    last_exc: Exception | None = None

    for attempt in range(1, max_retries + 1):
        raw = fn(**inputs)
        # Detect (output, tokens_used) tuple protocol.
        if isinstance(raw, tuple) and len(raw) == 2 and isinstance(raw[1], int):
            output, tokens = raw
        else:
            output, tokens = raw, 0

        # Token budget enforcement.
        effective_budget = budget if budget is not None else ctx.token_budget
        if effective_budget is not None and ctx.tokens_used + tokens > effective_budget:
            raise TokenBudgetExceeded(
                f"Token budget {effective_budget} would be exceeded by agent '{name}': "
                f"current={ctx.tokens_used}, step={tokens}"
            )

        # Schema validation.
        if schema is not None:
            if jsonschema is None:
                raise ImportError("jsonschema is required when schema validation is enabled.")
            validator = jsonschema.Draft202012Validator(schema)
            errors = list(validator.iter_errors(output))
            if errors:
                msgs = "; ".join(e.message for e in errors[:3])
                last_exc = SchemaValidationFailed(
                    f"Agent '{name}' attempt {attempt}/{max_retries} output invalid: {msgs}"
                )
                if attempt < max_retries:
                    continue  # retry
                raise last_exc

        last_exc = None
        break

    # 4. Accumulate tokens on context.
    ctx.tokens_used += tokens

    # 5. Persist to cache and step log.
    if cache:
        ctx.store.save_cached_agent_result(cache_key, _role, model, output, tokens)

    ctx.store.record_step(
        ctx.run_id,
        name,
        "agent",
        "completed",
        output=output,
        tokens_used=tokens,
        model=model,
        input_digest=cache_key,
    )

    return output


# ---------------------------------------------------------------------------
# artifact function
# ---------------------------------------------------------------------------


def artifact(
    name: str,
    *,
    kind: str,
    content: Any,
    metadata: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Save a durable typed output record linked to the current run.

    Returns the artifact record dict::

        {id, run_id, name, kind, digest, content, metadata, created_at}
    """
    ctx = _require_run()
    artifact_id = f"{ctx.run_id}:{name}"
    record = ctx.store.save_artifact(
        artifact_id=artifact_id,
        run_id=ctx.run_id,
        name=name,
        kind=kind,
        content=content,
        metadata=metadata,
    )
    ctx.store.record_step(
        ctx.run_id, name, "artifact", "completed", output={"artifact_id": artifact_id}
    )
    return record


# ---------------------------------------------------------------------------
# approval function
# ---------------------------------------------------------------------------


def approval(
    key: str,
    summary: str,
    *,
    details: dict[str, Any] | None = None,
) -> bool:
    """Durable pause/wait for a human approval, surfaced to the Paperclip inbox.

    Checks the StateStore for an existing decision on ``key``:

    - ``"approved"`` → returns ``True``.
    - ``"rejected"`` → raises ``ApprovalRejected``.
    - No record or ``"pending"`` → creates a Paperclip inbox item, records the
      pending approval, and raises ``ApprovalRejected`` so the caller/workflow
      is halted until the human acts and the workflow is re-triggered.

    Call ``store.resolve_approval(approval_key, approved=True)`` to unblock a
    pending approval before re-running the workflow.
    """
    ctx = _require_run()
    approval_key = f"{ctx.run_id}:{key}"

    existing = ctx.store.get_approval(approval_key)
    issue_id: str | None = None
    if existing:
        issue_id = existing.get("paperclip_issue_id")
        if existing["status"] == "approved":
            ctx.store.record_step(
                ctx.run_id, key, "approval", "completed", output={"approved": True}
            )
            return True
        if existing["status"] == "rejected":
            ctx.store.record_step(
                ctx.run_id, key, "approval", "failed", output={"approved": False}
            )
            raise ApprovalRejected(
                f"Approval '{key}' was rejected.",
                paperclip_issue_id=issue_id,
            )
        # Still pending — reuse existing Paperclip issue without re-posting.

    if not existing:
        # First time: create the approval record and surface to Paperclip inbox.
        issue_id = ctx.inbox.post_inbox_item(
            title=f"[NeurOs] Approval required: {key}",
            description=format_inbox_description(
                ctx.run_id, ctx.project, ctx.workflow_name, summary, details
            ),
            kind="approval",
            dedupe_key=f"approval:{ctx.run_id}:{key}",
        )
        ctx.store.create_approval(
            approval_key=approval_key,
            run_id=ctx.run_id,
            summary=summary,
            details=details,
            paperclip_issue_id=issue_id,
        )

    ctx.store.record_step(
        ctx.run_id, key, "approval", "waiting", output={"approval_key": approval_key}
    )
    raise ApprovalRejected(
        f"Approval '{key}' is pending. Re-run the workflow after the approval is granted.",
        paperclip_issue_id=issue_id,
    )


# ---------------------------------------------------------------------------
# call function
# ---------------------------------------------------------------------------


def call(
    workflow_fn: Callable,
    inputs: dict[str, Any] | None = None,
    *,
    workflow_id: str | None = None,
    version: str | None = None,
) -> Any:
    """Invoke another workflow (same project or linked project, version-pinned).

    In DBOS mode a deterministic ``workflow_id`` can be supplied so the child
    workflow is idempotently re-entrant.  In local mode the child workflow runs
    inline and its completed result is checkpointed on the parent run so a
    crash-resume after ``call()`` does not re-execute the child.

    When ``version`` is provided, ``workflow_fn`` must declare a matching
    ``version`` on its ``@workflow(..., version=...)`` decorator, otherwise
    ``ValueError`` is raised.

    ``workflow_fn`` must be decorated with ``@workflow``.
    """
    if not getattr(workflow_fn, "_neuros_workflow", False):
        raise TypeError(
            f"call() target must be decorated with @workflow; got {workflow_fn!r}"
        )

    wf_name = getattr(workflow_fn, "_neuros_name", getattr(workflow_fn, "__name__", "unknown"))
    if version is not None:
        actual_version = getattr(workflow_fn, "_neuros_version", None)
        if actual_version != version:
            raise ValueError(
                f"Version mismatch calling workflow '{wf_name}': "
                f"expected {version!r}, got {actual_version!r}"
            )

    _inputs = inputs or {}
    ctx = current_run()
    step_name: str | None = None

    if ctx is not None and ctx.backend == "local":
        step_name = (
            f"call:{workflow_id}"
            if workflow_id
            else f"call:{wf_name}:{stable_digest(_inputs)[:12]}"
        )
        checkpoint = ctx.store.get_step_checkpoint(ctx.run_id, step_name)
        if checkpoint is not None:
            return checkpoint["output"]

    if _DBOS_AVAILABLE and workflow_id:
        with _DBOSCtx(workflow_id):
            result = workflow_fn(**_inputs)
    else:
        result = workflow_fn(**_inputs)

    if ctx is not None and ctx.backend == "local" and step_name is not None:
        ctx.store.record_step(ctx.run_id, step_name, "call", "completed", output=result)

    return result
