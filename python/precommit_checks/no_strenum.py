"""Structural detection of banned enum-with-string-identity base classes.

Matches on the AST rather than on text, so prose and mere imports are not flagged.
Inheritance is resolved only within a single file: a class extending a banned base
defined in another module is not detected.
"""

import ast
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path

ENUM_MODULE = "enum"
BANNED_BASE = "StrEnum"


@dataclass(frozen=True)
class Violation:
    line: int
    class_name: str


def find_violations(source: str) -> list[Violation]:
    tree = ast.parse(source)
    classes = [node for node in ast.walk(tree) if isinstance(node, ast.ClassDef)]
    banned = _closure(classes, _imported_names(tree))
    return [
        Violation(line=cls.lineno, class_name=cls.name)
        for cls in classes
        if _base_names(cls) & banned
    ]


def _imported_names(tree: ast.Module) -> frozenset[str]:
    from_imports = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.ImportFrom) and node.module == ENUM_MODULE
        for alias in node.names
        if alias.name == BANNED_BASE
    }
    module_imports = {
        f"{alias.asname or alias.name}.{BANNED_BASE}"
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name == ENUM_MODULE
    }
    return frozenset(from_imports | module_imports)


def _closure(classes: list[ast.ClassDef], banned: frozenset[str]) -> frozenset[str]:
    tainted = banned | {cls.name for cls in classes if _base_names(cls) & banned}
    return banned if tainted == banned else _closure(classes, tainted)


def _base_names(cls: ast.ClassDef) -> frozenset[str]:
    return frozenset(_name_of(base) for base in cls.bases)


def _name_of(base: ast.expr) -> str:
    if isinstance(base, ast.Name):
        return base.id
    if isinstance(base, ast.Attribute) and isinstance(base.value, ast.Name):
        return f"{base.value.id}.{base.attr}"
    return ""


def _git(root: str, *args: str) -> str:
    return subprocess.run(
        ["git", *args], cwd=root, capture_output=True, text=True, check=True
    ).stdout


def main() -> int:
    root = _git(".", "rev-parse", "--show-toplevel").strip()
    tracked = _git(root, "ls-files", "--", "*.py").split()
    found = [
        (path, violation)
        for path in tracked
        for violation in find_violations(Path(root, path).read_text())
    ]
    if not found:
        return 0
    print(
        f"{BANNED_BASE} Guard: {BANNED_BASE} is banned (CLAUDE.md -> Types and values)."
    )
    print("Use a plain Enum and convert explicitly at serialisation boundaries.\n")
    for path, violation in found:
        print(f"  {path}:{violation.line}: class {violation.class_name}")
    print(f"\n  {len(found)} class(es) remaining")
    return 1


if __name__ == "__main__":
    sys.exit(main())
