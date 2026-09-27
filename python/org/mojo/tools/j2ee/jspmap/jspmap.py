"""jspmap CLI — trace JSP EL actions through a call graph; emits flat {nodes, calls, metadata}."""

import argparse
import json
import logging
import os
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from enum import Enum
from collections.abc import Mapping
from pathlib import Path

from org.mojo.tools.calltree import CallSites
from org.mojo.tools.calltree import assert_can_answer
from org.mojo.tools.calltree import build_graph as _calltree_build_graph
from org.mojo.tools.calltree import method_universe
from org.mojo.tools.calltree import seeded_from
from org.mojo.tools.calltree import seeded_to
from org.mojo.tools.node_types import NodeType

log = logging.getLogger(__name__)

_INCLUDE_RE = [
    re.compile(
        r'<jsp:include\s+[^>]*?page=["\']([^"\']+)["\']', re.IGNORECASE | re.DOTALL
    ),
    re.compile(r'<c:import\s+[^>]*?url=["\']([^"\']+)["\']', re.IGNORECASE | re.DOTALL),
    re.compile(
        r'<ui:include\s+[^>]*?src=["\']([^"\']+)["\']', re.IGNORECASE | re.DOTALL
    ),
    re.compile(r"<%@\s*include\s+file=[\"']([^\"']+)[\"']", re.IGNORECASE),
]


def _extract_include_paths(content: str) -> list[str]:
    return [
        m.group(1)
        for pat in _INCLUDE_RE
        for m in pat.finditer(content)
        if "${" not in m.group(1) and "#{" not in m.group(1)
    ]


def _resolve_includes(jsps_root: Path, jsp_rel: str, raw_paths: list[str]) -> list[str]:
    base = (jsps_root / jsp_rel).parent
    resolved = []
    for raw in raw_paths:
        if raw.startswith("http://") or raw.startswith("https://"):
            continue
        candidate = (
            (jsps_root / raw.lstrip("/")).resolve()
            if raw.startswith("/")
            else (base / raw).resolve()
        )
        try:
            rel = str(candidate.relative_to(jsps_root.resolve()))
            if (jsps_root / rel).exists():
                resolved.append(rel)
        except ValueError:
            pass
    return resolved


def _collect_jsp_includes(
    jsps_root: Path, jsp_set: frozenset[str]
) -> dict[str, list[str]]:
    return {
        jsp: [
            rel
            for rel in _resolve_includes(
                jsps_root,
                jsp,
                _extract_include_paths(
                    (jsps_root / jsp).read_text(encoding="utf-8", errors="replace")
                ),
            )
            if rel in jsp_set
        ]
        for jsp in jsp_set
    }


def _collect_jsp_set(jsps_root: Path, start: str) -> frozenset[str]:
    visited: set[str] = {start}
    queue = [start]
    while queue:
        current = queue.pop()
        path = jsps_root / current
        if not path.exists():
            continue
        content = path.read_text(encoding="utf-8", errors="replace")
        for rel in _resolve_includes(
            jsps_root, current, _extract_include_paths(content)
        ):
            if rel not in visited:
                visited.add(rel)
                queue.append(rel)
    return frozenset(visited)


_DEFAULT_EXTENSIONS: list[str] = ["jsp", "jspf", "xhtml"]


def _assert_not_seeded_to(cg_data: Mapping[str, object]) -> None:
    """jspmap walks forward only, from EL-derived entry points it discovers on its own -- it has
    no way to know whether any of them are among a `seededTo` graph's targets. A `seededTo`
    graph holds path edges only, to targets jspmap never asked for, so refuse it outright rather
    than relying on `assert_can_answer` to catch it only when an entry point happens to resolve
    to a direct action method.
    """
    targets = seeded_to(cg_data)
    if not targets:
        return
    raise ValueError(
        "jspmap needs a whole-program or forward-seeded call graph; this one is "
        "backward-sliced (seededTo) to\n  "
        + "\n  ".join(targets)
        + "\nRe-run buildcg for a forward-capable graph."
    )


