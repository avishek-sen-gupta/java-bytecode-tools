"""xtrace-source-enrich: enriches semantic graph nodes with Java source text.

Reads a FlatSemanticGraph JSON, lazily parses each referenced .java file using
Tree-sitter, and adds a 'source' field to every node containing the collapsed
single-line text of the Java statement that starts at that node's source line.
"""

import argparse
import json
import logging
import sys
from pathlib import Path
from typing import cast

from tree_sitter import Parser

from org.mojo.tools.ast_extract import JAVA_LANGUAGE
from org.mojo.tools.xtrace_types import FlatSemanticGraph, SemanticNode

_log = logging.getLogger(__name__)

PARSER = Parser(JAVA_LANGUAGE)

# Tree-sitter node types that represent Java statements
_STATEMENT_TYPES: frozenset[str] = frozenset(
    {
        "expression_statement",
        "local_variable_declaration",
        "return_statement",
        "if_statement",
        "for_statement",
        "enhanced_for_statement",
        "while_statement",
        "do_statement",
        "switch_statement",
        "switch_expression",
        "try_statement",
        "try_with_resources_statement",
        "throw_statement",
        "break_statement",
        "continue_statement",
        "yield_statement",
        "assert_statement",
        "synchronized_statement",
        "labeled_statement",
    }
)


_DEFAULT_SOURCE_PATTERN = "src/main/java"


def discover_source_dirs(
    root: Path, pattern: str = _DEFAULT_SOURCE_PATTERN
) -> tuple[Path, ...]:
    """Return all directories matching pattern under root, excluding target/ trees."""
    return tuple(
        p for p in root.rglob(pattern) if p.is_dir() and "target" not in p.parts
    )


def find_java_file(class_name: str, source_dirs: tuple[Path, ...]) -> Path:
    """Return path to the .java file for class_name, or Path('') if not found.

    Searches each source_dir in order for com/example/Foo.java.
    """
    rel = Path(class_name.replace(".", "/") + ".java")
    return next((d / rel for d in source_dirs if (d / rel).exists()), Path(""))


def find_statement_at_line(root_node, source_bytes: bytes, line: int) -> str:
    """Return collapsed single-line source text of the statement starting at `line`.

    `line` is 1-indexed. Uses pre-order traversal to find the outermost
    statement-type node whose start row matches. Returns "" if not found.
    """
    node = next(_statements_at(root_node, line - 1), None)
    if node is None:
        return ""
    text = source_bytes[node.start_byte : node.end_byte].decode(
        "utf-8", errors="replace"
    )
    collapsed = " ".join(text.split())
    return collapsed[:120] + "…" if len(collapsed) > 120 else collapsed


def _statements_at(node, target_row: int):
    """Generator: yield statement-type nodes whose start row == target_row (pre-order)."""
    if node.start_point[0] == target_row and node.type in _STATEMENT_TYPES:
        yield node
        return
    for child in node.children:
        if child.start_point[0] > target_row:
            break
        if child.end_point[0] < target_row:
            continue
        yield from _statements_at(child, target_row)


_BRANCH_SOURCE_LIMIT = 60


def _load_jimple_index(db_path: Path) -> dict[str, str]:
    """Load all stmt_id -> jimple mappings from DuckDB into memory."""
    import duckdb

    con = duckdb.connect(str(db_path), read_only=True)
    rows = con.execute("SELECT stmt_id, jimple FROM statement").fetchall()
    con.close()
    return {stmt_id: jimple for stmt_id, jimple in rows}


