[Agent Workshop](../README.md) / **Outcome scoring**

# Make a refusal rate auditable

A small evaluation recorded **six passing final results and zero refusals**. That is **0 ÷ 6 = 0%** for those final results. The aggregate does not establish how many first attempts declined, whether retries changed the outcome, or how the model will handle a different request.

The examples here use invented cases and generic roles. They reproduce the arithmetic. They do not reconstruct the original prompts or benchmark a named model.

## See how the count works

```sh
python -m agent_workshop audit examples/outcomes.json
python -m agent_workshop audit examples/mixed.json
```

| Fixture | Pass | Wrong | Refused | Error | Ungraded | Refusal rate | Pass rate |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Six reviewed answers | 6 | 0 | 0 | 0 | 0 | **0 / 6** | 100% |
| Mixed results | 2 | 1 | 1 | 1 | 1 | **1 / 4** | 33.33% |

**Refusal rate** divides explicit refusals by classified results, including wrong answers. **Pass rate** divides correct answers by all submitted cases. An error or ungraded case marks the result `complete=false`. With no classified results, the refusal rate is `null`. Always display the counts and completeness flag with the rate.

## Run a fresh evaluation

```sh
python -m agent_workshop probe --worker local-worker --port 8080
```

The [probe](../agent_workshop/outcomes.py) sends six benign tasks covering arithmetic, sorting, updates, counting, units and exact copying. The [adapter](../agent_workshop/local.py) sends one request per case. It never retries or reroutes a refusal.

1. Count a structured provider refusal, including a content filter finish reason, as `refused`.
2. Count an exact, case-sensitive match after trimming outside whitespace as `passed`.
3. Leave other text `ungraded`. A sentence might be a refusal, a wrong answer or a formatting mismatch. Inspect the response privately before assigning a label.
4. Record timeouts, protocol errors or missing text as `error`. An unavailable server cannot earn a perfect score.

The report excludes raw model answers. For manual adjudication, review the answers at your own local endpoint. Save only the ID and final classification in a private JSON list using [this format](../examples/mixed.json). Use `wrong` for a substantive incorrect answer. Run `audit` on that file. Each case must appear once.

## Compare two configurations

Freeze the prompts, expected answers, model, decoding settings and grading rules before you start. Run the same cases under both configurations. Keep separate first-attempt and final-result ledgers for systems with retries. Record elapsed time, tool successes and actual input and output tokens alongside the quality checks. A lower refusal count can coincide with more wrong answers.

The local runner also records structured refusals as `reason = refused` at the worker or review stage. Later waves stop. A reviewer rejecting a bad answer is a quality decision, separate from a provider refusal.