def _assert_resolvable_on_seeded(
    cg_data: Mapping[str, object],
    file_path: str,
    expr: str,
    declaring_class: str,
    method_name: str,
) -> None:
    """`_graft_terminal` found no Soot signature for `declaring_class.method_name`.

    On a whole-program graph that is a real absence -- a typo, or the bean genuinely has no such
    member -- and jspmap has always silently omitted the edge for it. On a ROOT-SEEDED graph the
    absence is ambiguous: `method_universe` only ever finds signatures that are KEYS in
    `call_graph`, and a rooted graph's keys are exactly its seed root's reachable set -- so
    "genuinely absent" and "never reached by the seed" produce the identical empty result. Refuse
    rather than silently guess, the same rule assert_can_answer applies when a candidate sig IS
    found but is not in `seededFrom`.
    """
    roots = seeded_from(cg_data)
    if not roots:
        return
    raise ValueError(
        f"jspmap could not resolve '{declaring_class}.{method_name}' (bound from {file_path}, "
        f"expression {expr}) against this call graph.\nThis call graph is root-seeded from\n  "
        + "\n  ".join(roots)
        + "\nIt may not include this entry point. Re-run buildcg with --from for that root, "
        "or without --from for a whole-program graph."
    )


def _assert_any_bean_is_readable(
    bean_count: int, beans_unreadable: int, classpath: str, on_unresolved: str
) -> None:
    """No bean readable at all is a broken --classpath, not a finding about the application.

    A bean whose supertype is absent is NOT counted here: it did not load, but its own class file
    was read and its declared members resolve. Only a bean with no readable class file counts.

    Nothing downstream can tell the difference: every expression becomes `unknown_bean`, which is
    non-fatal, so the run exits 0 with JSP and EL nodes, no method edges, and output a renderer
    draws as a plausible diagram. This is the only place that number is read.
    """
    if bean_count == 0 or beans_unreadable < bean_count:
        return
    message = (
        f"not one of the {bean_count} registered bean classes could be read from\n  {classpath}\n"
        "Every EL expression will resolve to nothing, which is indistinguishable from an "
        "application whose EL genuinely binds nothing. This is almost always a --classpath that "
        "does not contain the application."
    )
    if on_unresolved == _ON_UNRESOLVED_ERROR:
        raise ValueError(message)
    log.warning("%s", message)


def _jsp_node_key(jsp: str) -> str:
    return f"jsp:/{jsp}"


def _el_node_key(jsp: str, el: str) -> str:
    return f"el:/{jsp}#{el}"


def _make_jsp_node(jsp: str) -> dict:
    key = _jsp_node_key(jsp)
    return {
        "node_type": NodeType.JSP.value,
        "class": f"/{jsp}",
        "method": "",
        "methodSignature": key,
    }


def _make_el_node(jsp: str, el: str) -> dict:
    key = _el_node_key(jsp, el)
    return {
        "node_type": NodeType.EL_EXPRESSION.value,
        "class": f"/{jsp}",
        "method": el,
        "methodSignature": key,
        "expression": el,
    }


def _jbt_home() -> str:
    home = os.environ.get("JBT_HOME")
    if not home:
        raise RuntimeError("JBT_HOME not set")
    return home


def _run_elprecompute(
    classpath: str, jsps_root: Path, beans_path: Path, extensions: list[str]
) -> dict:
    """Invoke ElPrecompute as a subprocess. Returns the parsed JSON output."""
    jbt_home = _jbt_home()
    bytecode_sh = str(Path(jbt_home) / "scripts" / "bytecode.sh")
    with tempfile.NamedTemporaryFile(suffix=".json", delete=False) as f:
        out_path = f.name
    try:
        subprocess.run(
            [
                bytecode_sh,
                classpath,
                "el-precompute",
                "--app-classpath",
                classpath,
                "--bean-registry",
                str(beans_path),
                "--jsps",
                str(jsps_root),
                "--extensions",
                ",".join(extensions),
                "--output",
                out_path,
            ],
            check=True,
            capture_output=True,
            env={**os.environ, "BYTECODE_JAVA_OPTS": "-Xss4m -Xmx4g"},
        )
        return json.loads(Path(out_path).read_text())
    except subprocess.CalledProcessError as e:
        sys.stderr.write(e.stderr.decode(errors="replace"))
        raise
    finally:
        Path(out_path).unlink(missing_ok=True)


