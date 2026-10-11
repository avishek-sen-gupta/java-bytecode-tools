# Docs Reorganisation Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Reorganise the living docs around analyst tasks — a short README, a new `docs/recipes.md`, one tool index, one template for every `docs/tools/*` page — and delete `CHEATSHEET.md` without losing anything it said.

**Architecture:** Six commits. Commit 1 lays the new skeleton and moves loose files; commits 2–6 rewrite `docs/tools/*` one pipeline area at a time. Each commit is gated by four throwaway verification scripts (run commands, options-vs-`--help`, link/anchor resolution, index completeness) that are first proven able to fail.

**Tech Stack:** Markdown, Python 3.13 (scratch verification scripts, stdlib only), bash, the repo's Java CLI (`scripts/bytecode.sh`), Python console scripts (`uv run --project python <tool>`), `scripts/src-xcfg.sh`.

**Spec:** `docs/superpowers/specs/2026-10-11-docs-reorganisation-design.md`

## Global Constraints

- Audience: an **analyst running the tools**. Lead with the task and the command; internals go last.
- Never modify anything under `docs/superpowers/` (immutable). Links *from* it to moved files are left as they are.
- Out of scope: `CLAUDE.md`, `AGENTS.md`, `PHILOSOPHY.md`, `galette-experiment/README.md`, all tool behaviour.
- Examples use only the fixture app (`test-fixtures/`, packages `com.example.*`). No client identifiers anywhere — CLAUDE.md "Client Confidentiality".
- Examples assume the repo root as working directory and `CP=test-fixtures/classes` (built by `./build.sh`).
- Keep these paths and heading texts exactly — source code and tests cite them:
  - `docs/tools/logging-agent.md` (cited by `logging-agent/src/main/java/tools/bytecode/agent/LoggingAgent.java:178`)
  - `docs/tools/ddg-slice.md` with a heading `## Known limitations` (cited by `test-fixtures/tests/test_const_terminal_slice.sh:82`)
  - `docs/tools/src-xcfg-webgl.md` (cited by `test-fixtures/tests/test_src_xcfg_webgl.sh:4`)
  - `docs/tool-order.md` (path kept so existing links stay valid)
- **Talisman:** these docs have checksum-pinned `.talismanrc` entries: `docs/tools/{dump,trace-project,trace-walk,trace-fold,reindex,buildcg-to,xtrace-slice,extra-cp,jspmap}.md`. Editing one re-enables scanning for it. If Talisman fires on commit, **STOP and ask the user** — never edit an existing `.talismanrc` entry. Removing an entry for a file this plan *deletes* (`CHEATSHEET.md`) is allowed.
- Never `--no-verify`. Run `git diff --cached --name-only` and read it before every commit.

## Review Focus

1. **A doc path or heading that code/tests cite is renamed** → the citation silently rots. Pinned by `check_code_refs.sh` (Task 0), run in every task.
2. **A rewritten heading breaks an `#anchor` in another doc** (e.g. README → `buildcg.md#seededfrom--and-what-a-rooted-graph-cannot-do`) → reader lands at the top of the page. Pinned by `check_links.py` over *all* living docs in every task, not just changed ones.
3. **A console script or Java subcommand with no doc** (`java-corpus-parse`, `parse-*`, `scan-getbean`, `merge-beans`, `bridge-cross-war`, `extract-http-invokers`, `el-precompute`) vanishes from the index → analyst cannot discover it. Pinned by `check_index.py` (Task 0), run in Task 1 and every later task.
4. **A doc's command block depends on state another doc created** (e.g. `callgraph.json` from the README) → it passes only when run in order. Pinned by `run_blocks.py` running each doc in a fresh shell from a clean tree.
5. **A CHEATSHEET-only flag or example is dropped** when the cheatsheet is deleted. Pinned by `check_cheatsheet_coverage.py` in Task 1.

---

## File map

