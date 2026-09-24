# flow-explain — Business-Readable Flow Explainer

Turns one [`src-xcfg`](src-xcfg.md) graph and the original source files into a self-contained HTML
page that explains the flow to someone who will not read the code. It implements studies 1, 2, 4b
and 5 of the [flow explainer design packet](../design/flow-explainer/README.md).

**Invocation:** `uv run --project python flow-explain --input graph.json --output explainer.html`

The narrative text (summaries, questions, outside-system names, condition names) comes from a
`Narrator`. The default `LoremNarrator` fills it with deterministic lorem ipsum until an LLM is
wired in; everything structural is computed from the graph.

## Options

| Option | Required | Description |
|--------|----------|-------------|
| `--input <file>` | yes | `src-xcfg` JSON for one root |
| `--output <file>` | yes | HTML page to write |
| `--hide-prefix <pkg.>` | no | Package prefix of calls that are library plumbing rather than outside systems (repeatable; default `java.`, `javax.`, `jdk.`) |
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

## Known limitations

- The narrative text is placeholder lorem ipsum.
- Cards are placed level with their regions but pushed down to avoid overlapping, so in dense
  stretches (many short regions, or side-by-side decision arms) they drift below their regions;
  the leader lines keep the link.
- Exception edges into a `finally` copy (clean-up on failure) are not drawn; only failures handled
  by a `catch` appear.
- The chapter rule's "more than one statement" threshold is fixed.
- One root per page.
