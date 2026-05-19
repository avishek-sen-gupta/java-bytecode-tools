"""scan-getbean CLI — find implicit getBean() deps in a calltree's reachable classes."""

import argparse
import json
import re
import sys
from pathlib import Path

_GETBEAN_RE = re.compile(r'getBean\s*\(\s*"([^"]+)"\s*\)')


def _fqcn_to_source_path(fqcn: str) -> Path:
    return Path(fqcn.replace(".", "/") + ".java")


def _class_names(calltree: dict) -> list[str]:
    return list(
        {
            node["class"]
            for node in calltree.get("nodes", {}).values()
            if node.get("class")
        }
    )


def scan_getbean(calltree: dict, source_root: Path) -> dict:
    """Scan source files of calltree classes for getBean("literal") calls."""
    metadata = calltree.get("metadata", {})
    entry_class = metadata.get("entryClass", "")
    entry_method = metadata.get("entryMethod", "")
    entry = f"{entry_class}.{entry_method}" if entry_class and entry_method else ""

    seen: set[str] = set()
    implicit_deps: list[str] = []

    for fqcn in _class_names(calltree):
        source_file = source_root / _fqcn_to_source_path(fqcn)
        if not source_file.exists():
            continue
        for match in _GETBEAN_RE.finditer(source_file.read_text()):
            bean_name = match.group(1)
            if bean_name not in seen:
                seen.add(bean_name)
                implicit_deps.append(bean_name)

    return {"entry": entry, "implicit_deps": implicit_deps}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Scan reachable calltree classes for implicit getBean() deps."
    )
    parser.add_argument(
        "--callgraph", type=Path, required=True, help="Path to fw-calltree JSON output"
    )
    parser.add_argument(
        "--source-root", type=Path, required=True, help="Java source root directory"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    calltree = json.loads(args.callgraph.read_text())
    out = scan_getbean(calltree, args.source_root)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote scan-getbean output to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
