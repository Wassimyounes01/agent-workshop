# Plan the work. Check the result.

**One lead** defines the goal and checks. **Workers** run independent tasks together. **A separate reviewer** evaluates the combined result against the original brief. You supply both callbacks, so the same plan works with local functions or a model adapter.

[Run a small example](#run-a-small-example) · [Schedule a wave](#schedule-a-wave) · [Handle a failure](#handle-a-failure)

## Run a small example

This offline example prepares two sections in parallel, assembles a guide and checks its contents. It uses only Python 3.11+ and this package.

```python
from agent_workshop.crew import plan, run

spec = {
    "goal": "Prepare a two-line field guide.",
    "constraints": ["Use two lines."],
    "checks": ["Include both the command and its expected output."],
    "tasks": [
        {
            "id": "command",
            "goal": "Choose a command.",
            "depends_on": [],
            "owns": [],
            "tokens": 80,
        },
        {
            "id": "result",
            "goal": "Give its expected output.",
            "depends_on": [],
            "owns": [],
            "tokens": 40,
        },
        {
            "id": "guide",
            "goal": "Assemble the guide.",
            "depends_on": ["command", "result"],
            "owns": ["guide.md"],
            "tokens": 100,
        },
    ],
}


def write(task, inputs):
    if task["id"] == "guide":
        return inputs["command"] + "\n" + inputs["result"]
    return {"command": "print(6 * 7)", "result": "42"}[task["id"]]


def check(brief, outputs):
    lines = outputs["guide"].splitlines()
    ok = lines == ["print(6 * 7)", "42"]
    evidence = (
        "Both lines match the fixture." if ok else "The two-line fixture differs."
    )
    return {"passed": ok, "evidence": evidence}


waves = plan(spec, slots=2, budget=120)
assert waves == [
    {"tasks": ["command", "result"], "tokens": 120},
    {"tasks": ["guide"], "tokens": 100},
]
report = run(spec, write, check, slots=2, budget=120)
assert report["status"] == "passed"
print(report["outputs"]["guide"])
```

The **120-token wave limit** admits all three tasks over two waves with 220 estimated tokens in total. The runner reads and writes no files. The claim on `guide.md` reserves the name for the assembly task.

## Schedule a wave

`plan(spec, *, slots=2, budget=4096)` checks the entire brief before any work starts. `run(spec, worker, reviewer, *, slots=2, budget=4096)` performs the same checks and executes the plan synchronously.

1. **Validate the graph.** Use the exact keys in the example. Supply a nonempty goal, a list of constraints, at least one check and at least one task. Task IDs are unique, case-sensitive and up to 64 characters. Start with an ASCII letter or digit and use letters, digits, dots, underscores or hyphens thereafter. Dependencies must reference distinct tasks and form an acyclic graph.
2. **Reserve ownership.** Put relative file or directory names in `owns`. Use an empty list for a task with no claims. The planner compares slash styles, normalizes Unicode and folds case. It rejects duplicate paths, overlapping directory trees, traversal, absolute paths and ambiguous device names across the entire run. A dependency grants access to a result without transferring ownership.
3. **Fill available slots.** Pick ready tasks in declaration order. An estimate that exceeds the remaining wave capacity waits while smaller ready tasks can still fit. Set `slots` from 1 to 64. Give every task a positive integer estimate no larger than the wave budget.
4. **Wait for the wave.** Each synchronous `worker(task, inputs)` runs in a thread with a private task copy and the outputs of its direct dependencies. It returns a nonempty string. Finish the entire wave before releasing more tasks. Results retain dispatch order even if completion order varies.
5. **Review once.** A distinct synchronous `reviewer(spec, outputs)` receives copies of the original brief and all successful outputs. It must return exactly `{"passed": bool, "evidence": str}` with meaningful, nonempty evidence. Only a true verdict passes.

**Budget is an estimate.** The planner caps the sum of declared estimates in each wave. Review is separate. Set provider timeouts, actual token limits and accounting in your adapters. Use thread-safe clients or create one per worker.

## Handle a failure

| Result | Meaning | What remains available |
| --- | --- | --- |
| `passed` | The reviewer approved the work. | All outputs and the verdict with evidence. |
| `rejected` | The reviewer found a problem. | All outputs and the negative verdict. |
| `failed` | A callback refused, raised an exception or returned invalid data. | Successful outputs, failure codes and blocked IDs. |

An invalid plan raises `ValueError` before dispatch. On a worker failure, already dispatched peers finish, all later waves are blocked and review is skipped. Nothing is retried. A failed review leaves `review` set to `None`. Only use approved outputs when `report["status"] == "passed"`.

- **`waves`** lists only launched waves. Compare it with `plan(spec)` using the same settings to see where execution stopped.
- **`failures`** gives the stage, task ID (`None` during review) and a reason code of `refused`, `exception`, `invalid_output` or `invalid_review`. Exception messages and tracebacks stay out of the report.
- **`blocked`** lists all unlaunched tasks, including independent work scheduled after the failed wave.

Map an explicit provider refusal to `raise Refused()` from `agent_workshop.crew` in either callback. Plain strings are treated as worker content. The runner never changes providers or retries a refusal.

## Keep review independent

Direct reuse of the worker as reviewer is rejected, including common bound-method and partial-function aliases. Use separate checks or reviewer sessions. The runner cannot establish who controls two different callbacks or verify the substance of their evidence.

File claims coordinate trusted callbacks. If a callback writes to disk, enforce workspace boundaries and resolve links in that adapter. Stage changes until approval because a rejected run cannot undo external side effects. Return only shareable outputs and evidence. These values appear verbatim in the report.

Run the focused tests from the repository root with `python -m unittest discover -s tests -p test_crew.py -v`.
