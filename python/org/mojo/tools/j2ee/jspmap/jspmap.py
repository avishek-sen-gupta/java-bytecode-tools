"""jspmap CLI — trace JSP EL actions through a call graph; emits flat {nodes, calls, metadata}."""

import argparse
import json
import logging
import re
import sys
from collections.abc import Mapping
from pathlib import Path

from org.mojo.tools.calltree import CallSites
from org.mojo.tools.calltree import assert_can_answer
from org.mojo.tools.calltree import build_graph as _calltree_build_graph
from org.mojo.tools.calltree import method_universe
from org.mojo.tools.calltree import seeded_from
from org.mojo.tools.calltree import seeded_to
from org.mojo.tools.node_types import NodeType
from org.mojo.tools.j2ee.jspmap.jsp_parser import ELAction, parse_jsps
from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo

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


def _candidate_names(member: str) -> list[str]:
    capitalised = member[0].upper() + member[1:]
    return [member, f"get{capitalised}", f"is{capitalised}"]


def _entry_sigs_for(
    action: ELAction, methods: frozenset[str], fqcn: str
) -> tuple[list[str], list[str]]:
    """Return (direct_sigs, getter_sigs).

    direct_sigs match the member name exactly — these are action methods and
    warrant full calltree traversal.

    getter_sigs match getX / isX conventions — these are property bindings and
    should be recorded as method_call edges without recursive traversal.

    `methods` is the graph's whole method universe, not its caller set. A getter that just
    returns a field calls nothing, so it is not a key in `callees` and matching against those
    keys can never find it — see `calltree.method_universe`. Sorted so the output is stable
    across runs regardless of set iteration order.
    """
    prefix = f"<{fqcn}:"
    names = _candidate_names(action.member)
    direct_pat = f" {names[0]}("
    getter_pats = {f" {names[1]}(", f" {names[2]}("}
    direct_sigs = sorted(
        sig for sig in methods if sig.startswith(prefix) and direct_pat in sig
    )
    getter_sigs = sorted(
        sig
        for sig in methods
        if sig.startswith(prefix) and any(p in sig for p in getter_pats)
    )
    return direct_sigs, getter_sigs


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
    cg_data: Mapping[str, object], action: ELAction, bean: BeanInfo
) -> None:
    """`_entry_sigs_for` found NEITHER a direct action method NOR a getter for this EL binding.

    On a whole-program graph that is a real absence -- a typo, or the bean genuinely has no such
    member -- and jspmap has always silently omitted the edge for it. On a ROOT-SEEDED graph the
    absence is ambiguous: `_entry_sigs_for` only ever finds signatures that are KEYS in
    `call_graph`, and a rooted graph's keys are exactly its seed root's reachable set -- so
    "genuinely absent" and "never reached by the seed" produce the identical empty result. Refuse
    rather than silently guess, the same rule assert_can_answer applies when a candidate sig IS
    found but is not in `seededFrom`.
    """
    roots = seeded_from(cg_data)
    if not roots:
        return
    raise ValueError(
        f"jspmap could not resolve '{bean.fqcn}.{action.member}' (bound from {action.jsp}) "
        "against this call graph.\nThis call graph is root-seeded from\n  "
        + "\n  ".join(roots)
        + "\nIt may not include this entry point. Re-run buildcg with --from for that root, "
        "or without --from for a whole-program graph."
    )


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