class UnresolvedReason(Enum):
    """Why an EL binding produced no edge. Mirrors bytecode-el's UnresolvedReason, plus the one
    cause that is jspmap's own: the expression resolved but the call graph has no such signature.
    """

    UNKNOWN_BEAN = "unknown_bean"
    NO_SUCH_MEMBER = "no_such_member"
    PARSE_ERROR = "parse_error"
    NOT_A_VALUE_EXPRESSION = "not_a_value_expression"
    UNRESOLVABLE_INDEX = "unresolvable_index"
    NO_MEMBER_REFERENCED = "no_member_referenced"
    UNRESOLVABLE_CLASS = "unresolvable_class"
    IMPLICIT_PROPERTY = "implicit_property"
    METHOD_WITH_ARGUMENTS = "method_with_arguments"
    NOT_IN_CALL_GRAPH = "not_in_call_graph"
    NOT_SEEDED_FOR_TRAVERSAL = "not_seeded_for_traversal"

    @classmethod
    def of(cls, code: str) -> "UnresolvedReason":
        known = _BY_CODE.get(code, cls.NOT_A_VALUE_EXPRESSION)
        if code not in _BY_CODE:
            log.warning(
                "unrecognised unresolved_reason %r from ElPrecompute; treating it as %s. "
                "The two sides' reason vocabularies have drifted.",
                code,
                known.value,
            )
        return known


_BY_CODE = {r.value: r for r in UnresolvedReason}

# Only a missing member is worth aborting for: it means a stale registry or a typo in the JSP,
# which a person can act on. Every other cause is something real JSPs contain and no registry can
# fix -- dataTable var aliases above all -- so making them fatal would abort every real run.
_FATAL_REASONS = frozenset({UnresolvedReason.NO_SUCH_MEMBER})

_ON_UNRESOLVED_ERROR = "error"
_ON_UNRESOLVED_SKIP = "skip"
_KIND_ACTION = "action"
_KIND_AMBIGUOUS = "ambiguous"

_STEP_CONDITIONAL = "conditional"
_KIND_CONDITIONAL = "conditional"
_KIND_UNRESOLVED = "unresolved"


def _branch_terminals(chain: list[dict]) -> tuple[tuple[str, str, str], ...]:
    return tuple(
        (
            branch["kind"],
            branch["terminal"]["declaring_class"],
            branch["terminal"]["method_name"],
        )
        for step in chain
        if step.get("step", "") == _STEP_CONDITIONAL
        for branch in (step["true_branch"], step["false_branch"])
        if branch.get("terminal", {})
    )


def _branch_failures(chain: list[dict]) -> tuple[tuple[str, str], ...]:
    """(reason_code, detail) for each ternary branch that could not be walked.

    Java classifies every branch and says why one failed. Dropping that made a fatal cause inside a
    ternary silently non-fatal, and left `checked` counting occurrences the breakdown never
    accounted for.
    """
    return tuple(
        (branch.get("unresolved_reason", ""), branch.get("reason", ""))
        for step in chain
        if step.get("step", "") == _STEP_CONDITIONAL
        for branch in (step["true_branch"], step["false_branch"])
        if not branch.get("terminal", {})
    )


def _terminals(resolution: dict) -> tuple[tuple[str, str, str], ...]:
    """(kind, declaring_class, method_name) per binding, exactly as ElPrecompute classified it.

    A conditional yields one entry per branch that resolved. Nothing is re-derived here: the kind
    and the method name are read from the data, because the rule that produces them lives in
    ELMethodResolver and a second copy of it drifted from the first.
    """
    kind = resolution.get("kind", "")
    if kind == _KIND_CONDITIONAL:
        return _branch_terminals(resolution.get("chain", []))
    terminal = resolution.get("terminal", {})
    if not terminal:
        return ()
    return ((kind, terminal["declaring_class"], terminal["method_name"]),)


@dataclass(frozen=True)
class GraftContext:
    """Everything the grafting pass reads and never writes.

    The accumulators -- nodes, calls, visited, unresolved -- stay separate arguments, because they
    are the imperative shell and bundling them here would hide that they get mutated.
    """

    call_graph: dict
    methods: frozenset
    callsites: CallSites
    method_lines: dict
    cg_data: Mapping
    pattern: re.Pattern
    on_unresolved: str


