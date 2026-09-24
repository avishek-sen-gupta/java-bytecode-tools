# flow-explain — Business-Readable Flow Explainer (design)

Implements studies 1, 2, 4b and 5 of the flow-explainer design packet
(`docs/design/flow-explainer/README.md`) as a tool: it reads a `src-xcfg` graph and the original
source files, and writes one self-contained HTML page.

## Decisions (from brainstorming)

| Decision | Choice |
|---|---|
| Demo codebase | New synthetic checkout app, `test-fixtures/checkout/` (plain `javac`, no dependencies) |
| Output | One self-contained HTML file per root |
| Structure | Computed in Python from the CFG edges and the source; `src-xcfg` unchanged |
| Scope | One root flow per page |
| LLM stages | Behind a `Narrator` interface; the default `LoremNarrator` returns deterministic lorem ipsum |
| Rendering | Python builds a typed **view model**; the embedded JS renders only the view model and contains no graph logic |
| Centre of the page | A **Flow view**: a flowchart of the root flow with explanation cards in a margin, one per region, joined by leader lines; calls expand inline into nested sub-flows |

## Pipeline

```
src-xcfg JSON ──► graph (typed load)
                    │
                    ├─► significance     which methods are chapters, which are folded
                    ├─► structure        per method: region tree from post-dominators + back edges
                    ├─► conditions       compound conditions → operands → minimised truth table
                    ├─► evidence         source lines behind each region (reads the source files)
                    └─► narrator         summaries, questions, system names (lorem for now)
                              │
                              ▼
                       view model (typed, JSON-serialisable)
                         regions · cards · stations · lanes · tables
                              │
                              ▼
                       render: HTML template + embedded view model + JS renderer
```

Functional core, imperative shell: only the CLI reads files (graph, source) and writes the page.
Source reading is injected as a function so tests use fixed text.

## Region tree (per method)

Built from `flow` edges, excluding `exception` and `throw` categories (those become failure notes).

- **Loops**: back edges found by DFS from the entry; a loop's body is its natural loop; its exit is
  the header's successor outside the body.
- **Decisions**: every `cond` node that is not a loop header. Its join is its immediate
  post-dominator (towards `exit`). Each outgoing edge starts an arm, walked until the join or an
  enclosing stop (loop header, loop exit). An arm **ends** when it reaches `exit` (return/throw),
  and **leaves the loop** when it reaches the loop exit.
- **Walk**: from a start node until a stop node, emitting regions in order. Consecutive plain
  statements merge into one `action`.

Region kinds:

| Kind | Content |
|---|---|
| `sequence` | ordered children |
| `action` | one or more plain statements (their texts) |
| `call` | a statement calling a **chapter** method; expandable into that method's region tree |
| `external` | a statement calling an outside system |
| `decision` | question, condition source, arms `{answer, tone, body, ends, leavesLoop}`, `joins` |
| `loop` | header text, body |
| `exit` | a `return` or `throw` ending the method |
| `always` | a `finally` block marker |

Every region has an id, its node ids, and a source span. Failure notes attach to the region whose
node has `exception` edges into a `catch`: `{types, handler: sequence}`.

## Significance (what is a chapter)

A method with source is a **chapter** when it has a decision, a loop, an outside call, a call to a
chapter, or more than one statement. Otherwise it is **folded**: calls to it are plain statements.
Computed as a fixpoint so recursion terminates.

## Outside systems

`opaque` targets whose signature does not start with a hidden prefix (default `java.`, `javax.`,
`jdk.`). The narrator names each system; the signature's class is shown as a subtitle.

## Decision tables (study 4b)

A decision's condition `source` is parsed with tree-sitter (wrapped as a return expression).
`&&`, `||`, `!` and parentheses form the boolean structure; every other subexpression is an
operand. With 2–6 operands, the truth table is evaluated and each outcome's rows are reduced to
prime implicants (Quine–McCluskey) with a greedy cover; `any` marks a don't-care. Rows are computed,
never generated. More than 6 operands: no table, and the card says so.

## Spine (study 2)

Stations from the root method's top-level sequence: a `call` is a chapter station, `external` an
outside-system station, `loop` a station with a repeat badge, `decision` a junction labelled with
its question, and the final `exit` the terminal. At a junction the first arm that does not end
continues the line; arms that end become side branches labelled with their answer and outcome; if
all arms rejoin, the first stays on the line and the others are marked as rejoining. Stations link
to their regions.

## Lanes (study 5)

Events from a depth-first walk of the flow, expanding chapter calls (depth ≤ 4, no cycles), along
the continuing arm of every decision. Lanes: one per package of the methods visited (named by the
last package segment), one per outside system. A run of steps in one method is one box; a decision
is a diamond in its method's lane with its ending answers as pills; outside calls are boxes in their
system's lane.

## Cards

One card per `action`, `call`, `external`, `decision`, `loop` and `always` region, plus one per
chapter. A card has a title, narrator text, the span (`File.java:17–23`), the source lines, and for
decisions with a table, the table.

## View model

JSON with `root`, `title`, `methods`, `flow` (root region tree), `chapters` (region tree per
chapter method), `cards`, `spine`, `lanes`, `tables`. Every string the page shows is in the view
model; the renderer does no graph logic.

## Renderer

- **Flow tab**: the spine as an overview strip, then the flowchart built from nested HTML blocks
  (sequence, action boxes, decision headers with side-by-side arms and a join bar, loop frames,
  exit pills, expandable call boxes with nested sub-flows) with cards in a right-hand margin placed
  level with their regions (pushed down to avoid overlap) and joined by leader lines. Hover or focus
  highlights region and card together. Under 820px wide, cards sit inline under their regions.
- **Lanes tab**: SVG swimlanes from `lanes`.
- **Rules tab**: every decision with its question, source and table.
- Both themes, no network access, `prefers-reduced-motion` respected.

## CLI

`flow-explain --input graph.json --output explainer.html [--hide-prefix P]... [--source-base DIR]`
(`--source-base` resolves relative `sourcePath`s). Missing source files are an error, not a silent
gap.

## Testing

- pytest per module on small hand-built graphs, plus the real `src-xcfg` output of the demo app
  checked in as a fixture (source paths relative to the repo root).
- An E2E test runs `src-xcfg` on the demo app, then `flow-explain`, and checks the embedded view
  model.

## Out of scope

Real LLM calls, several roots per page, path enumeration (studies 4 and 6), lambda bodies.