| Path | Fate | Task |
|---|---|---|
| `README.md` | Rewritten (~100 lines) | 1 |
| `docs/recipes.md` | Created | 1 |
| `docs/tool-order.md` | Index section rewritten; diagram kept | 1 |
| `CHEATSHEET.md` | Deleted (after coverage check) | 1 |
| `docs/prolog-emit.md` | Appended verbatim to `docs/tools/prolog-emit.md` under `## Details`, then deleted | 1 (rewritten in 6) |
| `docs/per-test-jacoco.md` | `git mv` → `docs/tools/per-test-jacoco.md` | 1 (rewritten in 5) |
| `docs/analysis/*.md`, `docs/ddg-slice-receiver-conflation-bug.md` | `git mv` → `docs/archive/` + status line | 1 (limitations distilled in 3, 4) |
| `.specs/scratchpad/` | Deleted | 1 |
| `docs/tools/*.md` (39 files) | Rewritten to template | 2–6 |
| `docs/j2ee-pipeline.md` | Trimmed; remains `bean-registry` reference | 4 |

## The tool-doc template

Every `docs/tools/*.md` page after Tasks 2–6 has exactly this shape (sections with nothing to say are omitted, never left empty):

````markdown
# <tool> — <short title>

<One sentence: the question this tool answers.>

## Quick use

```bash
<1–3 commands that run on the fixture app>
```

## Options

| Option | Meaning |
|---|---|
| `--flag <arg>` | <one line> |

## Output

<The fields an analyst actually reads, as a short list or table. Full schema goes in Details.>

## Known limitations

- <one bullet per limitation, stating the observable symptom first>

## Related tools

- [`other-tool`](other-tool.md) — <why you'd go there next>

## Details

<Internals, full output schema, design rationale. Everything an analyst can skip.>
````

A shell block that cannot run on the fixture app is preceded by the line `<!-- corpus-only -->`; the block runner skips it and reports the count.

---

### Task 0: Verification scripts (scratch, not committed)

**Files:**
- Create (outside the repo): `$SCRATCH/check_links.py`, `$SCRATCH/check_options.py`, `$SCRATCH/run_blocks.py`, `$SCRATCH/check_index.py`, `$SCRATCH/check_cheatsheet_coverage.py`, `$SCRATCH/check_code_refs.sh`

`$SCRATCH` is a session scratch directory outside the repo (e.g. the agent scratchpad). Nothing in this task is committed.

**Interfaces:**
- Produces: six commands, each exiting non-zero on a defect and printing `N bad / M checked`:
  - `python3 $SCRATCH/check_links.py` — all living docs
  - `python3 $SCRATCH/check_options.py <doc.md> -- <help command...>`
  - `python3 $SCRATCH/run_blocks.py <doc.md>...`
  - `python3 $SCRATCH/check_index.py`
  - `python3 $SCRATCH/check_cheatsheet_coverage.py <cheatsheet-path>`
  - `bash $SCRATCH/check_code_refs.sh`

- [ ] **Step 1: Write `check_links.py`**

```python
#!/usr/bin/env python3
"""Exit 1 if any relative link or #anchor in the living docs does not resolve."""
import re
import subprocess
import sys
from collections import Counter
from pathlib import Path

FENCE = re.compile(r"^```.*?^```", re.S | re.M)
LINK = re.compile(r"\[[^\]]*\]\(([^)\s]+)\)")
HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*#*\s*$", re.M)
INLINE_LINK = re.compile(r"\[([^\]]*)\]\([^)]*\)")


def living_docs(root: Path) -> list[Path]:
    out = subprocess.run(["git", "ls-files", "*.md"], cwd=root, capture_output=True, text=True, check=True)
    return [root / p for p in out.stdout.split() if not p.startswith("docs/superpowers/")]


def slug(heading: str) -> str:
    text = INLINE_LINK.sub(r"\1", heading).replace("`", "").strip().lower()
    return re.sub(r"[^\w\- ]", "", text).replace(" ", "-")


def anchors(path: Path) -> frozenset[str]:
    body = FENCE.sub("", path.read_text())
    seen: Counter[str] = Counter()
    result = []
    for h in HEADING.findall(body):
        s = slug(h)
        result.append(s if seen[s] == 0 else f"{s}-{seen[s]}")
        seen[s] += 1
    return frozenset(result)


def broken_links(path: Path) -> list[str]:
    body = FENCE.sub("", path.read_text())
    targets = [t for t in LINK.findall(body) if not re.match(r"[a-z]+:", t)]
    return [t for t in targets if not resolves(path, t)]


def resolves(source: Path, target: str) -> bool:
    file_part, _, anchor = target.partition("#")
    dest = (source.parent / file_part).resolve() if file_part else source
    if not dest.exists():
        return False
    if not anchor or dest.suffix != ".md":
        return True
    return anchor in anchors(dest)


