"""Source enrichment utilities for ftrace-src-flat-paths.

Provides class-to-file mapping and cached source line reading.
"""

from pathlib import Path


def build_class_file_map(source_dirs: tuple[Path, ...]) -> dict[str, Path]:
    """Build a mapping from fully-qualified class name to .java file path.

    Scans each source directory for .java files and derives the class name
    from the relative path (e.g., com/example/Foo.java → com.example.Foo).
    """
    return {
        ".".join(java_file.relative_to(source_dir).with_suffix("").parts): java_file
        for source_dir in source_dirs
        for java_file in source_dir.rglob("*.java")
    }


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
