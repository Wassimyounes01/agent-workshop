"""Run an approved plan in bounded waves, then require a separate verdict."""

from __future__ import annotations

import inspect
import itertools
import re
import unicodedata
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from functools import partial
from graphlib import CycleError, TopologicalSorter

Worker = Callable[[dict, dict[str, str]], str]
Reviewer = Callable[[dict, dict[str, str]], dict]
_ID = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,63}")
_RESERVED = re.compile(r"con|prn|aux|nul|com[0-9]|lpt[0-9]|conin\$|conout\$")
_INVALID = re.compile(r"[\x00\ud800-\udfff]")


class Refused(Exception):
    """A callback declined the request. The runner will not retry it."""


def _text(value: object) -> bool:
    return type(value) is str and bool(value.strip()) and not _INVALID.search(value)


def _require(condition: object, message: str) -> None:
    if not condition:
        raise ValueError(message)


def _claim(path: str) -> tuple[str, ...]:
    """Compare portable logical names without touching the filesystem."""
    _require(_text(path), "Expected a nonempty file claim")
    parts = unicodedata.normalize("NFKC", path).replace("\\", "/").casefold().split("/")
    for part in parts:
        _require(
            part
            and part != ".git"
            and not part.endswith((".", " "))
            and all(c.isprintable() and c not in '<>:"|?*' for c in part)
            and not _RESERVED.fullmatch(part.partition(".")[0].rstrip()),
            "Invalid or ambiguous relative file claim",
        )
    return tuple(parts)


def _tasks(spec: dict, budget: int) -> dict[str, dict]:
    _require(
        type(spec) is dict
        and spec.keys() == {"goal", "constraints", "checks", "tasks"},
        "Expected goal, constraints, checks and tasks",
    )
    _require(_text(spec["goal"]), "Expected a goal")
    for field in ("constraints", "checks"):
        _require(
            type(spec[field]) is list and all(map(_text, spec[field])),
            f"Expected a list of nonempty strings for {field}",
        )
    _require(spec["checks"], "Expected at least one check")
    _require(
        type(spec["tasks"]) is list and spec["tasks"], "Expected at least one task"
    )
    tasks, claims = {}, []
    for raw in spec["tasks"]:
        _require(
            type(raw) is dict
            and raw.keys() == {"id", "goal", "depends_on", "owns", "tokens"},
            "Expected task id, goal, depends_on, owns and tokens",
        )
        key = raw["id"]
        _require(
            type(key) is str and _ID.fullmatch(key) and key not in tasks,
            "Invalid or duplicate task ID",
        )
        _require(_text(raw["goal"]), "Expected a task goal")
        _require(
            type(raw["tokens"]) is int and 1 <= raw["tokens"] <= budget,
            "Each token estimate must be positive and fit the wave budget",
        )
        _require(type(raw["owns"]) is list, "Expected a list of file claims")
        claims.extend(_claim(path) for path in raw["owns"])
        tasks[key] = raw

    # With tuple ordering, the first descendant always follows its ancestor.
    claims.sort()
    for left, right in itertools.pairwise(claims):
        _require(right[: len(left)] != left, "Overlapping file ownership")
    for key, task in tasks.items():
        deps = task["depends_on"]
        _require(
            type(deps) is list
            and all(type(dep) is str and dep in tasks for dep in deps)
            and len(set(deps)) == len(deps)
            and key not in deps,
            "Missing, duplicate or self-referencing dependency",
        )
    return tasks


def validate_limits(*, slots: int, budget: int) -> None:
    """Check proposed limits before asking a lead to draft a plan."""
    _require(type(slots) is int and 1 <= slots <= 64, "Expected 1 to 64 worker slots")
    _require(type(budget) is int and budget > 0, "Expected a positive token budget")


def plan(spec: dict, *, slots: int = 2, budget: int = 4096) -> list[dict]:
    """Validate the whole graph and return deterministic waves without invoking callbacks."""
    validate_limits(slots=slots, budget=budget)
    tasks = _tasks(spec, budget)
    order = {key: i for i, key in enumerate(tasks)}
    graph = TopologicalSorter({key: task["depends_on"] for key, task in tasks.items()})
    try:
        graph.prepare()
    except CycleError:
        raise ValueError("Dependency cycle") from None

    ready, waves = set(), []
    while graph.is_active():
        ready.update(graph.get_ready())
        batch, total = [], 0
        for key in sorted(ready, key=order.__getitem__):
            cost = tasks[key]["tokens"]
            if total + cost <= budget:
                batch.append(key)
                total += cost
                if len(batch) == slots or total == budget:
                    break
        waves.append({"tasks": batch, "tokens": total})
        ready.difference_update(batch)
        graph.done(*batch)
    return waves


def _identity(callback):
    """Catch direct reuse, including a second lookup of the same bound method."""
    _require(callable(callback), "Expected callable worker and reviewer")
    fn = callback
    while isinstance(fn, partial):
        fn = fn.func
    if not inspect.isroutine(fn):
        fn = fn.__call__
    _require(
        not any(
            check(fn)
            for check in (
                inspect.iscoroutinefunction,
                inspect.isasyncgenfunction,
                inspect.isgeneratorfunction,
            )
        ),
        "Expected synchronous callbacks",
    )
    owner = getattr(fn, "__self__", None)
    function = inspect.unwrap(getattr(fn, "__func__", fn))
    return id(owner), id(function)


def _invoke(callback, *args):
    try:
        return callback(*args), None
    except Refused:
        return None, "refused"
    except Exception:  # noqa: BLE001 - contain arbitrary provider exceptions
        # Provider exceptions can contain request text or connection details.
        return None, "exception"


def run(
    spec: dict,
    worker: Worker,
    reviewer: Reviewer,
    *,
    slots: int = 2,
    budget: int = 4096,
) -> dict:
    """Execute one synchronous run. Callbacks own timeouts and actual usage limits."""
    waves = plan(spec, slots=slots, budget=budget)
    _require(
        _identity(worker) != _identity(reviewer),
        "Reviewer must be distinct from worker",
    )
    approved = deepcopy(spec)
    tasks = {task["id"]: task for task in approved["tasks"]}
    outputs, failures = {}, []
    report = {
        "status": "failed",
        "outputs": outputs,
        "review": None,
        "waves": [],
        "failures": failures,
        "blocked": [],
    }

    with ThreadPoolExecutor(max_workers=slots) as pool:
        for index, wave in enumerate(waves):
            report["waves"].append(wave)
            futures = {}
            for key in wave["tasks"]:
                task = tasks[key]
                inputs = {dep: outputs[dep] for dep in task["depends_on"]}
                futures[key] = pool.submit(_invoke, worker, deepcopy(task), inputs)
            for key, future in futures.items():
                value, error = future.result()
                if error or not _text(value):
                    failures.append(
                        {
                            "stage": "worker",
                            "task": key,
                            "reason": error or "invalid_output",
                        }
                    )
                else:
                    outputs[key] = value
            if failures:
                report["blocked"] = [
                    k for later in waves[index + 1 :] for k in later["tasks"]
                ]
                return report

    verdict, error = _invoke(reviewer, approved, outputs.copy())
    if (
        error
        or type(verdict) is not dict
        or verdict.keys() != {"passed", "evidence"}
        or type(verdict["passed"]) is not bool
        or not _text(verdict["evidence"])
    ):
        failures.append(
            {"stage": "review", "task": None, "reason": error or "invalid_review"}
        )
        return report
    report["review"] = verdict.copy()
    report["status"] = "passed" if verdict["passed"] else "rejected"
    return report
