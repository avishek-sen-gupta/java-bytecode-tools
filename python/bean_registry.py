"""bean-registry CLI — merge JSF + Spring beans from web.xml into a single JSON registry."""

import argparse
import json
import sys
from pathlib import Path

from jspmap.jsf_bean_map import JsfBeanResolver
from jspmap.protocols import BeanInfo
from jspmap.spring_bean_map import SpringBeanResolver
from jspmap.web_xml_parser import parse_web_xml


def merge_beans(
    jsf_beans: dict[str, BeanInfo],
    spring_beans: dict[str, BeanInfo],
) -> dict[str, BeanInfo]:
    """Merge bean maps. JSF wins on collision (DelegatingVariableResolver order)."""
    return {**spring_beans, **jsf_beans}


def build_output(
    beans: dict[str, BeanInfo],
    jsf_beans: dict[str, BeanInfo],
    spring_beans: dict[str, BeanInfo],
    collisions: list[str],
    web_xml_path: str,
    faces_config_path: str,
    spring_config_paths: list[str],
) -> dict:
    """Build the output JSON conforming to the spec schema."""
    return {
        "beans": {
            name: {
                "fqcn": info.fqcn,
                "scope": info.scope,
                "source": "jsf" if name in jsf_beans else "spring",
            }
            for name, info in beans.items()
        },
        "metadata": {
            "tool": "bean-registry",
            "web_xml": web_xml_path,
            **(
                {
                    "faces_config": faces_config_path,
                }
                if faces_config_path
                else {}
            ),
            **(
                {
                    "spring_configs": spring_config_paths,
                }
                if spring_config_paths
                else {}
            ),
            "jsf_count": len(jsf_beans),
            "spring_count": len(spring_beans),
            "collision_count": len(collisions),
            "collisions": collisions,
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Merge JSF + Spring beans from web.xml into a JSON registry."
    )
    parser.add_argument("--web-xml", required=True, type=Path, help="Path to web.xml")
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    config = parse_web_xml(args.web_xml)

    if config.faces_config == "" and not config.spring_configs:
        print(
            "Error: no JSF or Spring configs found in web.xml",
            file=sys.stderr,
        )
        sys.exit(1)

    jsf_beans: dict[str, BeanInfo] = (
        JsfBeanResolver().resolve(config.faces_config)  # type: ignore[arg-type]
        if isinstance(config.faces_config, Path)
        else {}
    )
    spring_beans: dict[str, BeanInfo] = {}
    for sc in config.spring_configs:
        spring_beans.update(SpringBeanResolver().resolve(sc))

    collisions = sorted(set(jsf_beans) & set(spring_beans))
    beans = merge_beans(jsf_beans, spring_beans)

    out = build_output(
        beans=beans,
        jsf_beans=jsf_beans,
        spring_beans=spring_beans,
        collisions=collisions,
        web_xml_path=str(args.web_xml),
        faces_config_path=str(config.faces_config) if config.faces_config else "",
        spring_config_paths=[str(p) for p in config.spring_configs],
    )

    out_json = json.dumps(out, indent=2)
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote bean registry to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
