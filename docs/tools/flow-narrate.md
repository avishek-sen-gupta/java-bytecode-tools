# flow-narrate — Cached LLM Narration for flow-explain

Asks a model, once, for every piece of text a [`flow-explain`](flow-explain.md) page needs, and
stores the answers in a JSONL file. `flow-explain --narration FILE` then assembles the page from
that file without calling any model. Rerunning `flow-narrate` only calls the model for items that
are new or whose inputs changed.

**Invocation:** `uv run --project python flow-narrate --input graph.json --output narration.jsonl`

## Who does what

| Step | Command | Reads | Writes | Calls the model |
|---|---|---|---|---|
| 1. Graph | `scripts/src-xcfg.sh` | Java source, classpath | `graph.json` | no |
| 2. Narration | `flow-narrate` | `graph.json`, the existing JSONL | `narration.jsonl` | only for new or changed items |
| 3. Assembly | `flow-explain --narration` | `graph.json`, source files, `narration.jsonl` | the HTML page | never |

The only model call in the codebase is `LiteLLMCompleter.complete()` (`completers.py`), reached only
from `flow-narrate`. Nothing runs any of the three steps automatically: no hook, test or build
calls `flow-narrate`, so the model is called only when someone runs it.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | yes | `src-xcfg` JSON for one root (the same file you pass to `flow-explain`) |
| `--output <file>` | yes | Narration JSONL. Read if it exists, extended as items finish, then compacted |
| `--model <id>` | no | LiteLLM model (default `bedrock/anthropic.claude-opus-5`) |
| `--backend litellm\|lorem` | no | `litellm` (default) calls the model; `lorem` writes offline placeholder text of the right shape |
| `--concurrency <n>` | no | Parallel requests within a dependency level (default 4) |
| `--hide-prefix <pkg.>` | no | As for `flow-explain`; must match what the page uses, or the outside-system items differ |
| `--dry-run` | no | Report new / cached / stale counts per kind; call nothing, write nothing |

Exit code 1 when any item failed (the successful ones are kept); rerun to retry.

## AWS Bedrock

The model is called through [LiteLLM](https://docs.litellm.ai/docs/providers/bedrock), so the model
id takes LiteLLM's `bedrock/` prefix and AWS credentials come from the environment:

```bash
export AWS_PROFILE=my-profile          # or AWS_ACCESS_KEY_ID / AWS_SECRET_ACCESS_KEY
export AWS_REGION_NAME=us-east-1
uv run --project python flow-narrate --input graph.json --output narration.jsonl
```

If your account reaches Claude through a cross-region inference profile, pass that id instead,
e.g. `--model bedrock/us.anthropic.claude-opus-5`.

## Workflow

```bash
scripts/src-xcfg.sh --src-root <repo> --cp "$(cat cp.txt)" --root 'pkg.Class#method' --output graph.json
uv run --project python flow-narrate --input graph.json --output narration.jsonl --dry-run
uv run --project python flow-narrate --input graph.json --output narration.jsonl
uv run --project python flow-explain --input graph.json --output page.html --narration narration.jsonl
```

After a code change, rebuild `graph.json` and run `flow-narrate` again: only changed items (and the
parents whose summaries used them) are sent to the model.

## What is narrated

One request per item on the page, nine kinds:

| Kind | One per | Asks for |
|---|---|---|
| `region-summary` | carded region (step, call, outside call, decision, loop) | 1–2 sentences |
| `chapter-summary` | chapter method | 2 sentences |
| `question` | decision | the condition as a plain question |
| `answers` | decision | a short name for each branch |
| `operands` | compound condition (2–6 operands) | a name for each operand |
| `system` | outside-system call target | the system's business name |
| `outcome` | exit (`return` / `throw`) | the outcome's business name |
| `failure` | handled failure | "If …" wording |
| `lane` | package with a chapter | the business area |

Requests run **bottom-up in dependency levels**: a loop's or decision's summary is asked for after
the summaries of what is inside it, and receives them; a chapter's after its steps'; answer and
operand names after the decision's question. Within a level, requests run in parallel.

Each reply must be one JSON object of the kind's shape (`{"text": …}`, `{"answers": {"0": …}}`,
`{"names": […]}`). An invalid reply is retried once; a second failure is logged and the item is
left out of the file.

## The JSONL file

One record per item after compaction, sorted by key:

```json
{"inputHash": "…", "key": "question:decision:m0:n3", "kind": "question", "model": "bedrock/anthropic.claude-opus-5", "output": {"text": "Does the order exist?"}, "promptVersion": 1}
```

- `key` identifies the item (`region:<region id>`, `chapter:<signature>`, `answers:<region id>`, …).
- `inputHash` covers the item's inputs, its prompt version, the model, and the stored text of what it
  depends on. An item is reused only when its hash still matches; a changed child therefore makes its
  parent stale.
- Records are appended as they finish, so an interrupted run loses nothing; the file is rewritten
  once at the end with the latest record per key.
- Items no longer in the graph are kept, so one file can serve several roots of the same codebase.
- Keys use `src-xcfg` node ids (`m0:n3`), which follow the graph's discovery order. A change that
  adds or removes statements can renumber nodes, so some items are narrated again even though their
  text did not change. That costs calls but never shows wrong text.
- You can edit an `output` by hand. The item stays current, but the parent that summarised it is
  shown as out of date on the page until `flow-narrate` refreshes it.

## Progress logging

On stderr:

```
[flow-narrate] 81 requests (30 region-summary, 8 chapter-summary, …) · model bedrock/… · concurrency 4
[flow-narrate] level 1/4 · 57 requests · 12 cached · 45 to call
[flow-narrate] 18/45 · 0 failed · 12.4s elapsed · ~18s left · 21.3k tokens
[flow-narrate] FAILED answers:decision:m8:n2: invalid reply: answers must name exactly branches ['0', '1', '2']
[flow-narrate] done · 69 called · 12 reused · 1 failed · 48210 input tokens · 3120 output tokens · 41.7s
```

A progress line is written at most every 5 seconds, and when a level finishes.

## At assembly

`flow-explain --narration FILE` recomputes every key and hash from the graph and looks each one up.
Missing or out-of-date items show `⟨not narrated⟩` followed by the source text or fixed label, the
page shows a banner with the counts, and stderr prints
`narration: 80 narrated · 1 missing · 0 stale`. The page is always written.
