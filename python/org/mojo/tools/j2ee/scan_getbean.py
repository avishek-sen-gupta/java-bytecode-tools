"""scan-getbean CLI — find implicit getBean() deps across Spring bean source files.

Uses tree-sitter Java AST parsing to locate getBean("literal") call expressions.
No regex is used for source analysis.
"""

import argparse
import json
import sys
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

_JAVA_LANGUAGE = Language(tsjava.language())


def _fqcn_to_source_path(fqcn: str) -> Path:
    return Path(fqcn.replace(".", "/") + ".java")


def _getbean_args(source_bytes: bytes) -> list[str]:
    """Return deduplicated string literals passed to getBean() in the source."""
    parser = Parser(_JAVA_LANGUAGE)
    tree = parser.parse(source_bytes)
    seen: set[str] = set()
    result: list[str] = []
    _collect_getbean_args(tree.root_node, source_bytes, seen, result)
    return result


def _collect_getbean_args(
    node, source: bytes, seen: set[str], result: list[str]
) -> None:
    if node.type == "method_invocation":
        name_node = node.child_by_field_name("name")
        args_node = node.child_by_field_name("arguments")
        if name_node and args_node and name_node.text == b"getBean":
            for arg in args_node.named_children:
                if arg.type == "string_literal":
                    raw = arg.text.decode("utf-8")
                    value = raw.strip('"')
                    if value not in seen:
                        seen.add(value)
                        result.append(value)
    for child in node.named_children:
        _collect_getbean_args(child, source, seen, result)


def _implicit_wiring(dep_names: list[str]) -> dict:
    return {
        name: {"source": "implicit", "via": f'getBean("{name}")'} for name in dep_names
    }


def _scan_bean(bean_info: dict, source_root: Path) -> dict:
    fqcn = bean_info["fqcn"]
    source_file = source_root / _fqcn_to_source_path(fqcn)
    if not source_file.exists():
        return bean_info
    deps = _getbean_args(source_file.read_bytes())
    return {
        **bean_info,
        "wiring": {**bean_info.get("wiring", {}), **_implicit_wiring(deps)},
    }


def scan_getbean(beans: dict, source_root: Path) -> dict:
    """Scan each bean's source file for implicit getBean() dependencies.

    Args:
        beans:       UnifiedBeans input {"beans": {"name": {"fqcn": ..., "scope": ..., ...}}}
        source_root: Java source root directory

    Returns:
        UnifiedBeans output — same structure with wiring populated from getBean() calls.
        Beans where no source file exists are passed through unchanged.
    """
    return {
        "beans": {
            name: _scan_bean(info, source_root)
            for name, info in beans.get("beans", {}).items()
        }
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scan Spring bean source files for implicit getBean() dependencies."
    )
    parser.add_argument(
        "--beans",
        type=Path,
        required=True,
        help="Path to UnifiedBeans JSON input",
    )
    parser.add_argument(
        "--source-root", type=Path, required=True, help="Java source root directory"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    beans = json.loads(args.beans.read_text())
    out = scan_getbean(beans, args.source_root)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote scan-getbean output to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