def enrich_graph(
    graph: FlatSemanticGraph,
    source_dirs: tuple[Path, ...],
    db_path: Path | None = None,
) -> FlatSemanticGraph:
    """Add 'source' (and optionally 'jimple') fields to each node.

    Parses each .java file at most once. If db_path is provided, looks up
    Jimple text for BRANCH nodes that carry a stmtId.
    """
    file_cache: dict[str, tuple] = {}
    not_found_classes: set[str] = set()
    enriched_count = 0
    no_stmt_count = 0
    jimple_index: dict[str, str] = _load_jimple_index(db_path) if db_path else {}

    def _enriched(node: SemanticNode) -> SemanticNode:
        nonlocal enriched_count, no_stmt_count
        result: SemanticNode = node
        class_name = node.get("className", "")
        lines = node.get("lines", [])
        is_branch = str(node.get("kind", "")).lower() == "branch"

        # Jimple lookup for branch nodes
        if is_branch and jimple_index:
            stmt_id = node.get("stmtId", "")
            jimple = jimple_index.get(stmt_id, "")
            if jimple:
                result = cast(SemanticNode, {**result, "jimple": jimple})

        # Existing source field already set (e.g. pre-enriched) — truncate for branch
        existing_source = node.get("source", "")
        if existing_source and is_branch:
            truncated = (
                existing_source[:_BRANCH_SOURCE_LIMIT] + "…"
                if len(existing_source) > _BRANCH_SOURCE_LIMIT
                else existing_source
            )
            return {**result, "source": truncated}

        if not class_name or not lines:
            return result
        if class_name not in file_cache and class_name not in not_found_classes:
            path = find_java_file(class_name, source_dirs)
            if not path.name:
                not_found_classes.add(class_name)
                _log.debug("[not-found] %s", class_name)
            else:
                src = path.read_bytes()
                tree = PARSER.parse(src)
                file_cache[class_name] = (tree.root_node, src)
                _log.debug("[parsed] %s", path)
        if class_name not in file_cache:
            return result
        root_node, src_bytes = file_cache[class_name]
        source = find_statement_at_line(root_node, src_bytes, lines[0])
        if not source:
            no_stmt_count += 1
            _log.debug("[no-stmt] %s:%s", class_name, lines[0])
            return result
        enriched_count += 1
        if is_branch and len(source) > _BRANCH_SOURCE_LIMIT:
            source = source[:_BRANCH_SOURCE_LIMIT] + "…"
        return {**result, "source": source}

    nodes = graph.get("nodes", [])
    result_nodes = [_enriched(n) for n in nodes]
    _log.info(
        "enriched %d/%d nodes — %d files parsed, %d classes not found, %d nodes with no statement",
        enriched_count,
        len(nodes),
        len(file_cache),
        len(not_found_classes),
        no_stmt_count,
    )
    return {**graph, "nodes": result_nodes}


def main() -> None:
    logging.basicConfig(level=logging.DEBUG, stream=sys.stderr, format="%(message)s")
    parser = argparse.ArgumentParser(
        description="Enrich semantic graph nodes with Java source text."
    )
    parser.add_argument(
        "--input", type=Path, help="Input semantic graph JSON (default: stdin)"
    )
    parser.add_argument("--output", type=Path, help="Output JSON (default: stdout)")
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
        default=_DEFAULT_SOURCE_PATTERN,
        metavar="GLOB",
        help=f"Glob pattern for source root discovery (default: {_DEFAULT_SOURCE_PATTERN!r})",
    )
    parser.add_argument(
        "--db",
        type=Path,
        default=None,
        metavar="PATH",
        help="DuckDB database path for Jimple lookup on branch nodes",
    )
    args = parser.parse_args()

    if not args.source_dirs and not args.source_roots:
        parser.error("at least one of --source-dir or --source-root is required")

    raw = args.input.read_text() if args.input else sys.stdin.read()
    data = json.loads(raw)
    discovered = tuple(
        p
        for root in args.source_roots
        for p in discover_source_dirs(Path(root), pattern=args.source_pattern)
    )
    source_dirs = tuple(Path(d) for d in args.source_dirs) + discovered

    # Accept either bare FlatSemanticGraph or wrapped {"trace": ...} envelope
    if "nodes" in data:
        result = enrich_graph(data, source_dirs, db_path=args.db)
    else:
        graph: FlatSemanticGraph = data.get("trace", data)
        result = {**data, "trace": enrich_graph(graph, source_dirs, db_path=args.db)}

    out = json.dumps(result, indent=2)
    if args.output:
        args.output.write_text(out)
    else:
        print(out)
