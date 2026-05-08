"""Tree-sitter parsing and class scoping for AST emission (pure functions).

Parses Java source files using Tree-sitter and produces AstOutput models.
"""

from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

JAVA_LANGUAGE = Language(tsjava.language())


def extract_seed_classes(calltree: dict) -> frozenset[str]:
    """Extract unique class FQCNs from calltree method signatures."""
    nodes = calltree.get("nodes", {})
    return frozenset(
        node_data["class"] for node_data in nodes.values() if "class" in node_data
    )