def main() -> None:
    root = Path(sys.argv[1]) if len(sys.argv) > 1 else Path.cwd()
    docs = living_docs(root)
    bad = [(d.relative_to(root), t) for d in docs for t in broken_links(d)]
    for d, t in bad:
        print(f"BROKEN {d}: {t}")
    total = sum(len(LINK.findall(FENCE.sub("", d.read_text()))) for d in docs)
    print(f"{len(bad)} bad / {total} links checked in {len(docs)} docs")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
```

- [ ] **Step 2: Write `check_options.py`**

```python
#!/usr/bin/env python3
"""Exit 1 if the long flags in a doc's '## Options' section differ from the tool's --help.

Usage: check_options.py <doc.md> -- <help command...>
"""
import re
import subprocess
import sys
from pathlib import Path

FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")
IGNORED = frozenset({"--help", "--version"})


def options_section(text: str) -> str:
    match = re.search(r"^## Options\s*$(.*?)(?=^## |\Z)", text, re.S | re.M)
    return match.group(1) if match else ""


def main() -> None:
    sep = sys.argv.index("--")
    doc = Path(sys.argv[1])
    help_cmd = sys.argv[sep + 1 :]
    help_out = subprocess.run(help_cmd, capture_output=True, text=True)
    help_flags = frozenset(FLAG.findall(help_out.stdout + help_out.stderr)) - IGNORED
    doc_flags = frozenset(FLAG.findall(options_section(doc.read_text()))) - IGNORED
    missing = sorted(help_flags - doc_flags)
    phantom = sorted(doc_flags - help_flags)
    for f in missing:
        print(f"MISSING from {doc}: {f}")
    for f in phantom:
        print(f"PHANTOM in {doc} (not in --help): {f}")
    print(f"{len(missing) + len(phantom)} bad / {len(help_flags | doc_flags)} flags checked ({doc.name})")
    sys.exit(1 if (missing or phantom or not help_flags) else 0)


if __name__ == "__main__":
    main()
```

`not help_flags` fails the check when the help command itself produced nothing — a zero-flag comparison is not a pass.

- [ ] **Step 3: Write `run_blocks.py`**

```python
#!/usr/bin/env python3
"""Run every ```bash block of each doc, in order, in one fresh shell per doc, from the repo root.

Blocks preceded by '<!-- corpus-only -->' are skipped and counted. New untracked files the
blocks create are deleted afterwards; a modified tracked file is a failure.
"""
import re
import subprocess
import sys
from pathlib import Path

BLOCK = re.compile(r"(<!-- corpus-only -->\s*\n)?```bash\n(.*?)^```", re.S | re.M)
PRELUDE = "set -euo pipefail\nexport CP=test-fixtures/classes\n"


def untracked() -> frozenset[str]:
    out = subprocess.run(["git", "status", "--porcelain", "--untracked-files=all"], capture_output=True, text=True, check=True)
    return frozenset(out.stdout.splitlines())


def run_doc(doc: Path) -> tuple[int, int, int]:
    blocks = BLOCK.findall(doc.read_text())
    runnable = [body for marker, body in blocks if not marker]
    script = PRELUDE + "".join(f"echo '>>> block {i}' >&2\n{b}\n" for i, b in enumerate(runnable))
    result = subprocess.run(["bash", "-c", script], capture_output=True, text=True)
    if result.returncode != 0:
        print(f"FAIL {doc}:\n{result.stderr[-2000:]}")
    return (1 if result.returncode else 0, len(runnable), len(blocks) - len(runnable))


def main() -> None:
    before = untracked()
    results = [run_doc(Path(d)) for d in sys.argv[1:]]
    after = untracked()
    created = sorted(line[3:] for line in after - before if line.startswith("??"))
    dirtied = sorted(line[3:] for line in after - before if not line.startswith("??"))
    for path in created:
        Path(path).unlink()
    for path in dirtied:
        print(f"MODIFIED TRACKED FILE: {path}")
    failed = sum(r[0] for r in results)
    print(f"{failed} docs failed / {len(results)} docs; {sum(r[1] for r in results)} blocks run, "
          f"{sum(r[2] for r in results)} corpus-only skipped; {len(created)} scratch files removed")
    sys.exit(1 if (failed or dirtied) else 0)


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Write `check_index.py`**

