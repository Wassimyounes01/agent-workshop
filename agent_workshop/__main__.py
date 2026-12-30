"""Run from a checkout with python -m agent_workshop."""

import argparse
import json
import math
import statistics
import sys
from pathlib import Path

from . import brief, crew, instant, local, outcomes, profile, sample


def parser():
    root = argparse.ArgumentParser(
        description="Brief, schedule and check local agent work."
    )
    commands = root.add_subparsers(required=True, dest="command")
    for name, description in (
        ("demo", "Run the offline ticket example"),
        ("compress", "Measure background preparation and reuse offline"),
        ("brief", "Render an approved plan as Markdown"),
        ("audit", "Count reviewed dispositions in a JSON file"),
        ("draft", "Ask a local lead for a proposed plan"),
        ("run", "Send an approved plan to local workers and a reviewer"),
        ("probe", "Send six small test cases to a local endpoint"),
        ("hermes-init", "Create a fresh Hermes home without starting a server"),
    ):
        cmd = commands.add_parser(name, help=description, description=description)
        if name in ("brief", "audit", "draft", "run"):
            cmd.add_argument("file", type=Path, help="UTF-8 JSON input")
        if name in ("brief", "draft", "run"):
            cmd.add_argument("--slots", type=int, default=2)
            cmd.add_argument(
                "--budget", type=int, default=4096, help="estimated tokens per wave"
            )
        if name in ("draft", "run", "probe", "hermes-init"):
            cmd.add_argument(
                "--port", type=int, default=8080, help="127.0.0.1 port, default 8080"
            )
        if name in ("run", "probe", "hermes-init"):
            cmd.add_argument("--worker", required=True, help="local model alias")
        if name == "draft":
            cmd.add_argument("--lead", required=True)
        if name == "run":
            cmd.add_argument("--reviewer", required=True)
        if name == "demo":
            cmd.add_argument(
                "--broken", action="store_true", help="subtract refunds twice"
            )
        if name == "compress":
            cmd.add_argument(
                "--runs", default=1, type=int, help="repeat 1 to 100 times"
            )
        if name == "hermes-init":
            cmd.add_argument(
                "home", type=Path, help="new directory in an existing parent"
            )
    return root


def measure(runs):
    if not 1 <= runs <= 100:
        raise ValueError("Use between 1 and 100 runs")
    rows = [instant.demo() for _ in range(runs)]
    result = {"runs": runs, **rows[0]}
    for field in ("prepare_ms", "worker_ms", "consume_ms"):
        values = sorted(r[field] for r in rows)
        if runs > 1:
            result.pop(field)
            result[field + "_median"] = round(statistics.median(values), 4)
            result[field + "_p95"] = values[math.ceil(0.95 * runs) - 1]
    if any(any(r[k] != v for k, v in result.items() if k in r) for r in rows):
        raise RuntimeError("Inconsistent compression check")
    return result


def _dispatch(args):
    name = args.command
    if name == "demo":
        report = sample.demo(args.broken)
        return report, report["status"] == "passed"
    if name == "compress":
        return measure(args.runs), True
    if name == "hermes-init":
        return profile.initialize(args.home, args.worker, args.port), True
    if name == "probe":
        endpoint = local.Endpoint(args.port)
        report = outcomes.probe(lambda text: endpoint.ask(args.worker, text))
        return report, report["summary"]["passed"] == report["summary"]["cases"]

    with args.file.open("rb") as stream:
        raw = stream.read(1_048_577)
    if len(raw) > 1_048_576:
        raise ValueError("Input exceeds 1 MiB")
    data = brief.parse(raw.decode("utf-8-sig"))
    if name == "audit":
        report = outcomes.summarize(data)
        return report, report["passed"] == report["cases"]

    limits = {"slots": args.slots, "budget": args.budget}
    if name == "brief":
        return brief.compile_brief(data, **limits), True
    endpoint = local.Endpoint(args.port)
    if name == "draft":
        return local.draft(endpoint, data, args.lead, **limits), True
    report = local.execute(endpoint, data, args.worker, args.reviewer, **limits)
    return report, report["status"] == "passed"


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        output, success = _dispatch(args)
        print(
            output
            if isinstance(output, str)
            else json.dumps(output, indent=2, allow_nan=False)
        )
        return 0 if success else 1
    except crew.Refused:
        print("Request refused. No retry attempted.", file=sys.stderr)
        return 1
    except FileExistsError:
        print(
            "Choose a new directory. Existing homes are never updated.", file=sys.stderr
        )
    except OSError:
        print(
            "Cannot open input or create output. Check the path and permissions.",
            file=sys.stderr,
        )
    except (RecursionError, UnicodeError, OverflowError):
        print("Input cannot be represented. Use simple UTF-8 JSON.", file=sys.stderr)
    except (ValueError, RuntimeError) as exc:
        print(str(exc), file=sys.stderr)
    return 2


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