def _graft_action(
    action: ELAction,
    bean_map: dict[str, BeanInfo],
    call_graph: dict[str, list[str]],
    methods: frozenset[str],
    callsites: CallSites,
    method_lines: dict[str, dict],
    cg_data: Mapping[str, object],
    pat: re.Pattern,
    nodes: dict[str, dict],
    calls: list[dict],
    visited: set[str],
    unresolved_beans: list[dict],
) -> None:
    bean = bean_map.get(action.bean_name)

    jsp_key = _jsp_node_key(action.jsp)
    nodes[jsp_key] = _make_jsp_node(action.jsp)

    if bean is None:
        # No node, no edge -- and until this list existed, no record either. A great many of
        # these are dataTable `var` aliases, which are not beans and never will be; the rest
        # are beans the registry does not have. Telling those apart is a consumer's job.
        unresolved_beans.append(
            {"jsp": action.jsp, "el": action.el, "bean_name": action.bean_name}
        )
        return
    if not action.member:
        return

    if action.el:
        el_key = _el_node_key(action.jsp, action.el)
        nodes[el_key] = _make_el_node(action.jsp, action.el)
        calls.append(
            {"from": jsp_key, "to": el_key, "edge_info": {"edge_type": "el_call"}}
        )
        source_key = el_key
    else:
        source_key = jsp_key

    direct_sigs, getter_sigs = _entry_sigs_for(action, methods, bean.fqcn)

    if not direct_sigs and not getter_sigs:
        _assert_resolvable_on_seeded(cg_data, action, bean)

    # Getter sigs are property bindings — record the edge but don't traverse the calltree.
    for sig in getter_sigs:
        if sig not in nodes:
            nodes[sig] = {
                "node_type": NodeType.JAVA_METHOD.value,
                "methodSignature": sig,
            }
        calls.append(
            {"from": source_key, "to": sig, "edge_info": {"edge_type": "method_call"}}
        )

    for sig in direct_sigs:
        # jspmap's entry points come from JSP EL expressions, not from --from on the graph
        # itself. A root-seeded graph only holds what its seed root reached: refuse loudly,
        # naming the offending entry point, rather than walking a graph that cannot answer it
        # and returning a well-formed, silently truncated result.
        assert_can_answer(cg_data, sig)
        calls.append(
            {"from": source_key, "to": sig, "edge_info": {"edge_type": "method_call"}}
        )
        _calltree_build_graph(
            sig,
            call_graph,
            pat,
            set(),
            visited,
            nodes,
            calls,
            callsites,
            method_lines,
            "",
            0,
            {"visited": 0, "max_depth": 0},
        )


def _load_bean_registry(registry_path: Path) -> dict[str, BeanInfo]:
    """Load bean registry JSON (from bean-registry CLI or stdin)."""
    if str(registry_path) == "-":
        data = json.load(sys.stdin)
    else:
        data = json.loads(registry_path.read_text())
    return {
        name: BeanInfo(name=name, fqcn=entry["fqcn"], scope=entry["scope"])
        for name, entry in data["beans"].items()
    }