```python
#!/usr/bin/env python3
"""Exit 1 if any console script or Java subcommand is missing from docs/tool-order.md."""
import re
import subprocess
import sys
import tomllib
from pathlib import Path

EXTRA = frozenset({"src-xcfg", "logging-agent"})


def console_scripts() -> frozenset[str]:
    data = tomllib.loads(Path("python/pyproject.toml").read_text())
    return frozenset(data["project"]["scripts"])


def java_subcommands() -> frozenset[str]:
    out = subprocess.run(["scripts/bytecode.sh", "--help"], capture_output=True, text=True)
    commands = out.stdout.split("Commands:", 1)[1]
    return frozenset(re.findall(r"^  ([a-z][a-z0-9-]+)\s", commands, re.M))


def main() -> None:
    index = Path("docs/tool-order.md").read_text()
    tools = console_scripts() | java_subcommands() | EXTRA
    missing = sorted(t for t in tools if f"`{t}`" not in index)
    for t in missing:
        print(f"NOT INDEXED: {t}")
    print(f"{len(missing)} bad / {len(tools)} tools checked")
    sys.exit(1 if missing or not tools else 0)


if __name__ == "__main__":
    main()
```

- [ ] **Step 5: Write `check_cheatsheet_coverage.py`**

```python
#!/usr/bin/env python3
"""Exit 1 if a flag from a CHEATSHEET section is absent from that tool's doc and from recipes.

Usage: check_cheatsheet_coverage.py <cheatsheet.md>
"""
import re
import sys
from pathlib import Path

SECTION = re.compile(r"^### (.*?)$(.*?)(?=^##)", re.S | re.M)
LEADING_TOOL = re.compile(r"^`([a-z0-9-]+)`")
FLAG = re.compile(r"(?<![\w-])--[a-z][a-z0-9-]*")


def tool_of(heading: str) -> str:
    match = LEADING_TOOL.match(heading)
    return match.group(1) if match else ""


def living_text() -> str:
    paths = [Path("README.md"), Path("docs/recipes.md"), Path("docs/j2ee-pipeline.md"), *Path("docs/tools").glob("*.md")]
    return "\n".join(p.read_text() for p in paths if p.exists())


def main() -> None:
    cheatsheet = Path(sys.argv[1]).read_text() + "\n##"
    everywhere = living_text()
    recipes = Path("docs/recipes.md").read_text()
    pairs = [
        (tool_of(heading), flag)
        for heading, body in SECTION.findall(cheatsheet)
        for flag in sorted(frozenset(FLAG.findall(body)))
    ]

    def covered(tool: str, flag: str) -> bool:
        tool_doc = Path(f"docs/tools/{tool}.md")
        home = tool_doc.read_text() if tool and tool_doc.exists() else everywhere
        return flag in home or flag in recipes

    bad = [(t, f) for t, f in pairs if not covered(t, f)]
    for t, f in bad:
        print(f"LOST {t}: {f}")
    print(f"{len(bad)} bad / {len(pairs)} (tool, flag) pairs checked")
    sys.exit(1 if bad or not pairs else 0)


if __name__ == "__main__":
    main()
```

- [ ] **Step 6: Write `check_code_refs.sh`**

```bash
#!/usr/bin/env bash
# Exit 1 if a docs/*.md path cited from a non-markdown file no longer exists.
set -uo pipefail
refs=$(git grep -ohE 'docs/[A-Za-z0-9_./-]+\.md' -- ':!*.md' ':!.talismanrc' | sort -u)
total=$(printf '%s\n' "$refs" | grep -c .)
bad=0
while read -r ref; do
  [ -e "$ref" ] || { echo "MISSING $ref"; bad=$((bad + 1)); }
done <<< "$refs"
grep -q '^## Known limitations' docs/tools/ddg-slice.md || { echo "MISSING heading in ddg-slice.md"; bad=$((bad + 1)); }
echo "$bad bad / $((total + 1)) code references checked"
[ "$bad" -eq 0 ]
```

- [ ] **Step 7: Prove each gate can fail**

Run each against a deliberately broken input and confirm a non-zero exit and a non-zero `bad` count:

