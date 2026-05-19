"""parse-faces-config CLI — parse faces-config.xml into uniform entry_points + navigation schema."""

import argparse
import json
import re
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

from j2ee.jspmap.jsf_bean_map import JsfBeanResolver

_ACTION_METHOD_RE = re.compile(r"public\s+String\s+(\w+)\s*\(")


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _parse_navigation(root: ET.Element) -> list[dict]:
    """Extract all <navigation-rule>/<navigation-case> elements into flat records."""
    return [
        {
            "from_view": _child_text(rule, "from-view-id"),
            "outcome": _child_text(case, "from-outcome"),
            "to_view": _child_text(case, "to-view-id"),
        }
        for rule in root.iter()
        if _local(rule.tag) == "navigation-rule"
        for case in rule
        if _local(case.tag) == "navigation-case"
    ]


def _child_text(elem: ET.Element, local_name: str) -> str:
    return next(
        (
            (child.text or "").strip()
            for child in elem
            if _local(child.tag) == local_name
        ),
        "",
    )


def _source_file(fqcn: str, source_root: Path) -> Path:
    return source_root / Path(fqcn.replace(".", "/") + ".java")


def _action_methods(fqcn: str, source_root: Path) -> list[str]:
    src = _source_file(fqcn, source_root)
    if not src.exists():
        return []
    return _ACTION_METHOD_RE.findall(src.read_text())


def _entry_points_for_bean(name: str, info, source_root: Path) -> list[dict]:
    methods = _action_methods(info.fqcn, source_root)
    if methods:
        return [
            {
                "bean_name": name,
                "trigger": f"#{{{name}.{method}}}",
                "method": method,
                "fqcn": info.fqcn,
                "scope": info.scope,
                "framework": "jsf",
            }
            for method in methods
        ]
    return [
        {
            "bean_name": name,
            "fqcn": info.fqcn,
            "scope": info.scope,
            "framework": "jsf",
        }
    ]


def parse_faces_config(config_path: Path, source_root: Path = Path("")) -> dict:
    """Parse faces-config.xml and return the uniform entry_points + navigation schema."""
    beans = JsfBeanResolver().resolve(config_path)
    root = ET.parse(config_path).getroot()
    navigation = _parse_navigation(root)

    effective_source_root = (
        source_root if source_root.parts else Path("__nonexistent__")
    )
    entry_points = [
        ep
        for name, info in beans.items()
        for ep in _entry_points_for_bean(name, info, effective_source_root)
    ]

    return {"entry_points": entry_points, "navigation": navigation}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse faces-config.xml into a uniform entry_points + navigation schema."
    )
    parser.add_argument(
        "--faces-config", type=Path, required=True, help="Path to faces-config.xml"
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        default=Path(""),
        help="Java source root for action-method enumeration (optional)",
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    out = parse_faces_config(args.faces_config, args.source_root)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote faces config to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
