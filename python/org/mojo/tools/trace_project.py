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
from collections.abc import Iterable, Iterator
from functools import lru_cache
from pathlib import Path

from org.mojo.tools.trace_ast import constructs_of
from org.mojo.tools.trace_decide import decisions_for
from org.mojo.tools.trace_stream import NodeKind, is_node, read_records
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


@lru_cache(maxsize=None)
def constructs_for_method(
    key: tuple[str, str, str], file: str, source_dirs: tuple[Path, ...]
) -> tuple[bool, tuple]:
    """This method's source constructs, and whether its source was readable at all.

    The two are returned together because emptiness does not distinguish them: a branch-free method
    has no constructs and is not missing, and collapsing the two made every straight-line method
    report sourceMissing.
    """
    cls, name, desc = key
    path = source_path(cls, {cls: file}, source_dirs)
    if not path.name:
        return (False, ())
    return (True, constructs_of(path.read_bytes(), cls, name, descriptor_params(desc)))


def project_node(node: dict, source_dirs: tuple[Path, ...]) -> dict:
    found, constructs = constructs_for_method(
        method_key(node.get("method", {})), node.get("file", ""), source_dirs
    )
    return {
        **node,
        "decisions": decisions_for(constructs, node.get("body", [])),
        "sourceMissing": not found,
    }


def project_lines(lines: Iterable[str], source_dirs: tuple[Path, ...]) -> Iterator[str]:
    for record in read_records(lines):
        if is_node(record) and record["n"] == NodeKind.INVOCATION.value:
            yield json.dumps(project_node(record, source_dirs))
        else:
            yield json.dumps(record)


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


def main(argv: list[str] = NO_ARGS) -> None:
    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Attach each source construct's outcome to a trace-walk invocation graph."
    )
    parser.add_argument(
        "--input", default="", help="trace-walk output lines (reads stdin if omitted)"
    )
    parser.add_argument(
        "--output", default="", help="Write lines here (stdout if omitted)"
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

    discovered = tuple(
        p
        for root in args.source_roots
        for p in discover_source_dirs(Path(root), pattern=args.source_pattern)
    )
    source_dirs = tuple(Path(d) for d in args.source_dirs) + discovered

    lines = Path(args.input).open() if args.input else sys.stdin
    out = Path(args.output).open("w") if args.output else sys.stdout

    projected = 0
    missing = 0
    for line in project_lines(lines, source_dirs):
        out.write(line + "\n")
        record = json.loads(line)
        if is_node(record) and record["n"] == NodeKind.INVOCATION.value:
            projected += 1
            if record.get("sourceMissing", False):
                missing += 1

    out.flush()
    _log.info("%d missing / %d projected", missing, projected)
