"""bean-registry CLI — merge JSF + Spring beans from web.xml into a single JSON registry."""

import argparse
import json
import sys
from pathlib import Path

from org.mojo.tools.j2ee.jspmap.annotation_bean_map import AnnotationBeanResolver
from org.mojo.tools.j2ee.jspmap.jsf_bean_map import JsfBeanResolver
from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo
from org.mojo.tools.j2ee.jspmap.spring_bean_map import SpringBeanResolver
from org.mojo.tools.j2ee.jspmap.web_xml_parser import parse_web_xml

# Lower wins. jsf first because JSF 2 says an XML <managed-bean> entry overrides the
# annotation on the same name; spring last because DelegatingVariableResolver consults the
# JSF context before the Spring one.
_PRIORITY = {"jsf": 0, "jsf-annotation": 1, "spring": 2}

# The exit status for "there was nothing to register", which is a fact about the application
# rather than a failure: no faces-config, no Spring context and no source roots to scan. Its
# own status because every other failure -- a truncated faces-config.xml raising ParseError,
# say -- exits 1, and the downstream trace pipeline's `views` stage reads this number to tell the two apart: on
# this one it writes an empty registry and carries on, on anything else it stops. Changing it
# is changing that contract.
NOTHING_TO_REGISTER = 3

Sources = list[tuple[str, dict[str, BeanInfo]]]


def merge_beans(sources: Sources) -> dict[str, tuple[str, BeanInfo]]:
    """Merge bean maps by source priority. Returns name -> (winning source, bean).

    Sorted by priority rather than folded in argument order, so the caller cannot decide the
    winner by accident.
    """
    merged: dict[str, tuple[str, BeanInfo]] = {}
    for source, beans in sorted(sources, key=lambda pair: _PRIORITY[pair[0]]):
        for name, info in beans.items():
            merged.setdefault(name, (source, info))
    return merged


def find_collisions(sources: Sources) -> list[dict]:
    """Names declared by more than one source, each with its sources and the winner.

    The name alone was enough when there were two sources. With three it is not: which two
    of the three collided is the part worth recording.
    """
    by_name: dict[str, list[str]] = {}
    for source, beans in sources:
        for name in beans:
            by_name.setdefault(name, []).append(source)
    return [
        {
            "name": name,
            "sources": sorted(found, key=lambda s: _PRIORITY[s]),
            "winner": min(found, key=lambda s: _PRIORITY[s]),
        }
        for name, found in sorted(by_name.items())
        if len(found) > 1
    ]


def build_output(
    merged: dict[str, tuple[str, BeanInfo]],
    sources: Sources,
    collisions: list[dict],
    web_xml_path: str,
    faces_config_path: str,
    spring_config_paths: list[str],
    source_root_paths: list[str],
) -> dict:
    """Build the registry JSON.

    `counts` is per source and counts what each source declared, before the merge -- so the
    numbers do not add up to len(beans) when a name was declared twice, which is the point.
    """
    return {
        "beans": {
            name: {"fqcn": info.fqcn, "scope": info.scope, "source": source}
            for name, (source, info) in merged.items()
        },
        "metadata": {
            "tool": "bean-registry",
            "web_xml": web_xml_path,
            **({"faces_config": faces_config_path} if faces_config_path else {}),
            **({"spring_configs": spring_config_paths} if spring_config_paths else {}),
            **({"source_roots": source_root_paths} if source_root_paths else {}),
            "counts": {source: len(beans) for source, beans in sources},
            "collision_count": len(collisions),
            "collisions": collisions,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge JSF + Spring beans from web.xml into a JSON registry."
    )
    parser.add_argument("--web-xml", type=Path, help="Path to web.xml")
    parser.add_argument(
        "--spring-configs",
        help="Comma-separated paths to Spring XML configs (in addition to web.xml auto-discovery)",
    )
    parser.add_argument(
        "--source-roots",
        help="Comma-separated Java source roots to scan for @ManagedBean annotations",
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    explicit_spring: list[Path] = (
        [Path(p.strip()) for p in args.spring_configs.split(",") if p.strip()]
        if args.spring_configs
        else []
    )

    source_roots: list[Path] = (
        [Path(p.strip()) for p in args.source_roots.split(",") if p.strip()]
        if args.source_roots
        else []
    )

    if not args.web_xml and not explicit_spring and not source_roots:
        parser.error(
            "at least one of --web-xml, --spring-configs or --source-roots is required"
        )

    # Auto-discover from web.xml
    faces_config_path: Path | str = ""
    discovered_spring: list[Path] = []
    if args.web_xml:
        config = parse_web_xml(args.web_xml)
        faces_config_path = config.faces_config
        discovered_spring = list(config.spring_configs)

    # Union spring configs (dedup by resolved path)
    all_spring = _dedup_paths(discovered_spring + explicit_spring)

    if faces_config_path == "" and not all_spring and not source_roots:
        print(
            "Error: no JSF or Spring configs and no source roots found", file=sys.stderr
        )
        sys.exit(NOTHING_TO_REGISTER)

    sources: Sources = [
        (
            "jsf",
            (
                JsfBeanResolver(faces_config_path).resolve()
                if isinstance(faces_config_path, Path)
                else {}
            ),
        ),
        ("jsf-annotation", AnnotationBeanResolver(source_roots).resolve()),
        ("spring", SpringBeanResolver(all_spring).resolve() if all_spring else {}),
    ]

    collisions = find_collisions(sources)
    merged = merge_beans(sources)

    out = build_output(
        merged=merged,
        sources=sources,
        collisions=collisions,
        web_xml_path=str(args.web_xml) if args.web_xml else "",
        faces_config_path=str(faces_config_path) if faces_config_path else "",
        spring_config_paths=[str(p) for p in all_spring],
        source_root_paths=[str(p) for p in source_roots],
    )

    out_json = json.dumps(out, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote bean registry to {args.output}", file=sys.stderr)
    else:
        print(out_json)


def _dedup_paths(paths: list[Path]) -> list[Path]:
    """Deduplicate paths by resolved absolute path, preserving order."""
    seen: set[Path] = set()
    result: list[Path] = []
    for p in paths:
        resolved = p.resolve()
        if resolved not in seen:
            seen.add(resolved)
            result.append(p)
    return result


if __name__ == "__main__":
    main()
