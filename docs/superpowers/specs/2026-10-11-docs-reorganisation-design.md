# Docs Reorganisation — Design

## Goal

Make the living docs clearer, more concise and more actionable for an **analyst running the
tools against a codebase**: "I want X → run these commands", with per-tool reference second.

Out of scope: `docs/superpowers/` (immutable), `CLAUDE.md`, `AGENTS.md`, `PHILOSOPHY.md`,
`galette-experiment/README.md`, and any change to tool behaviour.

## Problems being fixed

- **Triple duplication.** `CHEATSHEET.md` (1,103 lines) restates most of `docs/tools/*`;
  `README.md` and `docs/tool-order.md` each carry a separate tool index.
- **Ambiguous status.** `docs/prolog-emit.md` duplicates `docs/tools/prolog-emit.md`; bug
  investigations (`docs/analysis/*`, `docs/ddg-slice-receiver-conflation-bug.md`) sit beside
  reference docs; `.specs/scratchpad/` is committed working material.
- **Inconsistent tool docs.** Some lead with a task, others with an options table or a schema dump.

## Target structure

### `README.md` (~100 lines, from 276)

1. What it is — one paragraph covering the bytecode path and the source path, plus the example SVG.
2. Setup — `./build.sh`, requirements, both `pre-commit install` lines.
3. Command shape — kept; the `uv --directory` warning shrinks to one line.
4. First run — the existing fixture Quick Start.
5. "What do you want to do?" — a table mapping analyst questions to sections of `docs/recipes.md`.
6. Repo layout and Testing — short, for contributors.

Rooted mode, Large codebases and WAR input move to `docs/recipes.md`. The README tool index is
removed.

### `docs/recipes.md` (new)

One section per question. Each section: when to use it (1–2 lines), the commands, what to read in
the output, links to the tool docs.

| Question | Tools |
|---|---|
| Who calls X / what does X reach? | `buildcg`, `buildcg-to`, `calltree`, `calltree-print`, `calltree-to-dot`, `frames-print` |
| Show me the control flow from X to Y | `cfg-root`, `xtrace-slice`, `xtrace-semantic`, `xtrace-semantic-to-dot`, `src-xcfg` |
| Where does this value come from? | `ddg-inter-cfg`, `ddg-slice`, `ddg-format` |
| Under what conditions is line N reached? | `reaching-conditions` |
| Which Java code does this JSP/JSF page call? | `bean-registry`, `jspmap`, `page-map`, `extra-cp` |
| What actually ran at runtime? | `logging-agent`, `trace-walk` → `trace-project` → `trace-fold` → `trace-narrate` |
| Query the program with Prolog | `ast-emit`, `prolog-emit`, `prolog-runner` |
| Running on a real codebase | WAR input, rooted mode, heap sizing, `--dispatch-scope project` |
| Diagnostics | `dump`, `symbol-types`, `call-target-repetition` |

### `docs/tool-order.md`

Keeps its path (existing links stay valid) and its pipeline diagram. It becomes the **single**
tool index: one line per tool, linking to `docs/tools/<tool>.md`.

### `CHEATSHEET.md`

Deleted. Before deletion, every option and example it contains is confirmed present in, or moved
into, the corresponding `docs/tools/*` page or `docs/recipes.md`. Nothing is dropped silently.

### Tool-doc template (`docs/tools/*.md`)

1. Title and one sentence: the question this tool answers.
2. **Quick use** — 1–3 commands.
3. **Options** — a table that matches the tool's `--help` exactly.
4. **Output** — the fields an analyst reads; the full schema goes under Details.
5. **Known limitations**
6. **Related tools**
7. **Details** — internals, full schema, design rationale.

### Loose files

| File | Disposition |
|---|---|
| `docs/prolog-emit.md` | Merged into `docs/tools/prolog-emit.md` (Details); deleted |
| `docs/j2ee-pipeline.md` | Stays as the J2EE reference (diagram + manual composition) and as the reference for `bean-registry`, which has no `docs/tools` page; its short path moves to the recipe |
| `docs/per-test-jacoco.md` | Moved to `docs/tools/per-test-jacoco.md` |
| `docs/cprover-setup.md` | Unchanged |
| `docs/analysis/*.md`, `docs/ddg-slice-receiver-conflation-bug.md` | Moved to `docs/archive/` with a one-line status header (fixed in `<commit>` / still open); still-true limitations copied into the tool doc's Known limitations |
| `.specs/scratchpad/` | Deleted |

Every inbound link to a moved or deleted file is updated in the same commit, except links inside
`docs/superpowers/`, which is immutable.

## Commit units (in order)

1. **Skeleton** — README, `docs/recipes.md`, `docs/tool-order.md` index, CHEATSHEET migration and
   deletion, loose-file moves, archive, scratchpad deletion.
2. **Call graph & CFG** — `buildcg`, `buildcg-to`, `buildcg-corpus`, `dump`, `cfg-root`,
   `calltree`, `calltree-print`, `calltree-to-dot`, `frames-print`, `xtrace-slice`,
   `xtrace-semantic`, `xtrace-semantic-to-dot`, `xtrace-to-dot`, `xtrace-validate`,
   `xtrace-source-enrich`, `xtrace-src-flat-paths`, `src-xcfg`, `src-xcfg-to-dot`, `src-xcfg-webgl`.
3. **Data flow** — `ddg-inter-cfg`, `ddg-slice`, `ddg-format`, `reaching-conditions`,
   `symbol-types`, `call-target-repetition`.
4. **J2EE** — `jspmap`, `page-map`, `extra-cp`, `el-precompute-corpus`, `docs/j2ee-pipeline.md`.
5. **Runtime** — `logging-agent`, `trace-md`, `trace-walk`, `trace-project`, `trace-fold`,
   `trace-narrate`, `reindex`, `per-test-jacoco`.
6. **Prolog** — `ast-emit`, `prolog-emit`, `prolog-runner`.

Each commit leaves the docs consistent: no half-moved content, no dangling links.

## Verification (per commit)

Throwaway scripts in the session scratchpad, not repo code. Each is first run against a
deliberately broken input to show it can fail.

- **Commands run.** Every shell block in a changed doc is executed against `test-fixtures`.
  A block that cannot run on fixtures is labelled in the doc as needing a real corpus.
- **Options match `--help`.** For each changed tool doc, the set of flags in its Options table
  equals the set in the tool's `--help` (both directions), with the population size reported.
- **Links resolve.** Every relative link and `#anchor` across all living docs resolves.
- **Nothing lost (commit 1).** Every flag and command that appears in `CHEATSHEET.md` appears
  somewhere in the remaining living docs.
- The full pre-commit suite passes.
