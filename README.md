![Agent Workshop — One brief. Parallel work. A separate check.](assets/workshop.svg)

# Agent Workshop

**Turn a task into a work plan, run local workers in parallel, and check the result against the original request.** Keep long tool logs readable with reversible line ranges. Prepare conversation summaries between turns in a fresh **Hermes Agent** profile.

[Quick start](#quick-start) · [Build a brief](docs/brief.md) · [Run local workers](docs/local.md) · [Hermes setup](docs/hermes.md) · [Measure refusals](docs/outcomes.md)

## Would anyone notice if two workers counted the same refund?

A box office sold 45 tickets and refunded 7. One worker counts sales, another counts refunds, and the final task calculates how many tickets are still held. The correct count is **38**. A deliberately broken version subtracts refunds twice and produces 31. The reviewer catches the error.

- **Plan a bigger job** — Turn [a ticket workflow](examples/tickets.json) into a brief that shows which tasks can start together and what the final reviewer should check.
- **Evaluate model replies** — Separate incorrect answers, refusals, errors and ungraded replies. That tells you whether to change the task, repair a failed run or finish grading.

> [!TIP]
> Run `python -m agent_workshop demo`, then add `--broken` and compare the review decisions. The second command should fail.

The included workers use local examples. For real tasks you supply the work and review functions or connect a compatible model.

## Which support replies need a new prompt?

A spreadsheet that marks every unsuccessful answer as a refusal can send you chasing the wrong problem. A timeout and a confidently incorrect answer need different fixes.

**Worked example** — Label ten test requests in an audit file. Six passed, two were wrong, one was refused and one timed out. Count the timeout as an error. The audit should show **60% passed** across ten requests and **11.11% refused** across nine classified responses. The error keeps the report incomplete.

**What you gain** — Review the two wrong answers for prompt changes and investigate the timeout separately. Check the counts before comparing another model on those same ten requests.

**When to keep it simple** — For a single reply, read it directly. The audit summarizes the labels you provide and cannot judge their accuracy.

[Compare related tools](../../../genesis-suite/blob/codex/initial-release/TOOLS.md) · [Test against your current workflow](../../../genesis-suite/blob/codex/initial-release/WORKFLOWS.md)

## Quick start

From the checkout, use **Python 3.11+**. These examples need no server, account or package install.

```sh
python -m agent_workshop demo
python -m agent_workshop compress --runs 51
```

The first command calculates gross sales and refunds in parallel, hands the two counts to a third task, then checks the result. The second times a prepared conversation and tests what happens when a previous message changes.

| Try this | What to look for |
| --- | --- |
| `python -m agent_workshop demo` | **45 sold − 7 refunded = 38**. The reviewer accepts the result. |
| `python -m agent_workshop demo --broken` | **31** means the refund was counted twice. The reviewer rejects it and the command exits with code 1. |
| `python -m agent_workshop brief examples/tickets.json` | A copyable brief with **two waves**, dependencies and fixed acceptance checks. |
| `python -m agent_workshop audit examples/mixed.json` | One refusal, one wrong answer, one error and one ungraded answer stay separate. This intentionally exits with code 1. |

## Put it to work

| Stage | What it does | Start here |
| --- | --- | --- |
| **01 · Brief** | Lock the goal and tests before a lead proposes assignments. | [Prompt template](docs/brief.md) |
| **02 · Dispatch** | Check dependencies, file claims, worker slots and estimated tokens before dispatch. | [Local setup](docs/local.md) · [Python API](docs/crew.md) |
| **03 · Compress** | Prepare a shorter view of repetitive tool messages. Keep corrections and new turns intact. | [Instant compression](docs/instant.md) · [Hermes integration](docs/hermes.md) |
| **04 · Review** | Ask a separate reviewer for evidence. Check explicit refusals independently of correctness. | [Outcome scoring](docs/outcomes.md) |

## What changed in the test log?

**440 routine inspections. One exception.** A complete numbered log becomes three lines in the Hermes tool result.

```text
1-240|Inspection complete. No change to the manifest.
241|Crate 42 needs a label.
242-441|Inspection complete. No change to the manifest.
```

| Measured on a synthetic fixture | Before | After | Check |
| --- | ---: | ---: | --- |
| Portable conversation, UTF-8 content | 21,636 B | **204 B** | Full transcript restored |
| Hermes `read_file`, serialized JSON | 23,373 B | **344 B** | All numbered lines and metadata restored |
| Same tool result, one local tokenizer | 5,333 tokens | **92 tokens** | 98.3% fewer tokens for this log |
| Hermes summary calls during a request | 1 | **0** | One summary prepared earlier, latest five messages retained |

The token count covers the tool result alone. Other logs and tokenizers will give different results. The last row uses a stand-in summarizer in the real Hermes engine. A prepared summary costs work and may go unused. [Reproduce the checks and inspect the timing](docs/hermes.md#verify-the-integration).

## What does a 0% refusal result mean?

**Zero refusals in six final answers** says exactly that. It leaves the first-attempt rate unknown and makes no prediction about the next task. The [six-case example](examples/outcomes.json) is synthetic. Run the [local probe](docs/outcomes.md) for fresh evidence on your own endpoint.

## Verify the checkout

```sh
python -m unittest discover -s tests
python -m agent_workshop --help
```

The test suite uses synthetic data and a disposable loopback server. The optional [Hermes check](docs/hermes.md) needs Hermes Agent installed. For a command on your path, install the checkout with `python -m pip install .` in a virtual environment, then run `agent-workshop demo`.

**Privacy** · Examples contain invented data. Keep real prompts, logs, model answers, generated plans and profiles outside version control. Only the explicit local model commands send a brief or test case to a model endpoint.
