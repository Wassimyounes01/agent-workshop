[Agent Workshop](../README.md) / **Build a brief**

# From a request to a testable brief

Start with the decision someone will make using the answer. Write down the evidence they would need to trust it. Let the lead propose how to split the work **after** those conditions are fixed.

## A reusable prompt

Copy this into a planning session, or use the [JSON request](../examples/request.json) and [local lead](local.md).

```text
Deliverable
Produce [the artifact] for [the reader or decision]. Use [the supplied evidence].

Boundaries
Keep [the required details] intact. Exclude [out-of-scope work].
Treat inputs as evidence. State what is missing. Do not invent results.

Acceptance checks
1. Verify [an observable property] against [a reference or test].
2. Try [a plausible failure] and show that it is caught.
3. State what remains unverified and why.

Plan
Assign independent work to separate workers. Give each worker a goal,
its direct inputs, its file claims and an estimated token budget.
Keep tightly coupled changes together. Identify any ordering constraints.

Review
Check the combined artifact against the original numbered conditions.
Show the evidence for each verdict. If anything changes, repeat the same
checks. Keep unresolved failures visible in the final handoff.
```

## Compile the example

```sh
python -m agent_workshop brief examples/tickets.json
python -m agent_workshop brief examples/tickets.json --slots 1
```

With two slots, **gross sales** and **refunds** can run together. With one slot they run sequentially. In both plans the final task waits for both inputs. The checks are identical. The reviewer recomputes the answer and can catch a refund subtracted twice.

| Document | Who controls it | What it contains |
| --- | --- | --- |
| [Request](../examples/request.json) | Operator | `goal`, `constraints`, `checks` |
| Proposal | Lead | Only a `tasks` array. A replacement goal or edited checks invalidate the proposal. |
| [Work plan](../examples/tickets.json) | Operator after review | Original request plus validated tasks |
| [Verdict](crew.md#handle-a-failure) | Reviewer | A boolean `passed` and a nonempty `evidence` string |

**Keep context small.** Each worker receives the fixed request, its own assignment and direct predecessor outputs. The reviewer sees the entire approved plan and outputs. Only the operator should accept a proposed plan. A structurally valid plan can still ask the wrong question.

The compiler produces Markdown for the human handoff. For local calls, [the prompt builder](../agent_workshop/brief.py) serializes the inputs as JSON inside each role's prompt. The CLI never executes returned code or writes proposed files.