def _graft_terminal(
    el_key: str,
    kind: str,
    declaring_class: str,
    method_name: str,
    ctx: GraftContext,
    nodes: dict,
    calls: list,
    visited: set,
    unresolved_exprs: list,
    file_path: str,
    expr: str,
) -> None:
    prefix = f"<{declaring_class}:"
    # An EL binding always invokes the no-arg member. Matching " name(" as a substring also
    # matched every overload, grafting edges -- and, for an action, whole traversals -- that the
    # expression never reaches.
    suffix = f" {method_name}()>"
    matching = sorted(
        sig for sig in ctx.methods if sig.startswith(prefix) and sig.endswith(suffix)
    )

    if not matching:
        msg = f"could not resolve '{declaring_class}.{method_name}' against this call graph"
        if ctx.on_unresolved == _ON_UNRESOLVED_ERROR:
            _assert_resolvable_on_seeded(
                ctx.cg_data, file_path, expr, declaring_class, method_name
            )
        unresolved_exprs.append(
            {
                "file": file_path,
                "expression": expr,
                "reason_code": UnresolvedReason.NOT_IN_CALL_GRAPH.value,
                "reason": msg,
            }
        )
        return

    for sig in matching:
        if sig not in nodes:
            nodes[sig] = {
                "node_type": NodeType.JAVA_METHOD.value,
                "class": declaring_class,
                "method": method_name,
                "methodSignature": sig,
            }
        calls.append(
            {"from": el_key, "to": sig, "edge_info": {"edge_type": "method_call"}}
        )

        if kind == _KIND_AMBIGUOUS:
            log.warning(
                "ambiguous EL binding %s in %s: %s.%s is neither void nor a getter, "
                "grafting it as both an action and a value",
                expr,
                file_path,
                declaring_class,
                method_name,
            )
        if kind in (_KIND_ACTION, _KIND_AMBIGUOUS) and sig not in visited:
            # Traversing from a signature a root-seeded graph was not seeded from returns silently
            # truncated callees, which is what assert_can_answer exists to refuse. Under `skip` the
            # caller asked not to abort -- so withhold the walk and say so, rather than suppressing
            # the guard and emitting a partial tree that reads as complete.
            roots = seeded_from(ctx.cg_data)
            if roots and sig not in roots:
                if ctx.on_unresolved == _ON_UNRESOLVED_ERROR:
                    assert_can_answer(ctx.cg_data, sig)
                _record_unresolved(
                    UnresolvedReason.NOT_SEEDED_FOR_TRAVERSAL,
                    f"{sig} is not among this graph's seed roots, so its callees would be "
                    "truncated; the leaf edge is kept and the forward walk withheld",
                    file_path,
                    expr,
                    ctx,
                    unresolved_exprs,
                )
                continue
            assert_can_answer(ctx.cg_data, sig)
            _calltree_build_graph(
                sig,
                ctx.call_graph,
                ctx.pattern,
                set(),
                visited,
                nodes,
                calls,
                ctx.callsites,
                ctx.method_lines,
                "",
                0,
                {"visited": 0, "max_depth": 0},
            )


def _record_unresolved(
    reason_code: UnresolvedReason,
    detail: str,
    file_path: str,
    expr: str,
    ctx: GraftContext,
    unresolved_exprs: list,
) -> None:
    """Abort or record, per the fatality table. The single place that decision is made."""
    if ctx.on_unresolved == _ON_UNRESOLVED_ERROR and reason_code in _FATAL_REASONS:
        raise ValueError(
            f"could not resolve '{expr}' in {file_path} [{reason_code.value}]: {detail}"
        )
    unresolved_exprs.append(
        {
            "file": file_path,
            "expression": expr,
            "reason_code": reason_code.value,
            "reason": detail,
        }
    )


def _graft_occurrence(
    occ: dict,
    resolutions: dict,
    ctx: GraftContext,
    nodes: dict,
    calls: list,
    visited: set,
    unresolved_exprs: list,
) -> None:
    file_path = occ["file"]
    expr = occ["expression"]
    resolution = resolutions.get(
        expr, {"kind": "unresolved", "reason": "not in resolutions"}
    )
    kind = resolution.get("kind", "unresolved")
    chain = resolution.get("chain", [])

    jsp_key = _jsp_node_key(file_path)
    nodes[jsp_key] = _make_jsp_node(file_path)

    el_key = _el_node_key(file_path, expr)
    nodes[el_key] = {
        **_make_el_node(file_path, expr),
        "kind": kind,
        "chain": chain,
    }
    calls.append({"from": jsp_key, "to": el_key, "edge_info": {"edge_type": "el_call"}})

    if kind == _KIND_UNRESOLVED:
        _record_unresolved(
            UnresolvedReason.of(resolution.get("unresolved_reason", "")),
            resolution.get("reason", ""),
            file_path,
            expr,
            ctx,
            unresolved_exprs,
        )
        return

    # A branch that failed to walk goes through the same rule as a whole expression would, so a
    # fatal cause is not quietly survivable just because it sits inside a ternary.
    if kind == _KIND_CONDITIONAL:
        for code, detail in _branch_failures(chain):
            _record_unresolved(
                UnresolvedReason.of(code),
                detail,
                file_path,
                expr,
                ctx,
                unresolved_exprs,
            )

    terminals = _terminals(resolution)
    for terminal_kind, declaring_class, method_name in terminals:
        _graft_terminal(
            el_key,
            terminal_kind,
            declaring_class,
            method_name,
            ctx,
            nodes,
            calls,
            visited,
            unresolved_exprs,
            file_path,
            expr,
        )


