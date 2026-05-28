# Spoon Source-Level CFG CLI

**Date:** 2026-05-29
**Status:** Approved

## Goal

A standalone CLI command `src-cfg` that uses Spoon's `ControlFlowBuilder` to build a
source-level CFG for a specific method and emit xtrace-compatible JSON. The output
plugs directly into the existing Python pipeline (`ftrace-semantic → ftrace-semantic-to-dot`)
for visualisation.

## Scope

Experiment. Single method at a time. No call-tree expansion, no inter-procedural analysis.
The target for the first run is a specific method in a multi-module Maven codebase.

## Dependencies

Two additions to `java/bytecode-cli/pom.xml` (production-scoped, not test-scoped):

- `fr.inria.gforge.spoon:spoon-core:11.2.0` — Spoon AST/model; on Maven Central
- `fr.inria.gforge.spoon:spoon-control-flow:11.2.0` — `ControlFlowBuilder`; must be
  installed from source (one-time setup)

One-time setup:
```bash
git clone https://github.com/INRIA/spoon.git /tmp/spoon
cd /tmp/spoon
mvn install -pl spoon-control-flow -am -DskipTests -q
```

## Command

```
src-cfg --source-root <dir> --class <fqcn> --method <name> [--output <path>]
```

| Flag | Required | Description |
|---|---|---|
| `--source-root` | yes | Top-level directory; all `*/src` subdirs are added as source paths |
| `--class` | yes | Fully qualified class name |
| `--method` | yes | Method name (first match by name) |
| `--output` | no | Write JSON to file; default stdout |

## Architecture

`SrcCfgCommand` is a standalone picocli `@Command` with its own `main()`. It does **not**
extend `BaseCommand` and is **not** a subcommand of the existing `bytecode` CLI (which
requires a classpath positional arg that is irrelevant here). It lives in the
`bytecode-cli` module and shares its jar and dependencies.

`SourceCfgAdapter` is a pure static adapter class that takes Spoon's `ControlFlowGraph`
and the target class/method names and returns an xtrace-compatible `Map<String, Object>`.

## Processing

1. Scan `--source-root` for all immediate child directories containing a `src/` subdirectory.
   Add each `<module>/src` as a source path to a Spoon `Launcher`.
2. Call `launcher.buildModel()`.
3. Resolve the target `CtClass` by FQCN, then find the first `CtMethod` matching `--method`.
4. Run `new ControlFlowBuilder().build(method)` → `ControlFlowGraph`.
5. Adapt to xtrace format (see Output Format).
6. Write `{trace: ..., refIndex: {}}` JSON.

## Output Format

```json
{
  "trace": {
    "class": "com.example.app.OrderAction",
    "method": "processOrder",
    "methodSignature": "com.example.app.OrderAction.processOrder()",
    "blocks": [
      { "id": "B0", "stmts": [{ "line": 3720 }, { "line": 3721 }] },
      { "id": "B1", "stmts": [{ "line": 3722 }] }
    ],
    "edges": [
      { "fromBlock": "B0", "toBlock": "B1" },
      { "fromBlock": "B1", "toBlock": "B2", "label": "T" },
      { "fromBlock": "B1", "toBlock": "B3", "label": "F" }
    ],
    "traps": [],
    "children": []
  },
  "refIndex": {}
}
```

Block IDs are `B0`, `B1`, ... in traversal order. Each stmt carries its 1-indexed source
line number. `label` on edges is `"T"` or `"F"` for conditional branches; absent for
unconditional edges.

Spoon's `ControlFlowGraph` uses `BranchKind` values:
- `STATEMENT_S` → unconditional edge (no label)
- `WAS_TRUE` → `"T"`
- `WAS_FALSE` → `"F"`

Nodes in Spoon's CFG are `CtCfgStatement`. Each node's statements are extracted via
`getStatements()`. Each `CtStatement` exposes its line via `getPosition().getLine()`.
Synthetic entry/exit nodes (no statements) are skipped.

## Visualisation Pipeline

```bash
scripts/src-cfg.sh \
  --source-root ~/code/my-project \
  --class com.example.app.OrderAction \
  --method processOrder \
  --output /tmp/src-cfg.json

uv --directory ~/code/java-bytecode-tools/python run ftrace-semantic \
  --input /tmp/src-cfg.json --output /tmp/src-cfg-semantic.json

uv --directory ~/code/java-bytecode-tools/python run ftrace-semantic-to-dot \
  --input /tmp/src-cfg-semantic.json --output /tmp/src-cfg.svg
```

## Files Changed

- `java/bytecode-cli/pom.xml` — add `spoon-core` and `spoon-control-flow` dependencies
- `java/bytecode-cli/src/main/java/tools/bytecode/cli/SrcCfgCommand.java` — new standalone command
- `java/bytecode-cli/src/main/java/tools/bytecode/cfg/SourceCfgAdapter.java` — Spoon CFG → xtrace adapter
- `scripts/src-cfg.sh` — launch script (same classpath as `bytecode.sh`)

## Success Criteria

- `src-cfg.sh` runs without errors on a real multi-module Maven codebase
- Output JSON has non-empty `blocks` and `edges`
- `ftrace-semantic-to-dot` produces a renderable SVG
