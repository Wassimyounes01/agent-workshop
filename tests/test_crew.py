"""Behavioral checks for planning, dispatch and separate review."""

import unittest
from copy import deepcopy
from functools import partial
from random import Random
from threading import Barrier
from unittest.mock import Mock

from agent_workshop.crew import Refused, plan, run


def task(key, *deps, cost=10, owns=()):
    return {
        "id": key,
        "goal": f"Prepare {key}",
        "depends_on": list(deps),
        "owns": list(owns),
        "tokens": cost,
    }


def brief(*tasks):
    return {
        "goal": "Assemble a field guide",
        "constraints": ["Use plain language"],
        "checks": ["Include a concrete example"],
        "tasks": list(tasks),
    }


def worker(job, inputs):
    return job["id"]


def review(spec, outputs):
    return {"passed": True, "evidence": "Example appears in the guide"}


class PlanningTests(unittest.TestCase):
    def test_ready_tasks_pack_in_declaration_order_when_they_fit(self):
        spec = brief(
            task("join", "b", "c"),
            task("a", cost=6),
            task("b", cost=7),
            task("c", cost=4),
            task("d", cost=2),
        )
        self.assertEqual(
            plan(spec, budget=10),
            [
                {"tasks": ["a", "c"], "tokens": 10},
                {"tasks": ["b", "d"], "tokens": 9},
                {"tasks": ["join"], "tokens": 10},
            ],
        )

    def test_plans_respect_limits_and_all_edges(self):
        rng = Random(41)
        for _ in range(32):
            jobs = []
            for i in range(28):
                deps = [str(j) for j in range(i) if rng.random() < 0.12]
                jobs.append(task(str(i), *deps, cost=rng.randint(1, 32)))
            rng.shuffle(jobs)
            index = {job["id"]: job for job in jobs}
            seen = set()
            waves = plan(brief(*jobs), slots=3, budget=32)
            self.assertEqual(waves, plan(brief(*jobs), slots=3, budget=32))
            for wave in waves:
                batch = wave["tasks"]
                self.assertTrue(1 <= len(batch) <= 3)
                self.assertEqual(len(batch), len(set(batch) - seen))
                self.assertLessEqual(wave["tokens"], 32)
                self.assertEqual(wave["tokens"], sum(index[k]["tokens"] for k in batch))
                for key in batch:
                    self.assertTrue(set(index[key]["depends_on"]) <= seen)
                seen.update(batch)
            self.assertEqual(seen, set(index))

    def test_bad_graph_never_dispatches_even_ready_peers(self):
        call = Mock()
        for jobs in [
            [task("a", "missing")],
            [task("a", "a")],
            [task("a"), task("b", "a", "a")],
            [task("a"), task("a")],
            [task("a", "b"), task("b", "c"), task("c", "a")],
        ]:
            with self.subTest(jobs=jobs), self.assertRaises(ValueError):
                run(brief(task("ready"), *jobs), call, review)
        call.assert_not_called()

    def test_typed_schema_and_bounds(self):
        valid = brief(task("a"))
        for options in [
            {"slots": 0},
            {"slots": 65},
            {"slots": True},
            {"budget": 0},
            {"budget": 9},
            {"budget": 15.0},
            {"budget": False},
        ]:
            with self.subTest(options=options), self.assertRaises(ValueError):
                plan(valid, **options)
        for invalid in [
            {},
            None,
            brief(),
            valid | {"checks": []},
            valid | {"constraints": "short"},
            valid | {"checks": [" "]},
            valid | {"goal": None},
            valid | {"extra": 1},
            brief(task("a b")),
            brief(task("a", cost=True)),
            brief(task("a", cost=0)),
            brief(task("a") | {"depends_on": [[]]}),
            brief(task("a") | {"owns": None}),
            brief(task("a") | {"goal": "\ud800"}),
            brief(task("a") | {"token": 1}),
        ]:
            with self.subTest(invalid=invalid), self.assertRaises(ValueError):
                plan(invalid)

    def test_ambiguous_claims_are_rejected_before_dispatch(self):
        for path in [
            "",
            ".",
            "..",
            ".git/config",
            "a/./b",
            "a//b",
            "a/",
            "a/../b",
            r"\\host\share",
            "/abs",
            "Z:/file",
            "a:b",
            r"dir\NUL.txt",
            "aux .md",
            "COM¹",
            "trailing.",
            "trailing ",
            "foo/*",
            "a\nb",
            "a/\uff0e\uff0e/b",
            "a/\u200bb",
        ]:
            with self.subTest(path=path), self.assertRaises(ValueError):
                plan(brief(task("a", owns=[path])))

    def test_claims_cover_descendants_and_aliases_across_all_waves(self):
        for first, second in [
            ("docs", "docs/run.md"),
            ("a/b", "a"),
            (r"src\A", "src/a"),
            ("src/café", "src/cafe\u0301"),
            ("a", "a"),
        ]:
            with (
                self.subTest(first=first, second=second),
                self.assertRaises(ValueError),
            ):
                plan(brief(task("a", owns=[first]), task("b", "a", owns=[second])))
        with self.assertRaises(ValueError):
            plan(brief(task("a", owns=["a", "A"])))
        self.assertEqual(len(plan(brief(task("a", owns=["doc", "docs/b"])))), 1)