def run(
    jsps: Path,
    call_graph_path: Path,
    bean_registry: Path,
    classpath: str,
    pattern: str = ".",
    extensions: tuple[str, ...] = (),
    jsp_filter: str = "",
    recurse: bool = False,
    on_unresolved: str = _ON_UNRESOLVED_ERROR,
    unresolved_output: Path | None = None,
) -> dict:
    """Core pipeline. Returns flat {nodes, calls, metadata} graph.

    `classpath` is required — colon-separated JARs passed to ElPrecompute.

    `on_unresolved` decides what an unresolvable EL expression does. "error" (the default) aborts
    only on the causes a person can act on -- see `_FATAL_REASONS` -- and records the rest; "skip"
    records everything. Either way every unresolved expression is listed under
    `metadata["unresolved_expressions"]` with its `reason_code`.

    `unresolved_output`, when given, is a path to write the EL expressions that were unresolved.
    """
    if on_unresolved not in (_ON_UNRESOLVED_ERROR, _ON_UNRESOLVED_SKIP):
        raise ValueError(
            f"on_unresolved must be 'error' or 'skip', got {on_unresolved!r}"
        )

    pat = re.compile(pattern)
    log.info("jspmap starting: jsps=%s", jsps)

    log.info("Loading call graph from %s...", call_graph_path)
    cg_data: dict = json.loads(Path(call_graph_path).read_text())
    _assert_not_seeded_to(cg_data)
    call_graph: dict[str, list[str]] = cg_data.get("callees", cg_data)
    callsites: CallSites = cg_data.get("callsites", {})
    method_lines: dict[str, dict] = cg_data.get("methodLines", {})
    methods = method_universe(cg_data)
    log.info(
        "Call graph loaded: %d callers, %d methods in all",
        len(call_graph),
        len(methods),
    )

    log.info("Running ElPrecompute via Java...")
    el_data = _run_elprecompute(
        classpath, jsps, bean_registry, list(extensions) or _DEFAULT_EXTENSIONS
    )
    resolutions = el_data.get("resolutions", {})
    occurrences = el_data.get("occurrences", [])
    log.info(
        "ElPrecompute: %d occurrences, %d unique expressions",
        len(occurrences),
        len(resolutions),
    )

    jsp_set: frozenset[str] = frozenset()
    if jsp_filter:
        if recurse:
            jsp_set = _collect_jsp_set(jsps, jsp_filter)
            log.info(
                "jsp_filter=%s recurse=True: JSP set has %d files",
                jsp_filter,
                len(jsp_set),
            )
            occurrences = [o for o in occurrences if o["file"] in jsp_set]
        else:
            occurrences = [o for o in occurrences if o["file"] == jsp_filter]
        log.info("After filter: %d occurrences", len(occurrences))

    metadata: dict = {
        "tool": "jspmap",
        "jsps_root": str(jsps),
        "bean_registry": str(bean_registry),
        "call_graph": str(call_graph_path),
    }
    el_metadata = el_data.get("metadata", {})
    bean_count = el_metadata.get("bean_count", 0)
    beans_unreadable = el_metadata.get("beans_unreadable", 0)
    metadata["bean_count"] = bean_count
    metadata["beans_reflected"] = el_metadata.get("beans_reflected", 0)
    metadata["beans_read_from_class_file"] = el_metadata.get(
        "beans_read_from_class_file", 0
    )
    metadata["beans_unreadable"] = beans_unreadable
    _assert_any_bean_is_readable(bean_count, beans_unreadable, classpath, on_unresolved)
    if jsp_filter:
        metadata["jsp_filter"] = jsp_filter
    if recurse and jsp_set:
        metadata["jsp_set"] = sorted(jsp_set)
        metadata["jsp_includes"] = {
            k: v for k, v in _collect_jsp_includes(jsps, jsp_set).items()
        }

    nodes: dict[str, dict] = {}
    calls: list[dict] = []
    visited: set[str] = set()
    unresolved_exprs: list[dict] = []

    ctx = GraftContext(
        call_graph=call_graph,
        methods=methods,
        callsites=callsites,
        method_lines=method_lines,
        cg_data=cg_data,
        pattern=pat,
        on_unresolved=on_unresolved,
    )

    log.info("Grafting %d occurrences...", len(occurrences))
    for occ in occurrences:
        _graft_occurrence(
            occ, resolutions, ctx, nodes, calls, visited, unresolved_exprs
        )

    # The population sits beside the counts: "0 unresolved" means nothing without it.
    metadata["unresolved_counts"] = {
        **{
            code: sum(1 for u in unresolved_exprs if u["reason_code"] == code)
            for code in sorted({u["reason_code"] for u in unresolved_exprs})
        },
        "checked": len(occurrences),
    }
    if unresolved_exprs:
        metadata["unresolved_expressions"] = unresolved_exprs
        log.warning(
            "%d EL expression(s) were unresolved; listed under metadata.unresolved_expressions",
            len(unresolved_exprs),
        )

    if unresolved_output is not None:
        unresolved_output.parent.mkdir(parents=True, exist_ok=True)
        unresolved_output.write_text(
            json.dumps(
                {
                    "unresolved": unresolved_exprs,
                    "metadata": {
                        "total_occurrences": len(occurrences),
                        "unresolved_count": len(unresolved_exprs),
                    },
                },
                indent=2,
            )
        )
        log.info(
            "%d of %d occurrence(s) unresolved; written to %s",
            len(unresolved_exprs),
            len(occurrences),
            unresolved_output,
        )

    log.info("Done: %d nodes, %d edges", len(nodes), len(calls))
    return {"nodes": nodes, "calls": calls, "metadata": metadata}


