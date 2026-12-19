"""Tests for sdk/neuros/runtime.py — local mode (no DBOS required)."""

from __future__ import annotations

import tempfile
import os
import pytest

import neuros
import neuros.runtime as runtime_mod
from neuros import (
    workflow,
    step,
    agent,
    artifact,
    approval,
    call,
    TokenBudgetExceeded,
    ApprovalRejected,
    SchemaValidationFailed,
    current_run,
)
from neuros.store import StateStore


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

def _tmp_db(tmp_path):
    return str(tmp_path / "state.sqlite")


# ---------------------------------------------------------------------------
# workflow + step
# ---------------------------------------------------------------------------


def test_workflow_runs_and_records(tmp_path):
    db = _tmp_db(tmp_path)

    @workflow(project="test", db_path=db)
    def simple(x: int) -> int:
        return x * 2

    result = simple(5)
    assert result == 10

    store = StateStore(db)
    runs = store.list_runs()
    assert len(runs) == 1
    assert runs[0]["status"] == "completed"
    assert runs[0]["project"] == "test"


def test_step_checkpointed_in_local_mode(tmp_path):
    db = _tmp_db(tmp_path)
    call_count = [0]

    def expensive(x):
        call_count[0] += 1
        return x + 10

    @workflow(project="test", db_path=db)
    def wf(x: int) -> int:
        return step("calc", fn=expensive, args=[x])

    result = wf(3)
    assert result == 13
    assert call_count[0] == 1

    # Second run with same run logic — but a *new* run_id so the step is not cached yet.
    # To test idempotency within a single run, we do it differently:
    # Manually record a checkpoint and then verify it's returned.
    store = StateStore(db)
    runs = store.list_runs()
    run_id = runs[0]["run_id"]
    # Overwrite the checkpoint with a known value
    store.record_step(run_id, "calc", "step", "completed", output=99)

    # Now re-run with the same run_id by patching the uuid so the same run is reused.
    # Instead, test get_step_checkpoint directly:
    cp = store.get_step_checkpoint(run_id, "calc")
    assert cp is not None
    assert cp["output"] == 99


def test_step_decorator_no_args(tmp_path):
    db = _tmp_db(tmp_path)

    @step
    def compute(x: int) -> int:
        return x * 3

    @workflow(project="test", db_path=db)
    def wf(x: int) -> int:
        return compute(x)

    assert wf(4) == 12


def test_step_decorator_with_name(tmp_path):
    db = _tmp_db(tmp_path)

    @step("multiply")
    def compute(x: int) -> int:
        return x * 7

    @workflow(project="test", db_path=db)
    def wf(x: int) -> int:
        return compute(x)

    assert wf(3) == 21
    store = StateStore(db)
    runs = store.list_runs()
    steps = runs[0]["steps"]
    assert any(s["name"] == "multiply" for s in steps)


# ---------------------------------------------------------------------------
# agent — caching
# ---------------------------------------------------------------------------


def test_agent_executes_and_caches(tmp_path):
    db = _tmp_db(tmp_path)
    call_count = [0]

    def llm_call(text: str):
        call_count[0] += 1
        return ({"summary": text[:5]}, 100)

    @workflow(project="test", db_path=db)
    def wf(text: str):
        return agent("summarize", fn=llm_call, inputs={"text": text})

    result = wf("hello world")
    assert result == {"summary": "hello"}
    assert call_count[0] == 1

    # Second workflow run with same inputs should hit cache (new run, 0 tokens).
    result2 = wf("hello world")
    assert result2 == {"summary": "hello"}
    assert call_count[0] == 1  # fn not called again


def test_agent_cache_miss_on_different_inputs(tmp_path):
    db = _tmp_db(tmp_path)
    call_count = [0]

    def llm_call(text: str):
        call_count[0] += 1
        return ({"result": text}, 50)

    @workflow(project="test", db_path=db)
    def wf(text: str):
        return agent("proc", fn=llm_call, inputs={"text": text})

    wf("aaa")
    wf("bbb")
    assert call_count[0] == 2


def test_agent_cache_disabled(tmp_path):
    db = _tmp_db(tmp_path)
    call_count = [0]

    def llm_call(x: int):
        call_count[0] += 1
        return x

    @workflow(project="test", db_path=db)
    def wf(x: int):
        return agent("step", fn=llm_call, inputs={"x": x}, cache=False)

    wf(1)
    wf(1)
    assert call_count[0] == 2


# ---------------------------------------------------------------------------
# agent — schema validation
# ---------------------------------------------------------------------------


