"""Tests for capabilities/ (bounded_review_loop) and cross-project call() + approval()
surviving restarts.

Uses unittest.TestCase so it runs with both ``python3 -m unittest`` (stdlib only)
and ``pytest``.
"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import neuros
import neuros.runtime as runtime_mod
from capabilities import bounded_review_loop
from neuros import ApprovalRejected, approval, call, step, workflow
from neuros.store import StateStore


class TestBoundedReviewLoop(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self._tmp.name) / "state.sqlite")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_approves_on_first_round(self) -> None:
        calls = {"produce": 0, "review": 0}

        def produce(topic: str, round: int, feedback: str | None) -> tuple[dict, int]:
            calls["produce"] += 1
            return ({"topic": topic, "draft": f"v{round}"}, 100)

        def review(draft: dict, round: int) -> tuple[dict, int]:
            calls["review"] += 1
            return ({"approved": True, "feedback": "looks good"}, 50)

        @workflow(name="review-pass", project="trading-council", db_path=self.db)
        def wf() -> dict:
            return bounded_review_loop(
                "daily-report",
                producer_fn=produce,
                reviewer_fn=review,
                producer_inputs={"topic": "NVDA"},
                max_rounds=2,
            )

        res = wf()
        self.assertEqual(res["status"], "approved")
        self.assertEqual(res["rounds"], 1)
        self.assertEqual(res["output"], {"topic": "NVDA", "draft": "v1"})
        self.assertEqual(calls, {"produce": 1, "review": 1})

    def test_revises_with_feedback_and_approves_on_round_2(self) -> None:
        seen_feedback: list[str | None] = []

        def produce(topic: str, round: int, feedback: str | None) -> tuple[dict, int]:
            seen_feedback.append(feedback)
            return ({"topic": topic, "draft": f"v{round}", "fixed": feedback is not None}, 80)

        def review(draft: dict, round: int) -> tuple[dict, int]:
            if round == 1:
                return ({"approved": False, "feedback": "add risk section"}, 40)
            return ({"approved": True, "feedback": "approved after revision"}, 40)

        @workflow(name="prep-review", project="interview-helper", db_path=self.db)
        def wf() -> dict:
            return bounded_review_loop(
                "prep-session",
                producer_fn=produce,
                reviewer_fn=review,
                producer_inputs={"topic": "distributed-systems"},
                max_rounds=2,
            )

        res = wf()
        self.assertEqual(res["status"], "approved")
        self.assertEqual(res["rounds"], 2)
        self.assertTrue(res["output"]["fixed"])
        self.assertEqual(seen_feedback, [None, "add risk section"])
        self.assertEqual(len(res["reviews"]), 2)

    def test_exhausted_without_escalation(self) -> None:
        def produce(round: int, feedback: str | None) -> dict:
            return {"draft": f"attempt-{round}"}

        def review(draft: dict, round: int) -> dict:
            return {"approved": False, "feedback": f"still missing detail ({round})"}

        @workflow(name="exhaust-no-esc", project="trading-council", db_path=self.db)
        def wf() -> dict:
            return bounded_review_loop(
                "council-pass",
                producer_fn=produce,
                reviewer_fn=review,
                max_rounds=2,
                escalate_on_exhaustion=False,
            )

        res = wf()
        self.assertEqual(res["status"], "exhausted")
        self.assertEqual(res["rounds"], 2)
        self.assertEqual(res["output"], {"draft": "attempt-2"})

    def test_exhausted_escalates_to_approval_and_resumes_after_restart(self) -> None:
        calls = {"produce": 0, "review": 0}
        fixed_run_id = "review-loop-escalation-001"

        def produce(round: int, feedback: str | None) -> tuple[dict, int]:
            calls["produce"] += 1
            return ({"draft": f"attempt-{round}"}, 60)

        def review(draft: dict, round: int) -> tuple[dict, int]:
            calls["review"] += 1
            return ({"approved": False, "feedback": "needs human sign-off"}, 30)

        @workflow(name="exhaust-esc", project="interview-helper", db_path=self.db)
        def wf() -> dict:
            return bounded_review_loop(
                "prep-session",
                producer_fn=produce,
                reviewer_fn=review,
                max_rounds=2,
                escalate_on_exhaustion=True,
                cache=False,
            )

        with mock.patch.object(runtime_mod, "_dbos_workflow_id", return_value=fixed_run_id):
            with self.assertRaises(ApprovalRejected):
                wf()

            self.assertEqual(calls, {"produce": 2, "review": 2})

            store = StateStore(self.db)
            approval_key = f"{fixed_run_id}:prep-session:review-exhausted"
            rec = store.get_approval(approval_key)
            self.assertIsNotNone(rec)
            self.assertEqual(rec["status"], "pending")

            # Human approves in Paperclip inbox -> resolve approval and restart workflow.
            store.resolve_approval(approval_key, approved=True)

            res = wf()
            self.assertEqual(res["status"], "escalated_approved")
            self.assertEqual(res["rounds"], 2)
            # Producer and reviewer were NOT re-called after restart (checkpointed).
            self.assertEqual(calls, {"produce": 2, "review": 2})

    def test_rejects_invalid_max_rounds(self) -> None:
        @workflow(name="bad-rounds", project="test", db_path=self.db)
        def wf() -> dict:
            return bounded_review_loop(
                "bad",
                producer_fn=lambda **kw: {},
                reviewer_fn=lambda **kw: {"approved": True},
                max_rounds=0,
            )

        with self.assertRaises(ValueError):
            wf()


class TestCrossProjectCallAndApprovalRestart(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.db = str(Path(self._tmp.name) / "state.sqlite")

    def tearDown(self) -> None:
        self._tmp.cleanup()

    def test_version_pinned_call_mismatch_raises(self) -> None:
        @workflow(name="daily-report", project="trading-council", version="0.1", db_path=self.db)
        def child(symbol: str) -> dict:
            return {"symbol": symbol, "ver": "0.1"}

        @workflow(name="prep-with-market", project="interview-helper", version="0.1", db_path=self.db)
        def parent(symbol: str) -> dict:
            return call(child, {"symbol": symbol}, version="0.2")

        with self.assertRaises(ValueError) as ctx:
            parent("NVDA")
        self.assertIn("Version mismatch", str(ctx.exception))

    def test_cross_project_call_survives_crash_restart(self) -> None:
        child_calls = [0]
        should_crash = [True]
        parent_run_id = "cross-project-parent-001"

        @workflow(name="daily-report", project="trading-council", version="0.1", db_path=self.db)
        def trading_child(symbol: str) -> dict:
            child_calls[0] += 1
            return {"project": "trading-council", "symbol": symbol, "score": 95}

        @workflow(name="prep-brief", project="interview-helper", version="0.1", db_path=self.db)
        def interview_parent(symbol: str) -> dict:
            market = call(
                trading_child,
                {"symbol": symbol},
                workflow_id=f"{parent_run_id}:child:trading-council",
                version="0.1",
            )
            if should_crash[0]:
                raise RuntimeError("simulated host restart after cross-project call")
            return step("format-brief", fn=lambda m: {"brief": m["symbol"], "score": m["score"]}, args=[market])

        with mock.patch.object(runtime_mod, "_dbos_workflow_id", return_value=parent_run_id):
            with self.assertRaises(RuntimeError):
                interview_parent("AAPL")

            self.assertEqual(child_calls[0], 1)

            # Simulate restart: same parent_run_id, crash condition cleared.
            should_crash[0] = False
            result = interview_parent("AAPL")
            self.assertEqual(result, {"brief": "AAPL", "score": 95})
            # Cross-project child was NOT re-executed on restart.
            self.assertEqual(child_calls[0], 1)

    def test_cross_project_call_with_approval_gate_survives_restart(self) -> None:
        child_calls = [0]
        parent_run_id = "cross-project-approval-001"

        @workflow(name="daily-report", project="trading-council", version="0.1", db_path=self.db)
        def trading_child(symbol: str) -> dict:
            child_calls[0] += 1
            return {"symbol": symbol, "summary": "strong momentum"}

        @workflow(name="publish-brief", project="interview-helper", version="0.1", db_path=self.db)
        def interview_parent(symbol: str) -> dict:
            report = call(
                trading_child,
                {"symbol": symbol},
                workflow_id=f"{parent_run_id}:child:daily-report",
                version="0.1",
            )
            approval(
                "publish-signoff",
                summary=f"Approve publishing brief for {symbol}",
                details={"report": report},
            )
            return {"published": True, "report": report}

        with mock.patch.object(runtime_mod, "_dbos_workflow_id", return_value=parent_run_id):
            # First run: child executes, then parent pauses at approval gate.
            with self.assertRaises(ApprovalRejected):
                interview_parent("MSFT")

            self.assertEqual(child_calls[0], 1)

            store = StateStore(self.db)
            runs = store.list_runs()
            parent_rec = next(r for r in runs if r["run_id"] == parent_run_id)
            self.assertEqual(parent_rec["status"], "waiting_approval")

            approval_key = f"{parent_run_id}:publish-signoff"
            store.resolve_approval(approval_key, approved=True)

            # Restart after approval: child is served from checkpoint, approval passes.
            result = interview_parent("MSFT")
            self.assertEqual(
                result,
                {"published": True, "report": {"symbol": "MSFT", "summary": "strong momentum"}},
            )
            self.assertEqual(child_calls[0], 1)


if __name__ == "__main__":
    unittest.main()
