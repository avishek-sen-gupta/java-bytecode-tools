# Java Bytecode Tools — Agent Instructions

## Project Context

- **Languages:** Java 21+ (SootUp bytecode analysis), Python 3.13+ (visualization pipeline)
- **Build:** Maven (Java), uv (Python)
- **Test frameworks:** JUnit (Java), pytest (Python), bash E2E (`test-fixtures/run-e2e.sh`)
- **Formatter:** Black (Python), google-java-format (Java)
- **Pre-commit hooks:** Black, google-java-format, Talisman (secret detection), E2E tests
- **Specs (immutable):** `docs/superpowers/specs/` and `docs/superpowers/plans/` — never modify these. Newer specs supersede older ones by convention.

## Workflow

### Phases (mandatory, in order)

Every non-trivial task goes through these phases. Do not skip. Do not start implementing before completing brainstorm.

1. **Brainstorm** — Always invoke the `superpowers:brainstorming` skill first. Read the relevant code. Check how the existing system handles similar cases. Identify at least two approaches and their trade-offs. Ask: "does the system already have infrastructure for this?"
2. **Plan** — Choose an approach. For features spanning multiple modules, identify independently-committable units and their order. Use the `superpowers:writing-plans` skill for multi-step tasks.
3. **Test first** — Write failing tests that define the expected behavior. No implementation code until at least one test exists.
4. **Implement** — Write the minimum code to make the tests pass.
5. **Self-review** — Before committing, review your own diff (`git diff`). Check against the Design Principles and Programming Patterns sections below. Look for: workaround guards, mutation in loops, missing test coverage, weak assertions, stale docs.
6. **Verify** — Run the full test suite. All checks must pass.
7. **Commit** — One logical unit per commit.

When asked to audit or show issues, only report findings — do not fix unless explicitly asked.

### Complexity classification

Classify before starting. This determines how much ceremony is needed.

- **Light** (< 50 lines, single file, no new abstractions) — brief brainstorm.
- **Standard** (50-300 lines, 2-5 files, follows existing patterns) — brainstorm identifies the pattern being followed.
- **Heavy** (300+ lines, new abstractions, multiple subsystems) — brainstorm must produce a written design with trade-offs before any code. Break into independently-committable units. Do not attempt in a single pass.

### Commits and state

- One logical unit per commit. Each commit must have its own tests.
- Push to `main` unless otherwise instructed.
- Update README and other living docs if the diff changes public behavior, adds features, or modifies architecture. This is part of the commit, not a follow-up.
- Leave the working directory clean. No uncommitted files.
- Prefer a committed partial result over an uncommitted complete attempt. If a session may end, commit what's done with a `WIP:` prefix.

## Interaction Style

- When interrupted or cancelled, immediately proceed with the new instruction. No clarifying questions — treat interruptions as implicit redirects.
- **Brainstorm collaboratively.** Present options and trade-offs to the user and actively incorporate their input before proceeding. Do not pick an approach and start implementing without discussion.
- **Stop and consult when patching.** If an implementation requires more than one corrective patch (fix-on-fix), stop. The design is wrong. Re-brainstorm the approach with the user before adding more patches.
- **Be concise when explaining or reporting a result.** Roughly 20 lines is the ceiling. If it does
  not fit, rewrite it shorter rather than splitting it into a longer whole. When material genuinely
  remains, say so in one line and stop — wait for the user to acknowledge before continuing.

## Design Principles

- **Use existing infrastructure before adding new abstractions.** Ask: "does the system already have something that solves this?" The answer is usually yes.
- **Start from the simplest possible mechanism.** Begin with minimal intervention. Add complexity only when proven insufficient.
- **No speculative code without tests.** Every code path must have a test that exercises it.
- **Stay consistent with established patterns.** When the codebase has a way of doing something, use it.
- **Never mask bugs with workaround guards.** Don't add `is not None` checks to make tests pass. Fix the root cause.
- **Pass decisions through data, don't re-derive downstream.** If a decision was made upstream, attach it to the data. Don't re-detect via fragile lookups.

## Programming Patterns

### Code style

- **Functional programming style.** This is non-negotiable.
  - Avoid `for` loops with mutations — use comprehensions, `map`, `filter`, `reduce`.
  - **No nested for...if loops** — use comprehensions, `filter`, `itertools` instead.
  - Small, composable, pure functions. Each function does one thing, returns a value.
  - Prefer early return. Guard clauses at top of functions; happy path outside conditions.
  - No module-level mutable state or globals. Dependency injection for all external dependencies.
- **Write dumb code.** The obvious, boring implementation that a tired person can read at a glance —
  subject to the principles above, which dumb code does not get to violate. No gold-plating, no
  extra layer of indirection for a second caller that does not exist, no `try`/`catch` wrapped
  around something that does not throw, no configurability nobody asked for. Solve the problem in
  front of you.