```bash
printf '[x](nope.md)\n[y](README.md#no-such-anchor)\n' > docs/_gate_probe.md && git add -N docs/_gate_probe.md
python3 $SCRATCH/check_links.py; echo "exit=$?"              # expect exit=1, 2 bad
git rm -q --cached docs/_gate_probe.md; rm docs/_gate_probe.md

printf '## Options\n\n`--input`\n' > $SCRATCH/opt_probe.md
python3 $SCRATCH/check_options.py $SCRATCH/opt_probe.md -- scripts/bytecode.sh test-fixtures/classes ddg-slice --help; echo "exit=$?"   # expect exit=1 (missing --method etc.)

printf '```bash\nfalse\n```\n' > $SCRATCH/blk_probe.md
python3 $SCRATCH/run_blocks.py $SCRATCH/blk_probe.md; echo "exit=$?"          # expect exit=1

python3 $SCRATCH/check_index.py; echo "exit=$?"              # expect exit=1 today (java-corpus-parse etc. unindexed)

python3 $SCRATCH/check_cheatsheet_coverage.py CHEATSHEET.md; echo "exit=$?"   # expect exit=1 today (docs/recipes.md does not exist yet)

sed -i.bak 's/^## Known limitations/## Limits/' docs/tools/ddg-slice.md
bash $SCRATCH/check_code_refs.sh; echo "exit=$?"            # expect exit=1
mv docs/tools/ddg-slice.md.bak docs/tools/ddg-slice.md
git status --porcelain                                      # expect empty
```

Then run `check_links.py` and `check_code_refs.sh` on the untouched tree and record the baseline counts. If either reports defects on the current tree, list them — they are pre-existing and Task 1 must fix them.

---

### Task 1: Skeleton — README, recipes, index, CHEATSHEET removal, loose files

**Files:**
- Create: `docs/recipes.md`, `docs/archive/` (4 moved files)
- Modify: `README.md`, `docs/tool-order.md`, `docs/tools/prolog-emit.md` (append only), `.talismanrc` (remove the `CHEATSHEET.md` entry only)
- Move: `docs/per-test-jacoco.md` → `docs/tools/per-test-jacoco.md`; `docs/analysis/ddg-slice-unbounded-field-literal-not-surfaced.md`, `docs/analysis/extra-cp-jar-level-ordering-can-prefer-stale-copy.md`, `docs/ddg-slice-receiver-conflation-bug.md` → `docs/archive/`
- Delete: `CHEATSHEET.md`, `docs/prolog-emit.md`, `.specs/scratchpad/`

**Interfaces:**
- Consumes: Task 0 scripts.
- Produces: `docs/recipes.md` section anchors that Tasks 2–6 link to from "Related tools":
  `#who-calls-x--what-does-x-reach`, `#show-me-the-control-flow-from-x-to-y`, `#where-does-this-value-come-from`, `#under-what-conditions-is-line-n-reached`, `#which-java-code-does-this-jspjsf-page-call`, `#what-actually-ran-at-runtime`, `#query-the-program-with-prolog`, `#running-on-a-real-codebase`, `#diagnostics`.

- [ ] **Step 1: Record the failing baseline**

```bash
python3 $SCRATCH/check_index.py                          # expect FAIL: lists unindexed tools
python3 $SCRATCH/check_cheatsheet_coverage.py CHEATSHEET.md   # expect FAIL: recipes.md absent
git show HEAD:CHEATSHEET.md > $SCRATCH/CHEATSHEET.orig.md
```

Save both outputs; they are the defect lists this task must drive to zero.

- [ ] **Step 2: Write `docs/recipes.md`**

Structure (headings exactly as below — Tasks 2–6 link to these anchors):

```markdown
# Recipes

Task-first: find your question, run the commands, follow the links for every option.
All commands run from the repo root on the fixture app (`./build.sh` first). `CP=test-fixtures/classes`.

## Who calls X / what does X reach?
## Show me the control flow from X to Y
## Where does this value come from?
## Under what conditions is line N reached?
## Which Java code does this JSP/JSF page call?
## What actually ran at runtime?
## Query the program with Prolog
## Running on a real codebase
## Diagnostics
```

