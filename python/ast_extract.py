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


def locate_source_file(fqcn: str, source_dir: Path) -> Path | str:
    """Locate .java file for a FQCN under source_dir.

    Returns the Path if found, empty string if not found.
    Handles inner classes by looking for the outer class file.
    """
    # Strip inner class suffix (Outer$Inner → Outer)
    outer_class = fqcn.split("$")[0] if "$" in fqcn else fqcn
    relative = Path(outer_class.replace(".", "/") + ".java")
    candidate = source_dir / relative
    return candidate if candidate.is_file() else ""