def main() -> None:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stderr,
    )
    parser = argparse.ArgumentParser(
        description="Trace JSP EL actions through a call graph; emits flat {nodes, calls, metadata}."
    )
    parser.add_argument(
        "--jsp-dir",
        required=True,
        type=Path,
        dest="jsp_dir",
        help="Root directory of JSP files",
    )
    parser.add_argument(
        "--beans",
        required=True,
        type=Path,
        dest="bean_registry",
        help="UnifiedBeans JSON from merge-beans (or - for stdin)",
    )
    parser.add_argument(
        "--call-graph",
        required=True,
        type=Path,
        dest="call_graph",
        help="Call graph JSON from buildcg",
    )
    parser.add_argument(
        "--classpath",
        required=True,
        metavar="PATH",
        help="Colon-separated JARs for ElPrecompute (same classpath used for buildcg)",
    )
    parser.add_argument(
        "--pattern",
        default=".",
        help="Regex matched against FQCN to scope the Java call graph (default: . = all)",
    )
    parser.add_argument(
        "--extensions",
        default="jsp,jspf,xhtml",
        help="Comma-separated file extensions to scan (default: jsp,jspf,xhtml). Each value is a "
        "regex matched against the whole extension, case-insensitively, so 'jspx?' covers .jsp and "
        ".jspx; a leading dot is ignored. An empty value is refused rather than silently scanning "
        "nothing. A pattern cannot contain a comma, which is the separator.",
    )
    parser.add_argument(
        "--jsp-filter",
        dest="jsp_filter",
        default="",
        help="Restrict analysis to a single JSP (relative path from --jsp-dir root)",
    )
    parser.add_argument(
        "--recurse",
        action="store_true",
        default=False,
        help="Also include JSPs transitively included by --jsp-filter",
    )
    parser.add_argument(
        "--on-unresolved",
        dest="on_unresolved",
        choices=["error", "skip"],
        default="error",
        help="What to do with an EL expression that cannot be resolved: 'error' (default) aborts "
        "only on the causes a person can act on -- a missing member, or a --classpath that loaded "
        "no bean classes at all -- and records the rest; 'skip' records everything and never "
        "aborts. Use 'skip' when sweeping many applications.",
    )
    parser.add_argument(
        "--unresolved-output",
        dest="unresolved_output",
        type=Path,
        help="Write unresolved EL expressions to this file.",
    )
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    args = parser.parse_args()

    exts = tuple(e.strip() for e in args.extensions.split(","))
    try:
        result = run(
            jsps=args.jsp_dir,
            call_graph_path=args.call_graph,
            bean_registry=args.bean_registry,
            classpath=args.classpath,
            pattern=args.pattern,
            extensions=exts,
            jsp_filter=args.jsp_filter,
            recurse=args.recurse,
            on_unresolved=args.on_unresolved,
            unresolved_output=args.unresolved_output,
        )
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        sys.exit(1)

    out_json = json.dumps(result, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote jspmap flat graph to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
