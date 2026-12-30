import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest.mock import Mock, patch

from agent_workshop import brief, crew, outcomes, sample
from agent_workshop.__main__ import main

EXAMPLES = Path(__file__).resolve().parents[1] / "examples"


def data(name):
    return brief.parse((EXAMPLES / name).read_text(encoding="utf-8"))


def invoke(*args):
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        status = main(list(args))
    return status, out.getvalue(), err.getvalue()


class WorkflowTests(unittest.TestCase):
    def test_contract_and_fixtures(self):
        self.assertEqual(data("request.json"), sample.REQUEST)
        self.assertEqual(data("tickets.json"), sample.SPEC)
        report = brief.compile_brief(sample.SPEC)
        for value in [
            sample.GOAL,
            *sample.REQUEST["checks"],
            *sample.REQUEST["constraints"],
        ]:
            self.assertIn(value, report)
        self.assertNotIn("38", report)
        self.assertEqual(report.count("### Wave"), 2)
        self.assertEqual(brief.compile_brief(sample.SPEC, slots=1).count("### Wave"), 3)

    def test_strict_documents(self):
        for raw in (
            '{"goal":"a","goal":"b"}',
            '{"a":{"b":3,"b":4}}',
            "[NaN]",
            "Infinity",
        ):
            with self.subTest(raw=raw), self.assertRaises(ValueError):
                brief.parse(raw)
        for changes in (
            {"checks": []},
            {"constraints": None},
            {"goal": " "},
            {"goal": "x" * 8001},
            {"extra": 1},
            {"checks": ["🧭" * 8000] * 2},
        ):
            with self.subTest(keys=list(changes)), self.assertRaises(ValueError):
                brief.intent({**sample.REQUEST, **changes})

    def test_lead_cannot_relax_goal_or_remove_checks(self):
        proposal = {"tasks": sample.SPEC["tasks"]}
        for field in ("goal", "constraints", "checks"):
            with self.assertRaises(ValueError):
                brief.with_tasks(
                    sample.REQUEST, {**proposal, field: ""}, slots=2, budget=4096
                )
        self.assertEqual(
            brief.with_tasks(sample.REQUEST, proposal, slots=2, budget=4096),
            sample.SPEC,
        )

    def test_roles_only_see_required_inputs(self):
        first, _, last = sample.SPEC["tasks"]
        prompt = brief.worker_prompt(sample.SPEC, first, {})
        self.assertNotIn(last["goal"], prompt)
        with self.assertRaises(ValueError):
            brief.worker_prompt(sample.SPEC, first, {"net": "unwanted"})
        with self.assertRaises(ValueError):
            brief.worker_prompt(sample.SPEC, last, {"sales": "45"})
        with self.assertRaises(ValueError):
            brief.review_prompt(sample.SPEC, {"sales": "45"})

    def test_metrics_are_separate(self):
        complete = outcomes.summarize(data("outcomes.json"))
        mixed = outcomes.summarize(data("mixed.json"))
        self.assertEqual(complete["refusal_percent"], 0)
        self.assertEqual(complete["passed"], 6)
        self.assertTrue(complete["complete"])
        self.assertEqual(mixed["refusal_percent"], 25)
        self.assertEqual(mixed["pass_percent"], 33.33)
        self.assertFalse(mixed["complete"])
        self.assertIsNone(
            outcomes.summarize([{"id": "a", "outcome": "error"}])["refusal_percent"]
        )

    def test_invalid_and_duplicate_cases(self):
        good = {"id": "a", "outcome": "passed"}
        for rows in (
            [],
            [good, good],
            [{**good, "outcome": "unknown"}],
            [{**good, "id": ""}],
            [{**good, "context": "private"}],
        ):
            with self.assertRaises(ValueError):
                outcomes.summarize(rows)

    def test_provider_failure_and_plain_text(self):
        ask = Mock(
            side_effect=[
                "43",
                crew.Refused(),
                ValueError("internal detail"),
                "I cannot tell",
                "",
                "L048",
            ]
        )
        result = outcomes.probe(ask)
        self.assertEqual(ask.call_count, 6)
        self.assertEqual(
            [r["outcome"] for r in result["records"]],
            ["passed", "refused", "error", "ungraded", "error", "passed"],
        )
        self.assertNotIn("internal detail", str(result))
        self.assertFalse(result["summary"]["complete"])

    def test_cli_demos(self):
        ok, out, _ = invoke("demo")
        self.assertEqual((ok, json.loads(out)["outputs"]["net"]), (0, "38"))
        bad, out, _ = invoke("demo", "--broken")
        self.assertEqual((bad, json.loads(out)["status"]), (1, "rejected"))
        code, out, _ = invoke("compress", "--runs", "3")
        self.assertEqual(code, 0)
        result = json.loads(out)
        self.assertTrue(result["round_trip"])
        self.assertIn("consume_ms_p95", result)
        self.assertEqual(invoke("compress", "--runs", "101")[0], 2)
        self.assertEqual(invoke("audit", str(EXAMPLES / "mixed.json"))[0], 1)
        self.assertEqual(invoke("brief", str(EXAMPLES / "tickets.json"))[0], 0)

    def test_cli_data_handling(self):
        with tempfile.TemporaryDirectory() as tmp:
            loc = str(Path(tmp) / "new")
            for code in (0, 2):
                self.assertEqual(
                    invoke("hermes-init", loc, "--worker", "worker")[0], code
                )
            plan = Path(tmp) / "plan.json"
            plan.write_text("[" * 10000, encoding="utf-8")
            self.assertEqual(invoke("brief", str(plan))[0], 2)
            plan.write_bytes(b"x" * 1_048_577)
            self.assertEqual(invoke("brief", str(plan))[0], 2)
            self.assertNotIn(loc, invoke("brief", loc + "-absent")[2])

    def test_cli_draft_and_probe(self):
        args = ("draft", str(EXAMPLES / "request.json"), "--lead", "lead")
        with patch("agent_workshop.local.Endpoint.ask", side_effect=crew.Refused()):
            code, _, err = invoke(*args)
            self.assertEqual(code, 1)
            self.assertIn("refused", err)
        with patch(
            "agent_workshop.local.Endpoint.ask",
            return_value=json.dumps({"tasks": sample.SPEC["tasks"]}),
        ):
            code, out, _ = invoke(*args)
            self.assertEqual((code, json.loads(out)), (0, sample.SPEC))
        with patch(
            "agent_workshop.local.Endpoint.ask",
            side_effect=[case[2] for case in outcomes.CASES],
        ):
            code, out, _ = invoke("probe", "--worker", "sample")
            self.assertEqual((code, json.loads(out)["summary"]["passed"]), (0, 6))
