"""merge-beans CLI — merge multiple UnifiedBeans inputs with conflict resolution."""

import argparse
import json
import sys
from pathlib import Path

_FRAMEWORK_PRIORITY = {"jsf": 0, "struts": 1, "spring": 2}


def _priority(bean: dict) -> int:
    return _FRAMEWORK_PRIORITY.get(bean.get("framework", "spring"), 99)


def _merge_metadata(name: str, base: dict, override: dict) -> dict:
    merged = dict(base)
    for key, val in override.items():
        if key in merged and merged[key] != val:
            print(
                f"Warning: bean '{name}' metadata key '{key}' conflict — last-writer wins",
                file=sys.stderr,
            )
        merged[key] = val
    return merged


def _merge_two_beans(name: str, existing: dict, incoming: dict) -> dict:
    if _priority(incoming) < _priority(existing):
        print(
            f"Warning: bean '{name}' conflict — '{incoming['framework']}' overrides "
            f"'{existing['framework']}' (strategy: jsf-first)",
            file=sys.stderr,
        )
        base, override = incoming, existing
    else:
        print(
            f"Warning: bean '{name}' conflict — '{existing['framework']}' wins over "
            f"'{incoming['framework']}' (strategy: jsf-first)",
            file=sys.stderr,
        )
        base, override = existing, incoming

    merged_wiring = {**override.get("wiring", {}), **base.get("wiring", {})}
    merged_metadata = _merge_metadata(
        name, base.get("metadata", {}), override.get("metadata", {})
    )

    return {**base, "wiring": merged_wiring, "metadata": merged_metadata}


def merge_beans(inputs: list[dict], strategy: str = "jsf-first") -> dict:
    """Merge a list of UnifiedBeans dicts into one.

    Conflict resolution (strategy='jsf-first'):
    - Bean name conflicts: JSF > Spring; warns on every conflict.
    - Wiring: union of all entries.
    - Metadata: last-writer-wins per key; warns on conflict.
    """
    merged: dict = {}
    for ub in inputs:
        for name, bean in ub.get("beans", {}).items():
            if name not in merged:
                merged[name] = dict(bean)
            else:
                merged[name] = _merge_two_beans(name, merged[name], bean)
    return {"beans": merged}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge multiple UnifiedBeans JSON inputs into one."
    )
    parser.add_argument("--jsf", type=Path, help="JSF UnifiedBeans JSON input")
    parser.add_argument(
        "--spring",
        type=Path,
        action="append",
        default=[],
        dest="spring",
        help="Spring UnifiedBeans JSON input (repeatable)",
    )
    parser.add_argument(
        "--strategy",
        default="jsf-first",
        help="Conflict resolution strategy (default: jsf-first)",
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    inputs = []
    if args.jsf:
        inputs.append(json.loads(args.jsf.read_text()))
    for path in args.spring:
        inputs.append(json.loads(path.read_text()))

    out = merge_beans(inputs, strategy=args.strategy)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote merged beans to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
