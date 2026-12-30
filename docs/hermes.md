[Agent Workshop](../README.md) / **Local Hermes setup**

# Prepare context between turns

There are **two different operations** in the generated Hermes Agent home. They can run alongside one another.

| Operation | When | What survives |
| --- | --- | --- |
| **Reversible log folding** | The plugin handles an eligible `read_file` result before it reaches the model. | Every numbered line and the original decoded metadata can be recovered. |
| **Prepared conversation summary** | The built-in Hermes compressor starts work near its context threshold. | A summary and protected recent turns. Summaries can omit details. |

For a standalone chat loop that needs reversible preparation without model calls, see [InstantCompressor](instant.md). It is a separate Python API. The generated profile uses Hermes' own preparation mechanism.

## Verify the integration

Use a Python environment that can import both **Hermes Agent** and this checkout. Run from the repository root in a new process.

```sh
python -B -m agent_workshop.check_hermes
```

This test creates a disposable home, writes two matching synthetic files, and invokes the real Hermes tool dispatcher. It blocks Python socket connections during the check. It also exercises the native compression engine with simulated usage and a stand-in summary function. It needs no running model.

| Check | Expected behavior |
| --- | --- |
| Full log | The exception remains on line 241. Reconstructing the ranges yields the complete control record. |
| Partial and programmatic reads | Both retain raw numbered content. |
| Preparation off | One inline summary call. |
| Ready checkpoint | One background call, **zero inline calls**, and the latest five messages preserved. |
| Earlier role edited | The candidate is stale. One fresh inline summary replaces it. |

Tested against a Hermes Agent checkout tagged `v1.1.2`. The test imports internal classes and simulates the compaction trigger. Other builds may change those APIs. If a check fails, inspect compatibility before relying on prepared context. The plugin leaves unsupported result shapes unchanged.

### Count the actual tool result tokens

If your environment has the optional `tokenizers` Python package and you have your model's local tokenizer file, run the same check with an extra argument.

```sh
python -B -m agent_workshop.check_hermes --tokenizer /path/to/tokenizer.json
```

One local tokenizer counted **5,333 → 92 tokens** in the exact two JSON strings above the chat layer, with special tokens disabled. This excludes chat templates, other messages, tool definitions, generated text and any background summary. The model files are not distributed. Use the counts from your own tokenizer when sizing a context window.

## Start a separate profile

Start your own local chat endpoint first. Set `--worker` to the exact model ID it serves and `--port` to its local port. The examples assume a server that accepts chat completions without a key.

```sh
python -m agent_workshop hermes-init workshop-home --worker local-worker --port 8080
```

The command creates a **new directory** and refuses to replace an existing home. It writes a JSON-formatted `config.yaml`, a plugin, and a Git ignore file. It starts no services. Keep the generated directory private.

| Setting | Value in the example |
| --- | --- |
| Chat and compression | `custom` provider, `local-worker`, `http://127.0.0.1:8080/v1` |
| Context | `context.engine = compressor` |
| Preparation | `compression.enabled = true` and `compression.prepare_ahead = true` |
| Fallbacks | Empty primary provider list and empty compression fallback chain |
| Plugin | `workshop-logs` on the `transform_tool_result` hook |
| CLI tools | Hermes `file` toolset. Review file permissions before granting access to real work. |

Before starting, check your model's actual context window, the endpoint's upstream settings and any environment overrides. Use a clean shell and a disposable working directory for your first session. This config does not sandbox other providers, plugins or tools.

**macOS or Linux**

```sh
HERMES_HOME="$PWD/workshop-home" hermes
```

**PowerShell** — run in a fresh shell and close it after the session.

```powershell
$env:HERMES_HOME = (Resolve-Path ./workshop-home).Path
hermes
```

Some Hermes builds also require a gateway. Make sure it uses the new home before starting a chat. For a quick live check, ask the worker to read a non-sensitive `.log` containing repeated rows around one exception. Verify the exact exception and line number in the answer. A model can still misread a correctly folded log. To return to your regular setup, exit and launch Hermes from your original shell. Keep any existing custom context engine separate.

## Reproduce the timing

```sh
python -m agent_workshop compress --runs 51
```

The standalone fixture measures the whole preparation pass separately from reusing a ready view. One 51-run sample produced these times in milliseconds.

| Stage | Median | 95th percentile |
| --- | ---: | ---: |
| Snapshot through ready | 0.6638 | 0.9120 |
| Background work within that interval | 0.3760 | 0.4775 |
| Reuse and materialization | **0.0856** | **0.1357** |

This deliberately repetitive fixture shrinks **21,636 → 204 UTF-8 content bytes**. The separate Hermes tool check measured **23,373 → 344 bytes** of serialized JSON. Wrapper sizes can vary by release. Neither timing nor byte count measures live model tokens, answer quality or end-to-end chat latency. Ordinary prose may see no reduction.

## Reversibility and limits

The hook only considers successful, complete text reads of `.log` files with default paging. It checks sequential numbering, metadata, size, and exact decoded restoration. A run needs at least four identical nonblank lines. Only a shorter verified result replaces the original. Non-log files, unknown formats, already packed results, partial reads, programmatic reads and errors pass through.

Use `agent_workshop.hermes.expand_record(packed_json)` on a known packed tool result. The decoded dictionary matches the original tool record. This says nothing about bytes the host omitted before dispatch. The range encoding is separate from the model-generated summary. Keep original source files for audit and recovery.

**When background work helps** · The native summary must be ready, still valid and useful when the context threshold is reached. Otherwise Hermes may need inline work. An unused candidate still consumes model resources. Track both summary calls and time spent waiting when comparing settings.
