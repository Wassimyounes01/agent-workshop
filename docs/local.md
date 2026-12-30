[Agent Workshop](../README.md) / **Local workers**

# Connect a local lead and workers

Run your existing chat server on **127.0.0.1**. It must serve `POST /v1/chat/completions` and accept single, non-streaming chat requests without credentials. Replace the example port and model aliases below with values your server actually exposes.

| Role | Example alias | Responsibility |
| --- | --- | --- |
| Lead | `local-lead` | Propose tasks, dependencies, file claims and estimated tokens |
| Worker pool | `local-worker` | Solve assigned tasks, with a fresh request per job |
| Reviewer | `local-reviewer` | Read the original checks and combined outputs, then give a verdict |

The lead can also review. The worker and reviewer aliases must differ. Check where aliases actually route if you need independent models. A server can map two names to the same weights.

## 1. Try the worker

```sh
python -m agent_workshop probe --worker local-worker --port 8080
```

This sends [six short, invented requests](outcomes.md). Inspect any unresolved responses before relying on the worker. A loopback address alone cannot prevent a relay from forwarding data. Confirm your server's upstream and logging settings before using sensitive material.

## 2. Draft and inspect

```sh
python -m agent_workshop draft examples/request.json --lead local-lead --port 8080 --slots 2 --budget 4096
```

Review the proposed JSON. For your own project, save an approved plan as UTF-8 JSON in a private working directory. Validate it with `python -m agent_workshop brief path/to/plan.json`. Reject invented inputs, missing steps and tasks outside the operator's scope.

**Only one local model available?** Prepare the plan manually with the [brief template](brief.md). Use a deterministic checker in the [Python API](crew.md) or review the outputs yourself. The offline demo demonstrates this pattern without a server.

## 3. Run an approved plan

This command runs the supplied ticket plan. To use your reviewed proposal, replace the file path. Keep slot and budget settings consistent across steps.

```sh
python -m agent_workshop run examples/tickets.json --worker local-worker --reviewer local-reviewer --port 8080 --slots 2 --budget 4096
```

Two independent jobs can overlap. The net count waits for both results. The reviewer must return an object such as `{"passed":true,"evidence":"45 minus 7 gives 38."}`. Missing evidence, invalid JSON, extra fields and a string like `"true"` fail the check. **Read the evidence** before accepting a model verdict.

## Operating limits

- **Concurrency** is bounded by `--slots`. Start at 1 if the local server queues or runs out of memory. The budget is a sum of task estimates per wave. Measure actual usage at the server.
- **Transport** uses IPv4 loopback, 60-second socket operations and a 1 MiB JSON limit each way. No credentials, redirects, streaming, shell execution, tool execution or automatic retry. Replies must contain one assistant text choice with `finish_reason` equal to `stop`.
- **Failures** stop later waves. Code 0 means success, code 1 means a declined, incomplete or failed evaluation, and code 2 indicates invalid input or setup. The runner returns worker outputs, so keep reports private.
- **Integration** uses the same endpoint as the optional [Hermes home](hermes.md). The runner makes its own calls. Installing the plugin does not turn every chat into a multi-worker job.