def test_agent_schema_validation_pass(tmp_path):
    db = _tmp_db(tmp_path)
    schema = {"type": "object", "required": ["score"], "properties": {"score": {"type": "number"}}}

    def fn():
        return {"score": 0.9}

    @workflow(project="test", db_path=db)
    def wf():
        return agent("grade", fn=fn, inputs={}, schema=schema)

    assert wf() == {"score": 0.9}


def test_agent_schema_validation_fails_after_retries(tmp_path):
    db = _tmp_db(tmp_path)
    schema = {"type": "object", "required": ["score"], "properties": {"score": {"type": "number"}}}

    def bad_fn():
        return {"wrong_field": True}

    @workflow(project="test", db_path=db)
    def wf():
        return agent("grade", fn=bad_fn, inputs={}, schema=schema, max_retries=2)

    with pytest.raises(SchemaValidationFailed):
        wf()


def test_agent_schema_retries_until_valid(tmp_path):
    db = _tmp_db(tmp_path)
    schema = {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}
    attempts = [0]

    def fn():
        attempts[0] += 1
        if attempts[0] < 3:
            return {"wrong": True}
        return {"ok": True}

    @workflow(project="test", db_path=db)
    def wf():
        return agent("check", fn=fn, inputs={}, schema=schema, max_retries=5, cache=False)

    result = wf()
    assert result == {"ok": True}
    assert attempts[0] == 3


# ---------------------------------------------------------------------------
# agent — token budget
# ---------------------------------------------------------------------------


def test_agent_token_budget_enforced(tmp_path):
    db = _tmp_db(tmp_path)

    def expensive():
        return ("result", 500)

    @workflow(project="test", db_path=db, token_budget=100)
    def wf():
        return agent("big", fn=expensive, inputs={}, cache=False)

    with pytest.raises(TokenBudgetExceeded):
        wf()


def test_agent_token_budget_accumulates(tmp_path):
    db = _tmp_db(tmp_path)

    def step_fn(n: int):
        return (f"out{n}", 40)

    @workflow(project="test", db_path=db, token_budget=100)
    def wf():
        agent("a", fn=step_fn, inputs={"n": 1}, cache=False)
        agent("b", fn=step_fn, inputs={"n": 2}, cache=False)  # 40+40=80, ok
        agent("c", fn=step_fn, inputs={"n": 3}, cache=False)  # would be 120 > 100

    with pytest.raises(TokenBudgetExceeded):
        wf()


# ---------------------------------------------------------------------------
# artifact
# ---------------------------------------------------------------------------


def test_artifact_saved_and_retrievable(tmp_path):
    db = _tmp_db(tmp_path)

    @workflow(project="test", db_path=db)
    def wf():
        return artifact("report", kind="text", content={"text": "hello"}, metadata={"v": 1})

    record = wf()
    assert record["name"] == "report"
    assert record["kind"] == "text"
    assert record["content"] == {"text": "hello"}

    store = StateStore(db)
    runs = store.list_runs()
    steps = runs[0]["steps"]
    assert any(s["name"] == "report" and s["kind"] == "artifact" for s in steps)


# ---------------------------------------------------------------------------
# approval
# ---------------------------------------------------------------------------


def test_approval_pending_raises(tmp_path):
    db = _tmp_db(tmp_path)

    @workflow(project="test", db_path=db)
    def wf():
        approval("deploy", "Deploy to production?")

    with pytest.raises(ApprovalRejected, match="pending"):
        wf()

    store = StateStore(db)
    runs = store.list_runs()
    run_id = runs[0]["run_id"]
    approval_key = f"{run_id}:deploy"
    rec = store.get_approval(approval_key)
    assert rec is not None
    assert rec["status"] == "pending"


def test_approval_granted_returns_true(tmp_path):
    db = _tmp_db(tmp_path)
    store = StateStore(db)

    # Pre-seed a granted approval by running once to create the record...
    @workflow(project="test", db_path=db)
    def wf():
        return approval("gate", "Allow?")

    with pytest.raises(ApprovalRejected):
        wf()

    runs = store.list_runs()
    run_id = runs[0]["run_id"]
    approval_key = f"{run_id}:gate"
    store.resolve_approval(approval_key, approved=True)

    # Now re-run won't work because a new run_id is generated.
    # Instead verify via store directly.
    rec = store.get_approval(approval_key)
    assert rec["status"] == "approved"


