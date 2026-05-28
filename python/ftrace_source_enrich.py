"""ftrace-source-enrich: enriches semantic graph nodes with Java source text.

Reads a FlatSemanticGraph JSON, lazily parses each referenced .java file using
Tree-sitter, and adds a 'source' field to every node containing the collapsed
single-line text of the Java statement that starts at that node's source line.
"""

import argparse
import json
import logging
import sys
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

from ftrace_types import FlatSemanticGraph, SemanticNode

_log = logging.getLogger(__name__)

JAVA_LANGUAGE = Language(tsjava.language())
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
    node = _first_statement_at(root_node, line - 1)
    if node is None:
        return ""
    text = source_bytes[node.start_byte : node.end_byte].decode(
        "utf-8", errors="replace"
    )
    return " ".join(text.split())


def _first_statement_at(node, target_row: int):
    """Pre-order walk; return first statement-type node starting at target_row."""
    if node.start_point[0] == target_row and node.type in _STATEMENT_TYPES:
        return node
    for child in node.children:
        if child.start_point[0] > target_row:
            break
        if child.end_point[0] < target_row:
            continue
        found = _first_statement_at(child, target_row)
        if found is not None:
            return found
    return None


def main() -> None:
    pass  # placeholder — implemented in Task 4
