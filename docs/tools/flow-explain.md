# flow-explain — Business-Readable Flow Explainer

Turns one [`src-xcfg`](src-xcfg.md) graph and the original source files into a self-contained HTML
page that explains the flow to someone who will not read the code. It implements studies 1, 2, 4b
and 5 of the [flow explainer design packet](../design/flow-explainer/README.md).

**Invocation:** `uv run --project python flow-explain --input graph.json --output explainer.html`

The narrative text (summaries, questions, answer, outcome, failure, lane, system and condition
names) comes from a `Narrator`. With `--narration`, it is read from the JSONL that
[`flow-narrate`](flow-narrate.md) wrote, so building the page never calls a model; without it,
deterministic lorem ipsum fills the summaries and fixed labels fill the names. Everything
structural is computed from the graph.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | one of | `src-xcfg` JSON for one root |
| `--manifest <file>` | one of | Several flows as tabs of one page; see [Manifest](#manifest). Replaces `--input` and `--narration` |
| `--output <file>` | yes | HTML page to write |
| `--hide-prefix <pkg.>` | no | Package prefix of calls that are library plumbing rather than outside systems (repeatable; default `java.`, `javax.`, `jdk.`) |
| `--narration <file>` | no | Narration JSONL written by [`flow-narrate`](flow-narrate.md). Without it the narrative text is lorem ipsum. Missing or out-of-date items show `⟨not narrated⟩` and are counted |
| `--source-base <dir>` | no | Resolves relative `sourcePath` values (default: current directory). A missing source file is an error |

## Example

```bash
scripts/src-xcfg.sh --src-root test-fixtures/checkout \
  --root 'com.example.checkout.web.CheckoutController#submit' --output /tmp/checkout.json
uv run --project python flow-explain --input /tmp/checkout.json --output /tmp/checkout.html
open /tmp/checkout.html
```

`test-fixtures/checkout/` is a synthetic checkout app written to exercise every view: guard
clauses, a stock loop, a delivery `switch` with a compound condition, a declined-payment `catch`, a
`finally`, and two outside systems (interfaces with no implementation in the source).

## Manifest

`--manifest` renders several flows into one page, with a sidebar listing one entry per tab:

```json
{
  "title": "Checkout entry points",
  "tabs": [
    {
      "label": "Submit order",
      "input": "graphs/submit.json",
      "narration": "graphs/submit.jsonl",
      "trigger": {"kind": "HTTP POST", "quote": "/checkout", "file": "web.xml", "line": 12},
      "cics_programs": ["ORD001"]
    },
    {"label": "Cancel order", "input": "graphs/cancel.json"}
  ]
}
```

| Field | Required | Meaning |
|---|---|---|
| `title` | yes | Page title |
| `tabs[].label` | yes | Sidebar entry |
| `tabs[].input` | yes | `src-xcfg` JSON; a relative path resolves against the current directory |
| `tabs[].narration` | no | That flow's `flow-narrate` JSONL; without it the tab uses lorem ipsum |
| `tabs[].trigger` | no | What starts the flow: `kind` is shown in the sidebar, `quote` and `file:line` in the bar above the page. Without it the bar is hidden |
| `tabs[].cics_programs` | no | CICS program names, shown in the sidebar and trigger bar as links to `../out-<PROGRAM>-microsite/index.html` |

`--hide-prefix` and `--source-base` apply to every tab.

## The page

- **Flow** (default tab)
  - An **overview strip** (study 2): the root flow as stations on a line. Calls into chapters are
    stations, decisions are diamond junctions, and each exit hangs below its station with its
    answer. Click a station to jump to it.
  - A **flowchart** of the root flow with **explanation cards** in the right margin, one per
    region, level with it and joined by a leader line. Hovering a region or its card highlights
    both. Chapter calls have an **Open** button that expands the called method inline as a nested
    sub-flow (study 1). Decisions show their question, then one column per answer: the answer that
    carries on, the ones that end the flow, and whether answers rejoin. Loops are framed as
    "Repeat for each". Failures appear under the step that can raise them and expand to show the
    handler. Under 900px wide the cards sit inline under their regions.
  - Cards show placeholder narrative, the source location, and the exact source lines (with the
    lines the region covers highlighted). A decision with a compound condition carries its
    **decision table** (study 4b).
- **Who does what** (study 5): swimlanes, one per package and one per outside system, with time
  running left to right. Decisions are diamonds in the lane that owns them, with the ending answers
  beside them.
- **Rules**: every decision in the flow, with its question, location, condition, and decision table
  where the condition has 2–6 operands.

## How the view model is built

The page draws a view model computed in Python and embedded as JSON; the page's script contains no
graph logic.

1. **Chapters.** A method with source is a chapter when it has a decision or loop, more than one
   statement, or a call to an outside system, or calls another chapter. Other methods (getters,
   one-line helpers) fold into the statement that calls them.
2. **Region tree per chapter.** From the `flow` edges without exception edges: loops are natural
   loops of DFS back edges, and decisions join at their immediate post-dominator. A decision whose
   arms never rejoin (a guard clause) keeps the largest arm on the main line. Plain statements in a
   row merge into one step. `exception` edges into a `catch` become failure notes on the raising
   step.
3. **Decision tables.** The condition's source is parsed with tree-sitter: `&&`, `||`, `!` and
   parentheses are the structure, and every other subexpression is an operand. The truth table is
   evaluated and each outcome is reduced to prime implicants (Quine–McCluskey), so the rows are
   computed, never generated.
4. **Stations, lanes, cards, rules** are derived from the region trees; cards read the source
   files for their evidence lines.

## What needs a real model

Everything structural on the page is computed and must stay computed. The stages below are the
ones that need language, either **generation** (writing text) or **classification** (making a
judgement the graph cannot). All nine generation stages are produced by
[`flow-narrate`](flow-narrate.md) and read at assembly through the `Narrator` interface
(`python/org/mojo/tools/flow_explain/narrator.py`); classification is still done by fixed rules,
listed here so each can be replaced deliberately.

### Generation: produced by flow-narrate

| Stage | `Narrator` method | Called from (`viewmodel.py`) | Unit | Input to give the model | Output |
|---|---|---|---|---|---|
| Region summary | `summary(region_id, 1–2)` | `card()` | One per carded region: action, call, external, decision, loop | The region's statement `text` and `source` lines; for a decision or loop, the summaries of its arms or body; the enclosing chapter's summary for context | 1–2 plain sentences, no code terms |
| Chapter summary | `summary(signature, 2)` | `chapter()` | One per chapter method | The method's region tree, with the summaries of its regions and of the chapters it calls (bottom-up) | 2 sentences saying what the method does for the business |
| Decision question | `question(region_id)` | `label()`, `rules()` | One per decision (`cond` node) | The condition `source`, the method's summary, and the first step of each arm | One question whose answers match the arms, e.g. "Is every item in stock?" |
| Condition names | `operand_name(node#i)` | `table()` | One per operand of a compound condition | The operand's source text and the decision's question | A short noun phrase for the table column, e.g. "Gold customer" |
| Outside system name | `system_name(signature)` | `label()`, lanes | One per outside-system signature | The signature, the interface or class name, and its Javadoc if any | The business name of the system, e.g. "Card processor" |

Summaries must be produced **bottom-up**: innermost regions, then their parents, then methods,
then the root, so every summary can reuse its children's. Each summary is keyed by region id,
which is also the key of its card, so a cache or a human correction survives regeneration.

### Generation: fixed labels without a narration file

| Stage | Where the fixed text lives | Today | What a model would add |
|---|---|---|---|
| Answer names | `ANSWERS` and `answer()` in `viewmodel.py` | `Yes`/`No`, the raw `case` label, `Otherwise`, `Each item` | Answers phrased for the question: `STANDARD` → "Standard delivery", `No` → "Out of stock" |
| Outcome names for exits | `label()` for `exit` regions | The `return`/`throw` statement text, e.g. `return "NOT_FOUND";` | "Order not found" |
| Failure explanations | `failure()` in `viewmodel.py` | "If it fails: PaymentDeclinedException" | "If the card is declined" |
| Lane names | `lanes()` in `viewmodel.py` | The last package segment, e.g. `payments` | A business area name. This may be better supplied by a person as a package → team mapping |

### Classification: decided by fixed rules today

| Decision | Rule today (`significance.py`) | Why it may need a model or a person |
|---|---|---|
| Outside system or library plumbing? | A call with no source is an outside system unless its package starts with a hidden prefix (`java.`, `javax.`, `jdk.`; `--hide-prefix`) | Third-party libraries (logging, JSON, collections helpers) are not business systems but are not under those prefixes either. A model, or an allow-list, can tell "card processor" from "JSON serialiser" |
| Is a method a chapter? | Root; or has a decision or loop; or more than one statement; or calls an outside system or another chapter | Two-line setters become chapters and meaningful one-liners fold. A model can judge "does this carry business meaning", with the structural rule as a floor |
| Which arm is the main line? | For arms that never rejoin: the one with the most statements | Usually right for guard clauses; a model can recognise the "happy path" when sizes are close |

### What must never come from a model

- Which decisions, loops, arms, exits and failures exist, and how they connect.
- Decision-table rows (evaluated from the parsed condition).
- Which source lines a card covers, and the source text itself.
- Call targets and which systems are called.

A model's output only labels things the graph already contains. Because every label is keyed by a
region id, node id or signature, wrong text is visible (the card still shows the real source) and
can be corrected without touching the structure.

## Known limitations

- Without `--narration`, the narrative text is placeholder lorem ipsum.
- Cards are placed level with their regions but pushed down to avoid overlapping, so in dense
  stretches (many short regions, or side-by-side decision arms) they drift below their regions;
  the leader lines keep the link.
- Exception edges into a `finally` copy (clean-up on failure) are not drawn; only failures handled
  by a `catch` appear.
- The chapter rule's "more than one statement" threshold is fixed.
- One root per page.