def run(
    jsps: Path,
    call_graph_path: Path,
    bean_registry: Path | None = None,
    pattern: str = ".",
    extensions: list[str] = _DEFAULT_EXTENSIONS,
    jsp_filter: str = "",
    recurse: bool = False,
    on_unresolved: str = "error",
    unresolved_output: Path | None = None,
) -> dict:
    """Core pipeline. Returns flat {nodes, calls, metadata} graph.

    `on_unresolved` decides what an EL binding the call graph cannot account for does: "error"
    aborts the whole run (the default — one unexplained binding usually means the wrong graph
    was passed), "skip" drops that binding alone and lists it under
    `metadata["unresolved_actions"]`. Use "skip" for a sweep over many applications, where
    stopping on the first miss means never seeing the other views at all, and where a per-view
    inventory of what failed is the useful output.

    `unresolved_output`, when given, is a path to write the EL bindings whose *bean* the
    registry does not have. Those never reached `unresolved_actions` -- that inventory is for
    a bean the registry has whose member the call graph cannot account for -- so without this
    file they leave no trace at all.
    """
    if bean_registry is None:
        raise ValueError("--bean-registry is required")
    if on_unresolved not in ("error", "skip"):
        raise ValueError(
            f"on_unresolved must be 'error' or 'skip', got {on_unresolved!r}"
        )

    exts = list(extensions)
    pat = re.compile(pattern)

    log.info("jspmap starting: jsps=%s extensions=%s", jsps, exts)
    el_actions = parse_jsps(jsps, exts)
    log.info("parse_jsps: %d EL actions", len(el_actions))

    jsp_set: frozenset[str] = frozenset()
    if jsp_filter:
        if recurse:
            jsp_set = _collect_jsp_set(jsps, jsp_filter)
            log.info(
                "jsp_filter=%s recurse=True: JSP set has %d files",
                jsp_filter,
                len(jsp_set),
            )
            el_actions = [a for a in el_actions if a.jsp in jsp_set]
        else:
            el_actions = [a for a in el_actions if a.jsp == jsp_filter]
        log.info("After filter: %d EL actions", len(el_actions))

    log.info("Loading bean registry from %s...", bean_registry)
    bean_map = _load_bean_registry(bean_registry)
    log.info("Bean map: %d beans resolved", len(bean_map))

    log.info("Loading call graph from %s...", call_graph_path)
    cg_data: dict = json.loads(call_graph_path.read_text())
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

    metadata: dict = {
        "tool": "jspmap",
        "jsps_root": str(jsps),
        "bean_registry": str(bean_registry),
        "call_graph": str(call_graph_path),
    }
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

    log.info("Grafting %d EL actions...", len(el_actions))
    unresolved: list[dict] = []
    unresolved_beans: list[dict] = []
    for action in el_actions:
        try:
            _graft_action(
                action,
                bean_map,
                call_graph,
                methods,
                callsites,
                method_lines,
                cg_data,
                pat,
                nodes,
                calls,
                visited,
                unresolved_beans,
            )
        except ValueError as e:
            if on_unresolved == "error":
                raise
            # The JSP and EL nodes this action already added stay: an EL node with no outgoing
            # method edge is the truthful record that the view binds something the graph cannot
            # account for, which is what the inventory below is for.
            unresolved.append(
                {
                    "jsp": action.jsp,
                    "el": action.el,
                    "bean": action.bean_name,
                    "member": action.member,
                    "reason": str(e),
                }
            )
    if unresolved:
        metadata["unresolved_actions"] = unresolved
        log.warning(
            "%d of %d EL action(s) did not resolve against this call graph; listed under "
            "metadata.unresolved_actions",
            len(unresolved),
            len(el_actions),
        )
    if unresolved_output is not None:
        unresolved_output.parent.mkdir(parents=True, exist_ok=True)
        unresolved_output.write_text(
            json.dumps(
                {
                    "unresolved": unresolved_beans,
                    "metadata": {
                        "total_el_actions": len(el_actions),
                        "unresolved_count": len(unresolved_beans),
                    },
                },
                indent=2,
            )
        )
        log.info(
            "%d of %d EL action(s) rooted at a bean the registry does not have; written to %s",
            len(unresolved_beans),
            len(el_actions),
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
        "--pattern",
        default=".",
        help="Regex matched against FQCN to scope the Java call graph (default: . = all)",
    )
    parser.add_argument(
        "--extensions",
        default="jsp,jspf,xhtml",
        help="Comma-separated file extensions (default: jsp,jspf,xhtml)",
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
        help="What to do with an EL binding the call graph cannot account for: 'error' aborts "
        "the run (default), 'skip' drops that binding and lists it under "
        "metadata.unresolved_actions. Use 'skip' when sweeping many applications.",
    )
    parser.add_argument(
        "--unresolved-output",
        dest="unresolved_output",
        type=Path,
        help="Write the EL bindings whose bean is absent from the registry to this file. "
        "Those are dropped silently otherwise, and are a different bucket from "
        "metadata.unresolved_actions.",
    )
    parser.add_argument("--output", type=Path, help="Output file (default: stdout)")
    args = parser.parse_args()

    exts = [e.strip() for e in args.extensions.split(",")]
    try:
        result = run(
            jsps=args.jsp_dir,
            call_graph_path=args.call_graph,
            bean_registry=args.bean_registry,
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