- Constants instead of magic strings and numbers.
- **Enums for fixed sets of values, not raw strings** — but **`StrEnum` is banned**. Use `Enum`, and
  convert explicitly at serialisation boundaries.
- Logging, not `print` statements (except CLI `main()` entry points).

### Comments

- **A comment explaining what code does is a bug report against that code.** If it needs prose to be
  understood, rewrite it — better names, smaller functions, an extracted predicate — until it does
  not. Fix the code, do not annotate it.
- **Comment only for a subtlety a competent reader would genuinely miss, or an extreme edge case.**
  Why this order matters, why the obvious approach fails here, which upstream quirk forces this.
  Those are facts not recoverable from the code, so they earn their place.
- No section-header comments, no restating the signature, no narrating the next line.

### Types and values

- **No `None` checks. No `Optional` in type hints. No `X | None`.** Use null object pattern: empty collections `{}`, `[]`, empty strings `""`, `False`.
- **No defensive `.get()` with implicit `None` fallback.** Always provide a concrete default: `dict.get(key, "")`, `dict.get(key, [])`, `dict.get(key, False)`.
- **Immutable data by default.** Prefer `frozenset` over `set`, frozen dataclasses. Mutable state only in imperative shell (I/O, CLI entry points).
- Strong typing via `TypedDict` and `Enum` at API boundaries. No bare dicts at public interfaces.
- Domain-appropriate wrapping types for data crossing function boundaries.

### Testing

- **TDD is mandatory.** Write tests first, see them fail, then implement. No exceptions.
- Every new function or pass gets tests before implementation code.
- Include immutability tests (`test_does_not_mutate_input`) for pure functions that take mutable arguments.
- Concrete assertions — no `assert result is not None`. Assert specific values, shapes, fields.
- **Assert behaviour, not shape.** `assert isinstance(line, int)` passes whether or not the value is
  correct — and once written, it *locks the current behaviour in as the spec*. A test that encodes
  wrong behaviour is worse than no test: it actively defends the bug.
- **If you fix a behaviour and no existing test needs changing, you probably haven't changed it.**
  Expect to invert or delete tests. A test you must weaken to make a fix pass is a **finding** —
  stop and ask whether the test was asserting the bug.
- **A fixture agrees with whatever shape you wrote into it.** It cannot reveal what it does not
  contain. When a bug class is found, ask: *what would the fixture have needed to contain to catch
  this?* — and add exactly that.
- **Every tool must be exercised on real upstream output end-to-end, not only on fixtures.** A tool
  tested solely against hand-written inputs is untested against reality.
- **Bundle sibling assertions into one test; do not write a test per trivial getter.** If several
  assertions check structurally related facts about the same behaviour — the fields of one record,
  the shape of one emitted row — they belong in a single test with a name describing that
  behaviour. One assertion per test buys nothing here and buries the real cases in noise. Split only
  when the assertions describe genuinely different behaviours, or when a shared failure would hide
  which one broke.

### Architecture

- Functional core, imperative shell.
- Mutable state is permitted only in the imperative shell (I/O, file writes, subprocess calls). The functional core receives and returns immutable values.

## Verification

A passing test suite is not evidence. These rules exist because the suite has been fully green
while the output was badly wrong.

### A gate that cannot fail is not a gate

**Before trusting a verification, prove it can fail.** Run it against known-bad input — the pre-fix
commit, a deliberately corrupted record, a mutated field. A gate never observed failing is an
unvalidated gate. If a check reports zero discrepancies, first confirm it reports non-zero on a
defect you know is there.

Gates that "passed" while checking nothing at all:

- comparing a field by the wrong path, so every side was `None` → `None == None` → "400 roots identical"
- a loop whose body never executed → `N = 0` → "0 failures, must be 0"
- `cmp` on two files that were never created → reported "differ"
- `jq -c` preserves key order, so an "array order" check was silently re-testing key order

Each reported success or failure with total confidence. **A count of zero is a claim, and it must be
earned.** Print the population size next to it: `0 bad / 169,920 checked` is a result; `0 bad` is not.

### A gate must not share the code's assumption

If the code keys on X and the gate keys on X, the gate confirms anything. A gate keyed on the
identity is **blind by construction to every non-identity field**.

Verify against an **independent source of truth** (e.g. SootUp's own call graph, not our
serialisation of it), and compare **every field**, not just the identity being changed.

> A gate comparing `(caller, target, line)` reported exact equality — 161,821 = 161,821 — while
> 7,906 call sites were silently collapsing, because the code used that same broken identity.
> Re-keying it on `stmtId` then made it blind to a corrupted `line` field: 14,039 wrong lines
> shipped. The trap was rebuilt one axis over.

