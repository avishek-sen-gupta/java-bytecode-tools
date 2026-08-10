"""Attach what each source construct decided to the invocations that ran it.

Reads constructs from the Java source and outcomes from the trace's branch events. There is no
CFG and no block: a block's identity cannot be named by a trace event, and bridging that gap is
what every heuristic this module used to carry was for. A branch event names a line and a probe
site, and both of those the source can be matched against directly.
"""

import argparse
import json
import logging
import sys
from collections.abc import Iterable
from pathlib import Path

from org.mojo.tools.trace_ast import constructs_of
from org.mojo.tools.trace_decide import decisions_for
from org.mojo.tools.xtrace_source_enrich import (
    DEFAULT_SOURCE_PATTERN,
    discover_source_dirs,
    find_java_file,
)

_log = logging.getLogger(__name__)

# Distinguishes "no argv given, read the command line" from "argv given and empty".
# `argv or None` conflates them, so main([]) parsed the host process's arguments.
NO_ARGS: list[str] = []

NO_BLOCK = ""
NO_PATH = Path("")


def method_key(method: dict) -> tuple[str, str, str]:
    """The (cls, method, desc) identity trace-walk emits for an invocation."""
    return (
        method.get("cls", ""),
        method.get("method", ""),
        method.get("desc", ""),
    )


def method_keys(walk: dict) -> frozenset[tuple[str, str, str]]:
    """Every distinct method identity in the walk, callees included."""
    return frozenset(
        key for root in walk.get("roots", []) for key in _keys_of_invocation(root)
    )


def _keys_of_invocation(inv: dict) -> Iterable[tuple[str, str, str]]:
    yield method_key(inv.get("method", {}))
    for item in inv.get("body", []):
        for callee in item.get("callees", []):
            yield from _keys_of_invocation(callee)


def source_path(cls: str, sources: dict, source_dirs: tuple[Path, ...]) -> Path:
    """Locate the .java file declaring cls, or NO_PATH.

    The class name is tried first because it carries the package: the walk's `sources` map records
    only the bare file name the agent saw, which several packages can share. That map is the
    fallback for a class whose source does not sit on its package path.
    """
    by_package = find_java_file(cls, source_dirs)
    if by_package.name:
        return by_package
    name = sources.get(cls, "")
    if not name:
        return NO_PATH
    return next(
        (p for d in source_dirs for p in sorted(d.rglob(name))),
        NO_PATH,
    )


_PRIMITIVES = {
    "B": "byte",
    "C": "char",
    "D": "double",
    "F": "float",
    "I": "int",
    "J": "long",
    "S": "short",
    "Z": "boolean",
    "V": "void",
}


def descriptor_params(descriptor: str) -> tuple[str, ...]:
    """Simple type names of a JVM descriptor's parameters, in order.

    Simple names, and array depth dropped, so they can be compared with what a source declaration
    says -- `Ljava/lang/String;` and a declared `String` must match.
    """
    inner = descriptor[descriptor.find("(") + 1 : descriptor.rfind(")")]
    names: list[str] = []
    i = 0
    while i < len(inner):
        while i < len(inner) and inner[i] == "[":
            i += 1
        if inner[i] == "L":
            end = inner.index(";", i)
            names.append(inner[i + 1 : end].rsplit("/", 1)[-1])
            i = end + 1
        else:
            names.append(_PRIMITIVES.get(inner[i], inner[i]))
            i += 1
    return tuple(names)


def constructs_for(walk: dict, source_dirs: tuple[Path, ...]) -> dict:
    """Source constructs per method identity in the walk, for identities whose source was found."""
    sources = walk.get("sources", {})
    keys = sorted(method_keys(walk))
    paths = {cls: source_path(cls, sources, source_dirs) for cls, _, _ in keys if cls}
    texts = {cls: path.read_bytes() for cls, path in paths.items() if path.name}
    built = {
        key: constructs_of(texts[key[0]], key[0], key[1], descriptor_params(key[2]))
        for key in keys
        if key[0] in texts
    }
    # Kept even when empty: a branch-free method has nothing to report, which is not the same
    # as its source being unreadable. Dropping it here made every straight-line method report
    # sourceMissing, and the run summary counted them as failures.
    return built


def _project_invocation(inv: dict, constructs: dict) -> dict:
    """Attach a decision per construct, recursing into callees."""
    key = method_key(inv.get("method", {}))
    body = [
        item if item.get("what", "") != "call" else _project_call(item, constructs)
        for item in inv.get("body", [])
    ]
    return {
        **inv,
        "body": body,
        "decisions": decisions_for(constructs.get(key, ()), inv.get("body", [])),
        "sourceMissing": key not in constructs,
    }


def _project_call(item: dict, constructs: dict) -> dict:
    return {
        **item,
        "callees": [
            _project_invocation(c, constructs) for c in item.get("callees", [])
        ],
    }


def project_walk(walk: dict, constructs: dict) -> dict:
    return {
        **walk,
        "roots": [_project_invocation(r, constructs) for r in walk.get("roots", [])],
    }


def _read(path: str) -> str:
    """The named file, or stdin when no path was given, so the stages pipe."""
    return Path(path).read_text() if path else sys.stdin.read()


def main(argv: list[str] = NO_ARGS) -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Attach each source construct's outcome to a trace-walk invocation tree."
    )
    parser.add_argument(
        "--input", default="", help="trace-walk output JSON (reads stdin if omitted)"
    )
    parser.add_argument(
        "--output", default="", help="Write JSON here (stdout if omitted)"
    )
    parser.add_argument(
        "--source-dir",
        action="append",
        dest="source_dirs",
        default=[],
        metavar="DIR",
        help="Root of Java source tree (repeatable for multi-module projects)",
    )
    parser.add_argument(
        "--source-root",
        action="append",
        dest="source_roots",
        default=[],
        metavar="DIR",
        help="Project root to search for source directories (repeatable)",
    )
    parser.add_argument(
        "--source-pattern",
        default=DEFAULT_SOURCE_PATTERN,
        metavar="GLOB",
        help=f"Glob pattern for source root discovery (default: {DEFAULT_SOURCE_PATTERN!r})",
    )
    args = parser.parse_args(sys.argv[1:] if argv is NO_ARGS else argv)

    if not args.source_dirs and not args.source_roots:
        parser.error("at least one of --source-dir or --source-root is required")

    walk = json.loads(_read(args.input))
    discovered = tuple(
        p
        for root in args.source_roots
        for p in discover_source_dirs(Path(root), pattern=args.source_pattern)
    )
    source_dirs = tuple(Path(d) for d in args.source_dirs) + discovered

    constructs = constructs_for(walk, source_dirs)
    projected = project_walk(walk, constructs)

    wanted = len(method_keys(walk))
    _log.info(
        "%d/%d methods have source, %d missing",
        len(constructs),
        wanted,
        wanted - len(constructs),
    )

    payload = json.dumps(projected, indent=2)
    if args.output:
        Path(args.output).write_text(payload)
        _log.info("wrote %s", args.output)
    else:
        print(payload)
