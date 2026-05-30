"""merge-wiring CLI — merge explicit Spring XML deps with implicit getBean() deps."""

import argparse
import json
import sys
from pathlib import Path


def _fqcn_from_entry(entry: str) -> str:
    """Strip method name from 'FQCN.method' to get FQCN."""
    if not entry:
        return ""
    return entry.rsplit(".", 1)[0]


def _explicit_deps(bean: dict) -> dict[str, dict]:
    return {
        prop_name: {"source": "explicit", "via": f'<property ref="{prop_name}"/>'}
        for prop_name, prop_val in bean.get("properties", {}).items()
        if "ref" in prop_val
    }


def _merge_dep(existing: dict, new_source: str) -> dict:
    """Merge a new source into an existing dep entry."""
    current = existing["source"]
    sources = current if isinstance(current, list) else [current]
    if new_source not in sources:
        sources = sources + [new_source]
    return {**existing, "source": sources}


def merge_wiring(spring_beans: dict, implicit: dict) -> dict:
    """Merge explicit spring-bean wiring with implicit getBean() deps into a unified map."""
    wiring: dict[str, dict] = {}

    for bean in spring_beans.get("beans", {}).values():
        fqcn = bean.get("class", "")
        if not fqcn:
            continue
        bean_entry: dict = {"deps": _explicit_deps(bean)}
        autowire = bean.get("autowire", "")
        if autowire:
            bean_entry["autowire"] = autowire
        wiring[fqcn] = bean_entry

    entry_fqcn = _fqcn_from_entry(implicit.get("entry", ""))
    if entry_fqcn:
        if entry_fqcn not in wiring:
            wiring[entry_fqcn] = {"deps": {}}
        deps = wiring[entry_fqcn]["deps"]
        for dep_name in implicit.get("implicit_deps", []):
            if dep_name in deps:
                deps[dep_name] = _merge_dep(deps[dep_name], "implicit")
            else:
                deps[dep_name] = {"source": "implicit", "via": f'getBean("{dep_name}")'}

    return {"wiring": wiring}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge explicit Spring XML wiring with implicit getBean() deps."
    )
    parser.add_argument(
        "--spring-beans", type=Path, help="Path to parse-spring-beans JSON output"
    )
    parser.add_argument(
        "--implicit", type=Path, help="Path to scan-getbean JSON output"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    spring_beans = (
        json.loads(args.spring_beans.read_text())
        if args.spring_beans
        else {"beans": {}}
    )
    implicit = (
        json.loads(args.implicit.read_text())
        if args.implicit
        else {"entry": "", "implicit_deps": []}
    )

    out = merge_wiring(spring_beans, implicit)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote wiring to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