### Enumerate what a representation guaranteed before replacing it

When changing a data structure, **write down every property the old one provided and name what
replaces each.** Not only the property you are fixing.

> `TreeSet<Integer>` provided dedup, **sort-by-line**, *and* identity. It was replaced because the
> identity was wrong; nobody asked what else it was silently guaranteeing. Three regressions
> followed, each one a consumer depending on a property that had quietly disappeared.

### Report severity honestly

Distinguish, with evidence, between:

- **actively wrong** — produces incorrect output now
- **silently lossy** — drops data without erroring
- **latent trap** — correct today, but only because every consumer happens to compensate
- **cosmetic** — stale names, comments, types

Do not inflate. "Two conventions for one fact" is a latent trap, not a live bug, if every consumer
already handles both. Say so.

### Before committing

- **Run `git diff --cached --name-only` and read it.** Formatters and `git add -A` sweep in files
  you never intended to touch.
- **Never bypass the pre-commit hooks** (`--no-verify`). They run the full Java + Python + E2E
  suite, plus pyright and the formatters. A breaking cross-language schema change therefore cannot
  be split across commits — it must land as one commit.

## Client Confidentiality

This repo's tools are run against client codebases. **Nothing identifying a client may enter this
repository** — not in code, tests, fixtures, docs, or commit messages.

- **Describe findings from client codebases generically.** Name the class of bug, never the class.
  "Running the pipeline over an unrelated production codebase surfaced …", not the project name;
  "a large generated legacy class", not its fully-qualified name. This applies to commit messages
  as much as to code — a commit message is permanent and is the easiest place to leak by accident.
- **Reproduce findings on a synthetic fixture** before committing them. If a client construct
  exposed a bug, write the minimal `demo.*` equivalent and cite that. Never paste client source,
  even a single line, even as illustration.
- **Client output stays in the scratchpad.** Never write traces, projections or narratives derived
  from a client codebase into the repo tree.
- A terminology guard blocks known client terms in both staged diffs and commit messages
  (`precommit-scripts/`, blocklist at `~/.config/git/blocklist.txt`). It is a backstop, not a
  licence to paste and let the hook decide. Both hook types must be installed:
  `pre-commit install && pre-commit install --hook-type commit-msg` — the commit-message guard is a
  separate hook type and does nothing if only the default is installed.
- The hooks read `~/.config/git/terminology.toml`, not the blocklist. After editing
  `blocklist.txt`, regenerate it: `precommit-scripts/blocklist-to-toml > ~/.config/git/terminology.toml`.
  A line starting with `!` is an allow pattern: a finding on a line matching it is dropped. Patterns
  run on Go's RE2, so lookarounds are rejected.
- If the guard fires, **stop and prompt** rather than rewording until it passes.

## Talisman (Secret Detection)

- If Talisman detects a potential secret, **stop** and prompt for guidance before updating `.talismanrc`.
- Don't overwrite existing `.talismanrc` entries — add at the end.

## Code Search and Analysis Tools

### code-review-graph (knowledge graph)

Use the code-review-graph MCP tools before scanning files manually for codebase understanding:

- `semantic_search_nodes_tool` — find classes, functions, or types by name or keyword
- `query_graph_tool` — explore relationships: `callers_of`, `callees_of`, `imports_of`, `children_of`
- `get_impact_radius_tool` — understand blast radius before making changes

Fall back to grep/glob/read only when the graph doesn't cover what you need.

### JetBrains MCP Server (refactoring)

Use the JetBrains MCP server tools for refactoring Python and Java code:

- `rename_refactoring` — rename symbols with full cross-reference updates
- `replace_text_in_file` — structured text replacements via the IDE
- `reformat_file` — apply IDE formatting rules

For navigation, semantic search, and code intelligence:

- `get_symbol_info` — inspect symbol definitions, types, documentation, and usages at a given position
- `get_symbols_overview` — list classes, methods, and fields in a file or directory
- `get_project_modules` — explore module and dependency structure
- `get_project_dependencies` — list project dependencies
- `find_files_by_name_keyword` / `find_files_by_glob` — locate files by name or pattern
- `search_in_files_by_text` / `search_in_files_by_regex` — search file contents
- `list_directory_tree` — explore project structure
- `get_file_text_by_path` — read file contents via the IDE
- `get_file_problems` — show errors, warnings, and inspections for a file
- `build_project` — compile and surface build errors

Prefer JetBrains MCP tools over manual grep/glob/read for refactoring, navigation, and semantic search, as they leverage IDE indexing and handle cross-file references automatically.
