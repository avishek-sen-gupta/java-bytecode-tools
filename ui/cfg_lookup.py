"""Source-file discovery, call-graph indexing, and subprocess wrappers."""

import json
import subprocess
from itertools import groupby as _groupby
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

from org.mojo.tools.calltree import seeded_from
from org.mojo.tools.calltree import seeded_to
from org.mojo.tools.java_src_cfg import find_method_overload_lines as _overload_lines

_JAVA_LANGUAGE = Language(tsjava.language())

_REPO_ROOT = Path(__file__).parent.parent
_BYTECODE_CMD = str(_REPO_ROOT / "scripts" / "bytecode.sh")


def parse_sig(sig: str) -> tuple[str, str]:
    """'<com.example.Foo: void bar(X, Y)>' → ('com.example.Foo', 'bar')"""
    inner = sig.strip("<>")
    cls, rest = inner.split(": ", 1)
    method_name = rest.split("(")[0].split()[-1]
    return cls, method_name


def _validate_shape(sites: object, callee_sig: str) -> list[dict]:
    """A callsites value is a LIST of {stmtId, line} objects, one per invoke statement.

    A pre-schema callgraph.json has bare ints here. Say so, the way the Java side does, rather
    than dying with `TypeError: 'int' object is not subscriptable` twenty frames down.
    """
    if not isinstance(sites, list) or (sites and not isinstance(sites[0], dict)):
        raise ValueError(
            f"callgraph.json predates the per-call-site schema (callsites must map each callee "
            f"to a LIST of {{stmtId, line}} objects, one per invoke statement; got {sites!r} for "
            f"{callee_sig}). Run buildcg again to rebuild it."
        )
    return sites


def _assert_whole_program(data: dict) -> None:
    """cfg-ui is inherently a whole-program browser: any class, any method, any drilldown link.
    A root-seeded call graph only holds what its seed root reached -- every method outside that
    reachable set would render with zero call candidates and zero drilldown links, silently.
    Refuse outright, the way _validate_shape refuses a pre-schema file above.

    A `seededTo` backward slice is refused for the same reason: it holds path edges only, to
    targets cfg-ui knows nothing about, not a method's full callee set.
    """
    targets = seeded_to(data)
    if targets:
        raise ValueError(
            "cfg-ui needs a whole-program call graph; this one is backward-sliced (seededTo) "
            "to " + ", ".join(targets) + ". Re-run buildcg for a forward-capable graph."
        )
    roots = seeded_from(data)
    if not roots:
        return
    raise ValueError(
        "cfg-ui needs a whole-program call graph; this one is root-seeded from "
        + ", ".join(roots)
        + ". Re-run buildcg without --from."
    )


def load_callgraph_index(path: Path) -> dict[tuple[str, str, int], list[tuple[str, str]]]:
    """Build (caller_class, caller_method, line) → [(callee_class, callee_method)] index.

    `callsites` values are lists of {stmtId, line} call-site objects -- one per invoke statement,
    so two invokes of the same callee on one line are two distinct entries here too.

    `line` and `stmtId` are independent and either may be ABSENT (an absent field is an absent
    key, never a 0/"" sentinel). This index is keyed BY LINE, so a call site with no line has
    nothing to be indexed by and is skipped -- filing it under line 0 would put 1,142 entries
    (on jdtcore) at a line number that does not exist. A call site with no stmtId is unreachable
    but may still carry a real line, and is indexed normally.
    """
    data = json.loads(path.read_text())
    _assert_whole_program(data)
    callsites = data.get("callsites", {})
    pairs = sorted(
        [
            ((caller_cls, caller_method, site["line"]), parse_sig(callee_sig))
            for caller_sig, callee_lines in callsites.items()
            for callee_sig, sites in callee_lines.items()
            for site in _validate_shape(sites, callee_sig)
            if "line" in site
            for caller_cls, caller_method in (parse_sig(caller_sig),)
        ],
        key=lambda p: p[0],
    )
    return {
        key: [callee for _, callee in group]
        for key, group in _groupby(pairs, key=lambda p: p[0])
    }


def cg_by_line(callgraph_index: dict, cls: str, method: str) -> dict[int, list[tuple[str, str]]]:
    """Extract call graph entries for a specific class+method, keyed by line."""
    return {
        line: candidates
        for (c, m, line), candidates in callgraph_index.items()
        if c == cls and m == method
    }


def find_source_file(source_root: Path, cls: str) -> Path:
    # A nested class (com.example.Outer$Inner) lives in its TOP-LEVEL class's file
    # (Outer.java), not Outer$Inner.java. Strip at the first `$`.
    top_level = cls.split("$", 1)[0]
    suffix = top_level.replace(".", "/") + ".java"
    matches = [p for p in source_root.rglob("*.java") if p.as_posix().endswith(suffix)]
    if not matches:
        raise FileNotFoundError(f"Source not found for class: {cls}")
    return matches[0]


def find_concrete_implementations(
    callgraph_index: dict, method: str
) -> list[tuple[str, str]]:
    """Find classes that implement the given method name.

    Searches caller keys first (concrete method bodies) then callee entries
    (dispatch targets).  Caller keys are the primary source: a class appears
    as a caller key only when its method body was analysed.
    """
    seen: set[tuple[str, str]] = set()
    results: list[tuple[str, str]] = []

    def _add(c: str, m: str) -> None:
        if (c, m) not in seen:
            seen.add((c, m))
            results.append((c, m))

    for caller_cls, caller_meth, _line in callgraph_index:
        if caller_meth == method:
            _add(caller_cls, caller_meth)

    for callees in callgraph_index.values():
        for callee_cls, callee_meth in callees:
            if callee_meth == method:
                _add(callee_cls, callee_meth)

    return results


def find_overload_lines(source_file: Path, cls: str, method: str) -> list[int]:
    """Return sorted declaration start lines for all overloads of method in source_file."""
    source = source_file.read_bytes()
    tree = Parser(_JAVA_LANGUAGE).parse(source)
    return _overload_lines(tree.root_node, method, cls)


def run_java_src_cfg(source_file: Path, cls: str, method: str, line: int = 0) -> dict:
    cmd = ["java-src-cfg", "--source-file", str(source_file), "--class", cls, "--method", method]
    if line:
        cmd += ["--line", str(line)]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True)
    except FileNotFoundError:
        raise RuntimeError("java-src-cfg not found — is bytecode-tools installed in this venv?")
    if result.returncode != 0:
        stderr_lines = [line for line in result.stderr.strip().splitlines() if line]
        detail = f": {stderr_lines[-1]}" if stderr_lines else ""
        raise RuntimeError(f"java-src-cfg failed for {cls}.{method}{detail}")
    return json.loads(result.stdout)


def run_symbol_types(source_root: Path, cls: str, jars: list[Path]) -> dict:
    jar_args = [arg for jar in jars for arg in ("--jar", str(jar))]
    try:
        result = subprocess.run(
            [_BYTECODE_CMD, "symbol-types", "--source-root", str(source_root), "--class", cls] + jar_args,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return {"class": cls, "methods": []}
    if result.returncode != 0:
        return {"class": cls, "methods": []}
    return json.loads(result.stdout)


def extract_calls(symbols: dict, method: str) -> list[dict]:
    return next(
        (m.get("calls", []) for m in symbols.get("methods", []) if m.get("method", "") == method),
        [],
    )


