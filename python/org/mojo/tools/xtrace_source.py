"""Source enrichment utilities for xtrace-src-flat-paths.

Provides class-to-file mapping and cached source line reading.
"""

import re
from pathlib import Path

_CLASS_DECL_RE = re.compile(r"\bclass\s+(\w+)")


def build_class_file_map(source_dirs: tuple[Path, ...]) -> dict[str, Path]:
    """Build a mapping from fully-qualified class name to .java file path.

    Scans each source directory for .java files and derives the class name
    from the relative path (e.g., com/example/Foo.java → com.example.Foo).
    Also adds entries for inner classes declared in each file
    (e.g., com.example.Outer$Inner → Outer.java) by scanning class declarations.
    """
    result: dict[str, Path] = {}
    for source_dir in source_dirs:
        for java_file in source_dir.rglob("*.java"):
            outer_fqn = ".".join(
                java_file.relative_to(source_dir).with_suffix("").parts
            )
            result[outer_fqn] = java_file
            outer_simple = outer_fqn.split(".")[-1]
            try:
                content = java_file.read_text(errors="replace")
            except OSError:
                continue
            for match in _CLASS_DECL_RE.finditer(content):
                inner_simple = match.group(1)
                if inner_simple != outer_simple:
                    result[f"{outer_fqn}${inner_simple}"] = java_file
    return result


def read_source_line(file_path: Path, line: int, cache: dict[Path, list[str]]) -> str:
    """Read a specific line from a source file, using cache.

    Returns empty string if file not found or line out of range.
    """
    if file_path not in cache:
        try:
            cache[file_path] = file_path.read_text().splitlines()
        except (OSError, UnicodeDecodeError):
            cache[file_path] = []
    lines = cache[file_path]
    return lines[line - 1].strip() if 0 < line <= len(lines) else ""