class DispatchTests(unittest.TestCase):
    def test_parallel_workers_get_only_direct_inputs_and_cannot_mutate_plan(self):
        spec = brief(task("a"), task("b"), task("c", "a"), task("d", "c", "b"))
        original = deepcopy(spec)
        arrivals = Barrier(2, timeout=5)
        received = {}

        def execute(job, inputs):
            key = job["id"]
            if key in ("a", "b"):
                arrivals.wait()
            received[key] = inputs.copy()
            job["depends_on"].clear()
            inputs.clear()
            return key.upper()

        def check(snapshot, outputs):
            passed = snapshot == original and outputs["d"] == "D"
            snapshot["checks"].clear()
            outputs.clear()
            return {"passed": passed, "evidence": "Checked final section"}

        result = run(spec, execute, check)
        self.assertEqual(result["status"], "passed")
        self.assertEqual(result["waves"], plan(spec))
        self.assertEqual(result["failures"], [])
        self.assertEqual(result["blocked"], [])
        self.assertEqual(result["outputs"], {"a": "A", "b": "B", "c": "C", "d": "D"})
        self.assertEqual(
            received, {"a": {}, "b": {}, "c": {"a": "A"}, "d": {"c": "C", "b": "B"}}
        )
        self.assertEqual(spec, original)

    def test_worker_refusal_stops_future_waves_without_retry_or_review(self):
        def decline(job, inputs):
            if job["id"] == "a":
                raise Refused("unpublished context")
            return "done"

        execute, checker = Mock(side_effect=decline), Mock()
        spec = brief(task("a"), task("peer"), task("later"), task("needs", "a"))
        result = run(spec, execute, checker)
        self.assertEqual(result["status"], "failed")
        self.assertEqual(result["outputs"], {"peer": "done"})
        self.assertEqual(result["waves"], plan(spec)[:1])
        self.assertEqual(result["blocked"], ["later", "needs"])
        self.assertEqual(
            result["failures"], [{"stage": "worker", "task": "a", "reason": "refused"}]
        )
        self.assertNotIn("unpublished", repr(result))
        self.assertEqual(execute.call_count, 2)
        checker.assert_not_called()

    def test_multiple_failures_recorded_in_dispatch_order_without_exceptions(self):
        def fail(job, inputs):
            if job["id"] == "a":
                raise RuntimeError("unpublished context")
            return "   "

        result = run(brief(task("a"), task("b")), fail, review)
        self.assertEqual(
            result["failures"],
            [
                {"stage": "worker", "task": "a", "reason": "exception"},
                {"stage": "worker", "task": "b", "reason": "invalid_output"},
            ],
        )
        self.assertIsNone(result["review"])
        self.assertNotIn("unpublished", repr(result))
        self.assertNotIn("Traceback", repr(result))

    def test_rejection_requires_no_further_work(self):
        verdict = {"passed": False, "evidence": "Missing example"}
        checker = Mock(return_value=verdict)
        result = run(brief(task("a")), worker, checker)
        self.assertEqual(result["status"], "rejected")
        self.assertEqual(result["review"], verdict)
        self.assertEqual(result["failures"], [])
        self.assertIsNot(result["review"], verdict)
        checker.assert_called_once()

    def test_invalid_or_unavailable_review_cannot_approve(self):
        spec = brief(task("a"))
        for value in [
            None,
            "yes",
            {"passed": 1, "evidence": "ok"},
            {"passed": True},
            {"passed": True, "evidence": ""},
            {"passed": True, "evidence": "ok", "raw": "internal"},
        ]:
            result = run(spec, worker, Mock(return_value=value))
            self.assertEqual(result["status"], "failed")
            self.assertIsNone(result["review"])
            self.assertEqual(result["failures"][0]["reason"], "invalid_review")
        for exc, reason in [(Refused, "refused"), (RuntimeError, "exception")]:
            checker = Mock(side_effect=exc("unpublished"))
            result = run(spec, worker, checker)
            self.assertEqual(result["status"], "failed")
            self.assertEqual(
                result["failures"],
                [{"stage": "review", "task": None, "reason": reason}],
            )
            self.assertNotIn("unpublished", repr(result))
            checker.assert_called_once()

    def test_direct_self_approval_and_asynchronous_callbacks_are_invalid(self):
        class Adapter:
            def __call__(self, job, inputs):
                return "same worker"

        async def asynchronous(job, inputs):
            return "pending"

        adapter = Adapter()
        for first, second in [
            (worker, worker),
            (worker, partial(worker)),
            (adapter, adapter.__call__),
            (adapter.__call__, adapter.__call__),
            (asynchronous, review),
            (worker, None),
        ]:
            with (
                self.subTest(first=first, second=second),
                self.assertRaises(ValueError),
            ):
                run(brief(task("a")), first, second)


if __name__ == "__main__":
    unittest.main()