Each section contains, in this order: one or two sentences on when to use it; a self-contained ```bash block (it must create every file it reads — e.g. it runs `buildcg` itself rather than assuming the README's `callgraph.json`); a short "Read the output" list naming the 2–4 fields that answer the question; a "See" line linking the tool docs. Draw commands from these sources, adapting them to the fixture app:

| Section | Source |
|---|---|
| Who calls X | `CHEATSHEET.md` §`buildcg`, §`buildcg-to`, §`calltree`, §`calltree-print`, §`frames-print`, §`calltree-to-dot` |
| Control flow | `README.md` §Quick Start; `CHEATSHEET.md` §`cfg-root`, §`xtrace-slice`, §`xtrace-semantic`, §`xtrace-semantic-to-dot`, §`src-xcfg` |
| Value origin | `CHEATSHEET.md` §`ddg-inter-cfg`, §`ddg-slice`, §`ddg-format` |
| Reaching conditions | `CHEATSHEET.md` §`reaching-conditions` |
| JSP/JSF | `docs/j2ee-pipeline.md` §`bean-registry` — the short path; `CHEATSHEET.md` §`jspmap`; `docs/tools/page-map.md`, `docs/tools/extra-cp.md` |
| Runtime | `CHEATSHEET.md` §`logging-agent`, §Runtime trace pipeline, §`trace-md` |
| Prolog | `CHEATSHEET.md` §`ast-emit`, §`prolog-emit`, §`prolog-runner` |
| Real codebase | `README.md` §Analyzing a WAR file, §Rooted mode, §Large codebases (move the prose, tightened; keep the measured numbers) |
| Diagnostics | `CHEATSHEET.md` §`dump`, §`symbol-types`, §`call-target-repetition` |

A block that needs a real corpus (WAR input, heap sizing) gets `<!-- corpus-only -->` on the line above it.

- [ ] **Step 3: Rewrite `README.md`**

Sections, in order (target ~100 lines):
1. Title, badges, one paragraph: two analysis paths (SootUp bytecode; javac source) — one sentence each on when to use which. Keep the example SVG.
2. `## Setup` — `./build.sh`, requirements line, the two `pre-commit install` lines, cprover link.
3. `## Command shape` — the usage line and three bullets (`--prefix`, Java stdout/`--output`, Python stdin/stdout). Replace the `uv --directory` paragraph with: "Run from the repo root and use `uv run --project python` (not `--directory`, which changes directory and breaks relative paths)."
4. `## First run` — the current Quick Start block unchanged.
5. `## What do you want to do?` — a two-column table, question → link to each `docs/recipes.md` anchor from the Interfaces list; a final row "Every tool, in pipeline order → [docs/tool-order.md](docs/tool-order.md)".
6. `## Repo layout` — unchanged tree.
7. `## Testing` — current content, tightened.

