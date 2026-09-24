# Flow Explainer — Design Packet

How to present a `src-xcfg` graph to a business reader who will never read the code, assuming an
LLM summarises regions of the graph. This packet covers the design direction and the data it needs.
It does not specify an implementation.

- **Mockups:** [`mockups.html`](mockups.html) — open it in a browser. All mockups use a synthetic
  checkout flow (order lookup, stock reservation, card payment, confirmation), and five of them are
  interactive.
- **Upstream data:** [`docs/tools/src-xcfg.md`](../../tools/src-xcfg.md) — the `{root, nodes, edges}`
  graph every view is derived from.

## 1. Audience and job

The reader is a product owner, analyst, auditor or support lead. They know the business process in
their own words, and they want to know what the code actually does, where it can go wrong, and
whether a written summary of it can be trusted.

The page has one job: let that reader understand a whole flow end to end, and answer their own
follow-up questions ("what happens if the card is declined?", "when does express delivery become
free?") without asking an engineer.

## 2. Principles

1. **Tell the story forward.** Readers follow a sequence. Return edges are hidden, loops are shown
   as "repeat for each …" rather than backward arrows, and shared callees are read as chapters of the
   story, not as a call graph.
2. **Decisions are first-class in every view.** A decision is always shown as a question with named
   answers. The answer the main path takes and the answer that leaves it are both visible.
3. **Failure has one colour.** Every path that exists because something went wrong (an exception,
   an uncaught throw, a declined payment) is drawn in the same colour, so risk can be scanned.
4. **Outside systems are named, not hidden.** An `opaque` callee is shown as the business system
   it stands for ("Payment gateway"), in its own visual style, because vendor involvement is
   something readers care about.
5. **Graph structure is computed; only words come from the LLM.** Which decisions exist, which
   paths exist, what a compound condition evaluates to, and how much of a region a summary covers
   all come from the graph. The LLM supplies phrasing: summaries, questions, answer names, system
   names. Nothing structural is generated.
6. **Every claim can be checked.** Each summary keeps the node ids it covers, so any view can show
   coverage and open the exact source lines behind it.
7. **Progressive disclosure.** Whole flow first, one chapter on demand, code only on request.

## 3. Visual vocabulary

| Element | Meaning |
|---|---|
| Teal line / teal node | The main path |
| Amber diamond | A decision, labelled with its question |
| Amber branch | An answer that leaves the main path because of a business rule |
| Coral branch or box | Something went wrong (exception, uncaught failure, declined payment) |
| Purple box / purple lane | An outside system (an `opaque` node) |
| "↻ for each …" badge | A loop |
| "Always happens" badge | A `finally` block |
| Dashed arrow labelled "↩" | A branch that rejoins the main path |

## 4. Translating graph constructs

| In the graph | Shown as | Why |
|---|---|---|
| `cond` node + `true`/`false` edges | A question with named answers | `x > 0` means nothing to the reader; "Is the balance positive?" does. |
| Loop header + back edge | "Repeat for each item" band or badge | Backward arrows read as "start over", which is wrong. |
| `switch` + `case` edges (`detail` holds the labels) | A sorting step with labelled lanes | Matches how policy documents describe categories. |
| `call` edge into a method with source | A chapter that can be opened | Method boundaries are where the "then the X team does Y" breaks are. |
| `opaque` node | An outside system, named in plain words | Readers care that a vendor is involved, not which library method. |
| `exception` / `throw` edges | "What can go wrong" branches, in the failure colour | Failure paths are what risk reviews ask about first. |
| `finally` node (with `continuation`) | "Always happens" badge | It is a guarantee, and sign-offs rely on guarantees. |
| `return` edge | Hidden | The story moves forward; returning to the caller is implied. |
| Runs of `sequential` edges | Merged into one step | Ten statements that do one thing are one sentence. |

## 5. How a decision appears in each view

| View | Representation |
|---|---|
| Transit map | Diamond junction on the line, labelled with the question. The answer that stays on the line is marked on the line ("Yes ↓"); the other answer is written on the branch that leaves ("No → reply 'order not found'"). A branch that comes back is drawn rejoining. |
| Chapter zoom | A fork: the question on top, one column per answer with what happens next, and a footer saying whether the answers rejoin or the flow ends. |
| Rules deck | One card per decision: the question, its source location, and every answer with its consequence. |
| Scenario playback | A decision card: the question, the answer this scenario took (highlighted), and every other answer as a button that switches to a scenario taking it. |
| Compound condition | One question (the reading shape), which opens into a decision table with a row per combination that matters. Rows are computed by evaluating the expression, never generated. |
| Swimlanes | A diamond in the lane that owns the decision. Each answer leaves it labelled; an answer that hands work to another team crosses lanes like any other handoff. |
| Ways this can end | Decision answers appear as the conditions that lead to an outcome ("An order exists **and** the gateway declines the card"). |

A decision is always a `cond` node in the graph: its `source` holds the condition, and its
outgoing edges are `true`/`false`, or `case`/`default` with the labels in `detail`. The LLM
rewrites the condition as a question and names each answer; nothing else about a decision is
generated.

## 6. The studies

Each study answers a different reader question. Section 7 recommends which ones to build.

### Study 1 — Chapters you can zoom into

- **Answers:** What happens, and in what order?
- **Shows:** A strip of chapters (one per method reached through `call` edges, summarised). Opening
  a chapter shows its plain-language steps, with decisions drawn as forks. One more level shows the
  source lines the chapter covers.
- **Best for:** First contact with a flow; walkthrough meetings.
- **Derived from:** Region summaries (bottom-up) and each summary's node ids.

### Study 2 — Transit map

- **Answers:** How many ways can this go off course, and where?
- **Shows:** The main path as one vertical line of stations; every decision as a diamond junction;
  every exit as a side branch coloured by cause; loops as badges.
- **Best for:** The single overview on a wall or a slide; the default landing view.
- **Derived from:** A spine chosen as the longest path through `sequential`/`true` edges (one
  station per chapter or decision); `false`, `case`, `exception` and `throw` edges drawn as branches.

### Study 3 — Rules deck

- **Answers:** What rules does this code enforce?
- **Shows:** Only the decisions, as questions with their answers, in flow order, with source
  locations.
- **Best for:** Checking the code against a policy document.
- **Derived from:** Every `cond` node and `switch` selector.

### Study 4 — Scenario playback

- **Answers:** What happens to this particular customer?
- **Shows:** One concrete path, one sentence per step, with a progress rail. Decisions show the
  answer taken and let the reader jump to the other answer's scenario.
- **Best for:** Support, onboarding, incident reviews.
- **Derived from:** One path through the graph, fixed by choosing an answer at each decision.
  Scenarios are named by the LLM; the path itself is computed.

### Study 4b — Compound conditions as a decision table

- **Answers:** Exactly when does this rule apply?
- **Shows:** One question for a condition like `isGold() && total > 200 || manualOverride`,
  expanding into a table of the combinations that matter.
- **Best for:** Eligibility, discounts, approvals.
- **Derived from:** The `cond` node's `source` split into its `&&`/`||` operands. The LLM names the
  operands; the rows come from evaluating the expression.

### Study 5 — Swimlanes by responsibility

- **Answers:** Which teams and vendors are involved, and when?
- **Shows:** One lane per business area or outside system, flow left to right, handoffs as arrows
  crossing lanes, decisions as diamonds in their owning lane.
- **Best for:** Ownership questions, vendor risk.
- **Derived from:** Method clusters grouped into lanes (by package, mapped to team names by a
  person, not guessed), `call` edges across lanes, `opaque` nodes grouped into outside-system lanes.

### Study 6 — Ways this can end

- **Answers:** Under what conditions does outcome X happen?
- **Shows:** A list of outcomes, each with the number of paths reaching it; selecting one lists the
  decision answers that must hold.
- **Best for:** Audits, compliance, root-cause questions.
- **Derived from:** Paths from the root's `entry` to its `exit`, grouped by the last business step.
  Path enumeration must be bounded (see section 10).

### Study 7 — Evidence behind every summary

- **Answers:** Is this summary complete, and where does it come from?
- **Shows:** Per summary: a coverage meter (covered steps / steps in the region), a warning for
  anything left out, and a drawer with the exact source lines.
- **Best for:** Every view, as a drawer. It is what lets a business owner sign off a summary.
- **Derived from:** Each summary's node ids compared with the node ids in its region; `sourcePath`,
  `startLine` and `source` fill the drawer.

## 7. Recommendation

Build three layers, not all eight views:

| Layer | View | Role |
|---|---|---|
| Default | Transit map | The whole flow on one screen, with every decision and exit visible. Clicking a station opens its chapter. |
| On click | Chapter zoom | Plain-language steps with decision forks, plus the rules deck filtered to that chapter. |
| Always available | Evidence drawer | Coverage and source lines behind every summary. |

Then add **scenario playback** and **ways this can end** as two tabs on the same data, for readers
who arrive with a specific case or outcome in mind. Add **swimlanes** only when ownership is the
question being asked, since lane naming needs human input. Use **decision tables** wherever a
condition has more than one operand.

## 8. Data the views need

What `src-xcfg` already provides:

- Nodes with `kind`, `method`, `sourcePath`, `fileName`, `startLine`/`endLine`, `source`, `text`,
  `calls`, `raises`, and `continuation` on `finally` copies.
- Edges with `kind` (`flow`/`call`/`return`), `category` and `detail` — enough to tell decisions,
  cases, exceptions and throws apart without parsing strings.
- `opaque` nodes for every outside call, named by exact signature.

What has to be added, by a new pass or tool downstream of `src-xcfg`:

| Needed | Content | Why |
|---|---|---|
| Region tree | Per method, nested single-entry single-exit regions (loop, if/else, try, switch), each with its node ids | The unit an LLM summarises; the unit coverage is measured against |
| Summary records | `{regionId, nodeIds, summary}` | Chapter zoom, playback narration, evidence drawer |
| Decision records | `{nodeId, question, answers: {category/detail → name}}` | Every view's decision rendering |
| Operand records | For compound conditions: operands with names, and the evaluated table | Decision tables |
| Outside-system names | `{signature → system name}` | Purple boxes and lanes |
| Bounded path sets | Entry-to-exit paths per outcome, with the decision answers along each | Playback scenarios, ways this can end |
| Lane mapping | Package or class → team/system name, supplied by a person | Swimlanes |

The region tree is the only structural addition. It can be computed from the flow edges with
post-dominators, without new javac work.

## 9. Summarisation pipeline

1. Split each method into single-entry single-exit regions so every summary covers a closed piece
   of the graph.
2. Summarise bottom-up: innermost regions first, then parents reusing their children's summaries,
   then whole methods, then the call chain as chapters. Each prompt gets the region's node `text`
   and `source`, plus its children's summaries.
3. Record the node ids each summary covers; compute coverage by comparing them with the region's
   node ids. Anything below full coverage is flagged in the evidence drawer.
4. Ask separately for decision questions, answer names, and outside-system names, so every view
   reuses the same wording.
5. Never ask the LLM for structure: which decisions exist, which paths exist, and decision-table
   rows are all computed from the graph.

## 10. Risks and open questions

- **Path explosion.** "Ways this can end" and scenario generation enumerate paths, which grow
  exponentially with sequential decisions. Paths need a cap, grouping by outcome, and loops counted
  once. What the cap is, and how to tell the reader a count is truncated, is open.
- **Summary accuracy.** Mitigated by coverage meters, computed structure, and the evidence drawer,
  not eliminated. A reviewer workflow (approve or correct a summary) may be needed before sharing
  views widely.
- **Shared callees.** `src-xcfg` shares a callee between all its callers, so call/return is not
  paired per call site. The views must pair each return with the call it came through, or they
  will show paths that cannot happen.
- **Opaque noise.** Many opaque nodes are library calls with no business meaning (`String`,
  collections). They need filtering or collapsing before they become purple boxes; the rule for
  which ones count as outside systems is open.
- **Large flows.** A flow with dozens of chapters will not fit one transit map. Grouping chapters
  into sections, or collapsing chapters with no decisions, is untested.
- **Exception granularity.** Every call carries an implicit `RuntimeException`/`Error`; drawing all
  of them would bury the real failure paths. Only declared and explicit exceptions, and those that
  reach a `catch` or `finally`, should appear by default.
- **Loops with early exits.** A `break` out of a loop, or a `continue` that skips work, has no
  natural place in a "repeat for each" badge. It is not yet designed.