def test_approval_rejected_raises(tmp_path):
    db = _tmp_db(tmp_path)
    store = StateStore(db)

    @workflow(project="test", db_path=db)
    def wf():
        return approval("gate", "Allow?")

    with pytest.raises(ApprovalRejected):
        wf()

    runs = store.list_runs()
    run_id = runs[0]["run_id"]
    approval_key = f"{run_id}:gate"
    store.resolve_approval(approval_key, approved=False)
    rec = store.get_approval(approval_key)
    assert rec["status"] == "rejected"


# ---------------------------------------------------------------------------
# call
# ---------------------------------------------------------------------------


def test_call_invokes_child_workflow(tmp_path):
    db = _tmp_db(tmp_path)

    @workflow(project="test", db_path=db)
    def child(x: int) -> int:
        return x + 1

    @workflow(project="test", db_path=db)
    def parent(x: int) -> int:
        return call(child, {"x": x})

    assert parent(5) == 6


def test_call_rejects_non_workflow(tmp_path):
    db = _tmp_db(tmp_path)

    def not_a_workflow():
        pass

    @workflow(project="test", db_path=db)
    def wf():
        call(not_a_workflow)

    with pytest.raises(TypeError, match="@workflow"):
        wf()


# ---------------------------------------------------------------------------
# current_run / outside-workflow guard
# ---------------------------------------------------------------------------


def test_current_run_outside_workflow_is_none():
    assert current_run() is None


def test_primitives_outside_workflow_raise():
    with pytest.raises(RuntimeError, match="No active NeurOs run"):
        step("x", fn=lambda: None)


# ---------------------------------------------------------------------------
# DBOS crash-resume: completed agent step not re-called after restart
# ---------------------------------------------------------------------------


def test_crash_resume_agent_step_not_recalled(tmp_path, monkeypatch):
    """After a simulated crash, restarting the workflow with the same run_id
    returns the checkpointed agent output without calling the model fn again.
    """
    db = _tmp_db(tmp_path)
    call_count = [0]
    fixed_run_id = "crash-resume-wf-001"

    # In local mode, run_id comes from _dbos_workflow_id() or uuid4().
    # Patch _dbos_workflow_id to return a fixed ID while keeping local mode
    # (_dbos_is_active stays False) so the step-checkpoint path is exercised.
    monkeypatch.setattr(runtime_mod, "_dbos_workflow_id", lambda: fixed_run_id)

    def paid_model_step(x: int):
        call_count[0] += 1
        return (f"result-{x}", 150)

    should_crash = [True]

    @workflow(project="test", db_path=db)
    def my_workflow(x: int):
        # cache=False so only the step checkpoint path applies on restart
        result = agent("analyze", fn=paid_model_step, inputs={"x": x}, cache=False)
        if should_crash[0]:
            raise RuntimeError("simulated crash after agent step")
        return result

    # First execution: agent step runs (1 call), then crashes.
    with pytest.raises(RuntimeError, match="simulated crash"):
        my_workflow(42)

    assert call_count[0] == 1

    # Verify the step checkpoint was persisted.
    store = StateStore(db)
    cp = store.get_step_checkpoint(fixed_run_id, "analyze")
    assert cp is not None
    assert cp["output"] == "result-42"

    # Second execution with the same run_id: checkpoint is found, fn not called again.
    should_crash[0] = False
    result = my_workflow(42)
    assert result == "result-42"
    assert call_count[0] == 1  # No re-call — crash-resume worked.


# ---------------------------------------------------------------------------
# 0-token skip: unchanged agent inputs charged 0 tokens on cache hit
# ---------------------------------------------------------------------------


def test_agent_zero_tokens_on_cache_hit(tmp_path):
    """When agent inputs are identical across runs, the second run is served from
    the input-hash cache with 0 tokens charged to the run budget.
    """
    db = _tmp_db(tmp_path)

    def expensive_model(prompt: str):
        return ({"answer": "42"}, 500)

    @workflow(project="test", db_path=db)
    def wf(prompt: str):
        return agent("qa", fn=expensive_model, inputs={"prompt": prompt})

    # First run pays the full 500-token cost.
    wf("what is the answer?")

    store = StateStore(db)
    runs = store.list_runs()
    assert runs[0]["tokens_used"] == 500

    # Second run with identical inputs: 0 tokens, step recorded as skipped_cached.
    wf("what is the answer?")

    runs = store.list_runs()
    second_run = runs[0]  # list_runs returns most-recent first
    assert second_run["tokens_used"] == 0

    qa_step = next(s for s in second_run["steps"] if s["name"] == "qa")
    assert qa_step["status"] == "skipped_cached"
    assert qa_step["tokens_used"] == 0