Delete: `### Analyzing a WAR file`, `### Rooted mode`, `### Large codebases` (moved to recipes), `## Documentation` and its tool index, `## Notes` (fold anything still useful into the relevant tool doc's Details).

Any README anchor linked from elsewhere (`check_links.py` will name it) is either kept or the inbound link is updated.

- [ ] **Step 4: Rewrite the index in `docs/tool-order.md`**

Keep the mermaid diagram. Replace everything from `## Tool Index` down with:

```markdown
## Tool index

One line per tool. Start from [the recipes](recipes.md) if you know the question but not the tool.

### Java CLI — `scripts/bytecode.sh [--prefix P]... <classpath> <subcommand>`

| Tool | Answers |
|---|---|
| [`buildcg`](tools/buildcg.md) | <one line> |
...
```

Sections: Java CLI subcommands; `scripts/src-xcfg.sh`; Python console scripts grouped as Call graph & CFG / Data flow / J2EE / Runtime / Prolog / Other; `logging-agent`. Tools without a `docs/tools` page (`parse-faces-config`, `parse-spring-beans`, `parse-jsf-navigation`, `parse-web-xml`, `parse-remoting-config`, `extract-http-invokers`, `bridge-cross-war`, `scan-getbean`, `merge-beans`, `bean-registry`) link to `j2ee-pipeline.md`. For `java-corpus-parse` and `el-precompute`, read `--help` and their source module (`python/org/mojo/tools/java_corpus_parse.py`; `el-precompute` in `java/bytecode-cli`) and write a one-line description with no link.

- [ ] **Step 5: Move and merge loose files**

```bash
git mv docs/per-test-jacoco.md docs/tools/per-test-jacoco.md
mkdir -p docs/archive
git mv docs/analysis/ddg-slice-unbounded-field-literal-not-surfaced.md docs/archive/
git mv docs/analysis/extra-cp-jar-level-ordering-can-prefer-stale-copy.md docs/archive/
git mv docs/ddg-slice-receiver-conflation-bug.md docs/archive/
{ printf '\n## Details\n\n'; sed '1{/^# /d;}' docs/prolog-emit.md; } >> docs/tools/prolog-emit.md
git rm -q docs/prolog-emit.md
git rm -rq .specs/scratchpad
```

Fix any heading levels in the appended prolog-emit content so nothing above `###` appears under `## Details`.

For each archived file, determine its status from history (`git log --oneline -S'<distinctive phrase>' -- java python`) and the current tool doc, then insert as line 2:

```markdown
> **Archived investigation.** Status: <fixed in `<short-sha>` | still open — see [<tool> Known limitations](../tools/<tool>.md#known-limitations)>.
```

Distilling still-open limitations into `ddg-slice.md` and `extra-cp.md` happens in Tasks 3 and 4, which own those files.

- [ ] **Step 6: Delete `CHEATSHEET.md` after the coverage check passes**

```bash
python3 $SCRATCH/check_cheatsheet_coverage.py $SCRATCH/CHEATSHEET.orig.md
```

Expected: `0 bad / N (tool, flag) pairs checked` with N > 0. For every `LOST` line, add the flag to that tool's doc (append to its Options section with a one-line meaning taken from `--help`) or to the relevant recipe, then rerun. Only then:

```bash
git rm -q CHEATSHEET.md
```

Remove the two-line `CHEATSHEET.md` entry (`filename:` + `checksum:`) from `.talismanrc`. Touch no other entry.

- [ ] **Step 7: Run every gate**

```bash
python3 $SCRATCH/check_links.py
python3 $SCRATCH/check_index.py
bash $SCRATCH/check_code_refs.sh
python3 $SCRATCH/run_blocks.py README.md docs/recipes.md
python3 $SCRATCH/check_cheatsheet_coverage.py $SCRATCH/CHEATSHEET.orig.md
```

Expected: each prints `0 bad / N checked` with N > 0 and exits 0; `run_blocks.py` reports `0 docs failed / 2 docs` with a non-zero `blocks run`. `git status --porcelain` shows only the intended changes.

- [ ] **Step 8: Commit**

```bash
git add -A README.md docs/recipes.md docs/tool-order.md docs/tools/prolog-emit.md docs/tools/per-test-jacoco.md docs/archive docs/analysis docs/per-test-jacoco.md docs/prolog-emit.md docs/ddg-slice-receiver-conflation-bug.md CHEATSHEET.md .specs .talismanrc
git diff --cached --name-only
git commit -m "docs: reorganise entry points around analyst tasks

README shrinks to setup, first run and a question-to-recipe table; new docs/recipes.md;
docs/tool-order.md is the single tool index; CHEATSHEET.md removed after a coverage
check; investigations archived; prolog-emit design notes merged into its tool doc."
```

If Talisman fires: STOP and ask the user (Global Constraints).

---

### Tasks 2–6: Rewrite tool docs to the template, one area per commit

Every one of these tasks follows the same procedure on its own file list. The procedure is written out once here and applies verbatim to each task; the per-task sections below give the file list, help commands and area-specific notes.

**Procedure (per task):**

- [ ] **Step 1: Record the failing baseline.** For each doc in the task, run `check_options.py` with its help command (table below) and `run_blocks.py` on the doc. Save the output. Discrepancies here are the defects the rewrite fixes; a doc that already passes still gets the template.
- [ ] **Step 2: Rewrite each doc to the template.** Keep every true fact; cut repetition and narrative. Move schemas and internals to `## Details`. `## Options` must list exactly the flags in `--help` (both directions). `## Quick use` commands must run on the fixture app or carry `<!-- corpus-only -->`. "Related tools" links to sibling docs and to the matching `docs/recipes.md` anchor.
- [ ] **Step 3: Run the gates.**
  ```bash
  for each doc: python3 $SCRATCH/check_options.py <doc> -- <help command>
  python3 $SCRATCH/run_blocks.py <all docs in this task>
  python3 $SCRATCH/check_links.py
  python3 $SCRATCH/check_index.py
  bash $SCRATCH/check_code_refs.sh
  ```
  Expected: every line `0 bad / N checked`, N > 0; `0 docs failed`.
- [ ] **Step 4: Commit** with `git add` of exactly the task's files, `git diff --cached --name-only` read, message `docs(<area>): rewrite tool docs to the analyst template` + the Co-Authored-By line. If Talisman fires on a pinned doc: STOP and ask the user.

**Help commands:**

| Kind | Help command |
|---|---|
| Java subcommand `<s>` | `scripts/bytecode.sh test-fixtures/classes <s> --help` |
| Python console script `<t>` | `uv run --project python <t> --help` |
| `src-xcfg` | `scripts/src-xcfg.sh --help` |
| `logging-agent`, `per-test-jacoco` | No `--help`: skip `check_options.py`; instead verify each documented system property / option against the source (`LoggingAgent.java` usage text at line ~446; `per-test-jacoco` README section in its pom/module) and list what was checked in the commit message. |

### Task 2: Call graph & CFG

**Files (modify):** `docs/tools/buildcg.md`, `buildcg-to.md`*, `buildcg-corpus.md`, `dump.md`*, `cfg-root.md`, `calltree.md`, `calltree-print.md`, `calltree-to-dot.md`, `frames-print.md`, `xtrace-slice.md`*, `xtrace-semantic.md`, `xtrace-semantic-to-dot.md`, `xtrace-to-dot.md`, `xtrace-validate.md`, `xtrace-source-enrich.md`, `xtrace-src-flat-paths.md`, `src-xcfg.md`, `src-xcfg-to-dot.md`, `src-xcfg-webgl.md` (* = Talisman-pinned)

**Notes:** `buildcg.md` must keep the anchor `#seededfrom--and-what-a-rooted-graph-cannot-do` (or every inbound link is updated in this commit). `src-xcfg-webgl.md` path is cited by a test.

### Task 3: Data flow

**Files (modify):** `docs/tools/ddg-inter-cfg.md`, `ddg-slice.md`, `ddg-format.md`, `reaching-conditions.md`, `symbol-types.md`, `call-target-repetition.md`; `docs/archive/ddg-slice-*.md` (status line only, if Step 2 changes it)

**Notes:** `ddg-slice.md` keeps the exact heading `## Known limitations`. Copy each still-open limitation from `docs/archive/ddg-slice-unbounded-field-literal-not-surfaced.md` and `docs/archive/ddg-slice-receiver-conflation-bug.md` into it as a symptom-first bullet linking to the archive file.

### Task 4: J2EE

**Files (modify):** `docs/tools/jspmap.md`*, `page-map.md`, `extra-cp.md`*, `el-precompute-corpus.md`, `docs/j2ee-pipeline.md`

**Notes:** `docs/j2ee-pipeline.md` is not a single-tool page: keep its diagram and manual composition; open with one sentence pointing to the recipe for the short path; add a `## bean-registry` section in template order (Quick use / Options / Output) and run `check_options.py` on that section's flags against `uv run --project python bean-registry --help` by copying the section to a scratch file with a `## Options` heading. Copy still-open limitations from `docs/archive/extra-cp-jar-level-ordering-can-prefer-stale-copy.md` into `extra-cp.md`.

### Task 5: Runtime

**Files (modify):** `docs/tools/logging-agent.md`, `trace-md.md`, `trace-walk.md`*, `trace-project.md`*, `trace-fold.md`*, `trace-narrate.md`, `reindex.md`*, `per-test-jacoco.md`

**Notes:** `logging-agent.md` path is cited by `LoggingAgent.java`. `reindex` needs an external SCIP indexer — its Quick use is `<!-- corpus-only -->` unless `--help` shows a fixture-runnable mode.

### Task 6: Prolog

**Files (modify):** `docs/tools/ast-emit.md`, `prolog-emit.md`, `prolog-runner.md`

**Notes:** `prolog-emit.md` now carries the old `docs/prolog-emit.md` under `## Details` (from Task 1); deduplicate it against the top sections and keep only what an analyst cannot get from Quick use / Options / Output.

---

### Task 7: Final sweep and push

- [ ] **Step 1:** Run every gate across everything:
  ```bash
  python3 $SCRATCH/check_links.py && python3 $SCRATCH/check_index.py && bash $SCRATCH/check_code_refs.sh
  python3 $SCRATCH/run_blocks.py README.md docs/recipes.md docs/j2ee-pipeline.md docs/tools/*.md
  ```
  Expected: all `0 bad`, populations printed.
- [ ] **Step 2:** `wc -l README.md docs/recipes.md docs/tool-order.md docs/tools/*.md | tail -1` and compare with the pre-Task-1 total for the same set plus `CHEATSHEET.md` (8,493 lines across all living docs before). Report the before/after in the final summary.
- [ ] **Step 3:** `git status --porcelain` is empty; `git push origin main`.
