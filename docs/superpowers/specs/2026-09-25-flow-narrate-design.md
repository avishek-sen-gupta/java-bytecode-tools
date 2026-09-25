# flow-narrate — Cached LLM Narration for flow-explain (design)

`flow-explain` pages are generated, so the model must not be called at assembly time. A separate
stage calls the model once per item, stores the results in JSONL, and assembly reads them.

## Decisions (from brainstorming)

| Decision | Choice |
|---|---|
| Backend | AWS Bedrock through LiteLLM; default model `bedrock/anthropic.claude-opus-5`, overridable with `--model` |
| Stages | All nine generation kinds (the five already wired plus answer, outcome, failure and lane names) |
| Missing or stale text at assembly | A visibly marked placeholder, counted on stderr and in the view model; the build does not fail |
| Progress | Logged to stderr per dependency level, periodically while requests finish, and as a final summary |

## Pipeline

```
graph.json ──► requests (pure)          one NarrationRequest per item: key, kind, inputs, depends_on
                  │
                  ▼
            flow-narrate runner         dependency levels, bottom-up; per level, cached items reused,
                  │                     the rest called in parallel; each result appended as it lands
                  ▼
            narration.jsonl            one record per key after compaction
                  │
                  ▼
            flow-explain --narration   JsonlNarrator recomputes keys and hashes, looks each one up
```

## Requests

`build_requests(graph, hidden_prefixes) -> list[NarrationRequest]` reuses the explainer's chapters and
region trees, so keys line up with the view model.

| Kind | Key | Inputs | Depends on | Output |
|---|---|---|---|---|
| `region-summary` | `region:<region id>` | kind, statement texts, source lines, method title | summaries of nested regions (arms, loop body, failure handlers) | `{"text"}` |
| `chapter-summary` | `chapter:<signature>` | method title, top-level step labels | its regions' summaries and the chapters it calls | `{"text"}` |
| `question` | `question:<region id>` | condition source, method title, first step of each arm | — | `{"text"}` |
| `answers` | `answers:<region id>` | condition source, arms (category, case detail, first step) | the decision's question | `{"answers": {arm key: name}}` |
| `operands` | `operands:<node id>` | operand sources, condition source | the decision's question | `{"names": [..]}` |
| `system` | `system:<signature>` | signature, class name | — | `{"text"}` |
| `outcome` | `outcome:<region id>` | the exit's statement text, method title | — | `{"text"}` |
| `failure` | `failure:<region id>#<catch node>` | exception types, handler step labels | — | `{"text"}` |
| `lane` | `lane:<package>` | package name, class names in it | — | `{"text"}` |

Operands are one request per decision (all names at once) rather than one per operand.

**Hashing.** `input_hash = sha256(kind, inputs, prompt version, model, dependency texts)`, computed
when a request is run, after its dependencies have text. A changed child therefore makes its
parents stale. Assembly computes the same hash from the same inputs and the stored dependency
texts.

## Runner

- Requests are grouped into levels by dependency depth and run level by level.
- A request whose key and hash match a record in the existing file is reused.
- The rest run in a thread pool (`--concurrency`, default 4). Each reply must parse as the kind's
  JSON shape; an invalid reply is retried once, then recorded as a failure (logged with key and
  reason, not written as a record).
- Each successful record is appended and flushed immediately; at the end the file is rewritten with
  the latest record per key, sorted by key.
- `--dry-run` reports new / cached / stale counts per kind without calling the model.

Record: `{"key", "kind", "inputHash", "promptVersion", "model", "output"}`.

## Backends

`Completer` protocol: `complete(system: str, user: str) -> Completion(text, input_tokens,
output_tokens)`. `LiteLLMCompleter(model)` imports `litellm` lazily and calls
`litellm.completion`; AWS credentials come from the environment as LiteLLM expects
(`AWS_PROFILE` / `AWS_REGION_NAME` or keys). `LoremCompleter` returns valid JSON of the right shape
for every kind, for tests and offline runs (`--backend lorem`).

## Progress logging

- Start: total requests per kind; model; concurrency.
- Per level: `level 2/5 · 34 requests · 12 cached · 22 to call`.
- While running, at most every 5 s and on the last: `18/140 · 3 failed · 12.4s elapsed · ~40s left
  · 21.3k tokens`.
- Each failure: key and reason.
- End: called / reused / failed, input and output tokens, elapsed.

## Assembly

`flow-explain --narration FILE` uses `JsonlNarrator`: for each item it recomputes the key and hash
and returns the stored output. Missing or stale items return `⟨not narrated⟩ ` plus the fallback
text (the source text or fixed label); the view model gains `narration: {source, narrated, missing,
stale}`, stderr reports the counts, and the page shows a banner. Without `--narration`, the
lorem narrator is used as before.

The `Narrator` protocol gains `answer_name`, `outcome_name`, `failure_label` and `lane_name`; the
lorem narrator keeps today's fixed text for those four.

## Testing

No test calls the network. pytest covers request building (keys, dependency order, hash changes
propagating to parents), the runner with a fake completer (reuse, append and compaction, retry on
invalid JSON, failure recording, progress lines), the JSONL narrator (hit, missing, stale), and the
two CLIs end to end with the lorem backend. The E2E script runs `flow-narrate --backend lorem` then
`flow-explain --narration`.
