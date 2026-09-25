"""Parse every .java file under --src-root with tree-sitter and write one JSON
per file, mirroring the source directory tree under --out.

    java-corpus-parse \\
        --src-root /path/to/java-corpus \\
        --out      /path/to/output      \\
        --workers  8                    \\
        --encoding UTF-8

Output shape per file (relative path becomes the .json path under --out):
{
    "path":      "com/example/app/Foo.java",
    "src_root":  "/absolute/src/root",
    "has_error": false,
    "tree":      { ... }
}

Each tree node:
{
    "type":    "if_statement",
    "named":   true,
    "start":   [line, col],   # 1-based line, 0-based col
    "end":     [line, col],
    "error":   false,         # present and true only when has_error
    "missing": false,         # present and true only when is_missing
    "text":    "...",         # leaf nodes only
    "children": [...]         # inner nodes only
}
"""

from __future__ import annotations

import argparse
import json
import logging
import pathlib
import sys
import threading
from concurrent.futures import ThreadPoolExecutor, as_completed
from collections.abc import Sequence
from typing import NamedTuple

import tree_sitter_java as tsjava
from tree_sitter import Language, Node, Parser

_LOG = logging.getLogger(__name__)
_JAVA_LANGUAGE = Language(tsjava.language())


# ---------------------------------------------------------------------------
# CST serialisation
# ---------------------------------------------------------------------------


def _node_to_dict(node: Node, source: bytes, named_only: bool = False) -> dict:
    result: dict = {
        "type": node.type,
        "named": node.is_named,
        "start": [node.start_point[0] + 1, node.start_point[1]],
        "end": [node.end_point[0] + 1, node.end_point[1]],
    }
    if node.has_error:
        result["error"] = True
    if node.is_missing:
        result["missing"] = True
    children = node.named_children if named_only else node.children
    if not children:
        result["text"] = source[node.start_byte : node.end_byte].decode(
            "utf-8", errors="replace"
        )
    else:
        result["children"] = [
            _node_to_dict(child, source, named_only) for child in children
        ]
    return result


# ---------------------------------------------------------------------------
# Per-file result
# ---------------------------------------------------------------------------


class _FileResult(NamedTuple):
    rel_path: pathlib.Path
    has_error: bool
    error_msg: str  # empty string when no error
    payload: dict  # the full JSON payload; empty dict on hard failure


def _parse_one(
    src_file: pathlib.Path,
    src_root: pathlib.Path,
    encoding: str,
    named_only: bool,
) -> _FileResult:
    rel = src_file.relative_to(src_root)
    try:
        source = src_file.read_bytes()
        source.decode(encoding, errors="strict")
        parser = Parser(language=_JAVA_LANGUAGE)
        tree = parser.parse(source)
        has_error = tree.root_node.has_error
        payload = {
            "path": str(rel),
            "src_root": str(src_root),
            "named_only": named_only,
            "has_error": has_error,
            "tree": _node_to_dict(tree.root_node, source, named_only),
        }
        return _FileResult(rel, has_error, "", payload)
    except (OSError, UnicodeDecodeError) as exc:
        return _FileResult(rel, True, str(exc), {})
    except Exception as exc:
        _LOG.error("failed %s — %s: %s", rel, type(exc).__name__, exc)
        return _FileResult(rel, True, f"{type(exc).__name__}: {exc}", {})


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------


def _out_path(out_root: pathlib.Path, rel: pathlib.Path) -> pathlib.Path:
    return out_root / rel.with_suffix(".json")


def _write_result(result: _FileResult, out_root: pathlib.Path) -> None:
    if not result.payload:
        return
    dest = _out_path(out_root, result.rel_path)
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(json.dumps(result.payload, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------------------
# Discovery
# ---------------------------------------------------------------------------


def _find_java_files(src_root: pathlib.Path) -> tuple[pathlib.Path, ...]:
    return tuple(sorted(src_root.rglob("*.java")))


# ---------------------------------------------------------------------------
# Progress
# ---------------------------------------------------------------------------

_LOG_EVERY = 200


def _log_progress(done: int, total: int, errors: int) -> None:
    pct = 100 * done // total if total else 0
    _LOG.info("[%d/%d] %d%%  errors so far: %d", done, total, pct, errors)


# ---------------------------------------------------------------------------
# Run
# ---------------------------------------------------------------------------


def _run(
    src_root: pathlib.Path,
    out_root: pathlib.Path,
    encoding: str,
    workers: int,
    named_only: bool,
) -> int:
    """Parse and write. Returns number of files with errors."""
    files = _find_java_files(src_root)
    total = len(files)
    _LOG.info("Found %d .java files under %s", total, src_root)
    error_lock = threading.Lock()
    error_paths: list[str] = []

    def process(src_file: pathlib.Path) -> _FileResult:
        return _parse_one(src_file, src_root, encoding, named_only)

    done = 0
    with ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(process, f): f for f in files}
        for future in as_completed(futures):
            try:
                result = future.result()
            except Exception as exc:
                src_file = futures[future]
                rel = src_file.relative_to(src_root)
                _LOG.error(
                    "unhandled error in %s — %s: %s", rel, type(exc).__name__, exc
                )
                result = _FileResult(rel, True, f"{type(exc).__name__}: {exc}", {})
            _write_result(result, out_root)
            done += 1
            if result.has_error:
                with error_lock:
                    error_paths.append(
                        f"{result.rel_path}: {result.error_msg}"
                        if result.error_msg
                        else str(result.rel_path)
                    )
            if done % _LOG_EVERY == 0 or done == total:
                with error_lock:
                    n_err = len(error_paths)
                _log_progress(done, total, n_err)

    with error_lock:
        n_errors = len(error_paths)

    if error_paths:
        errors_file = out_root / "_parse_errors.txt"
        errors_file.write_text("\n".join(error_paths) + "\n", encoding="utf-8")
        _LOG.warning("%d files had parse errors — see %s", n_errors, errors_file)

    _LOG.info(
        "Done. %d files parsed, %d errors, output in %s", total, n_errors, out_root
    )
    return n_errors


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    # Generated and hand-written Java can nest else-if chains thousands of levels deep,
    # producing ASTs that exceed Python's default 1000-frame limit.
    sys.setrecursionlimit(200_000)
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(message)s",
        datefmt="%H:%M:%S",
    )
    ap = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ap.add_argument(
        "--src-root",
        required=True,
        type=pathlib.Path,
        help="Root of the Java corpus to walk recursively",
    )
    ap.add_argument(
        "--out",
        required=True,
        type=pathlib.Path,
        help="Output root; directory tree mirrors --src-root",
    )
    ap.add_argument(
        "--workers", type=int, default=8, help="Thread pool size (default: 8)"
    )
    ap.add_argument(
        "--encoding",
        default="UTF-8",
        help="Source file encoding (default: UTF-8; ISO-8859-1 for legacy codebases)",
    )
    ap.add_argument(
        "--named-only",
        action="store_true",
        help="Emit only named nodes (drops punctuation/keywords; ~10x smaller output)",
    )
    args = ap.parse_args()

    src_root = args.src_root.expanduser().resolve()
    out_root = args.out.expanduser().resolve()

    if not src_root.is_dir():
        sys.exit(f"error: --src-root not found: {src_root}")

    out_root.mkdir(parents=True, exist_ok=True)
    n_errors = _run(src_root, out_root, args.encoding, args.workers, args.named_only)
    sys.exit(1 if n_errors else 0)
