"""parse-spring-beans CLI — parse Spring applicationContext XML into UnifiedBeans JSON."""

import argparse
import json
import sys
from pathlib import Path

from org.mojo.tools.j2ee.jspmap.spring_bean_map import SpringBeanResolver


def _split_properties(properties: dict, autowire: str) -> tuple[dict, dict]:
    """Split BeanInfo.properties into (wiring, metadata).

    wiring:   {name: {source, via}} for ref properties
    metadata: {name: {value: ...}} for value properties, plus autowire if set
    """
    wiring = {
        val["ref"]: {"source": "explicit", "via": f'<property ref="{val["ref"]}"/>'}
        for _name, val in properties.items()
        if "ref" in val
    }
    metadata = {name: val for name, val in properties.items() if "value" in val}
    if autowire:
        metadata["autowire"] = autowire
    return wiring, metadata


def parse_spring_beans(config_path: Path) -> dict:
    """Parse Spring XML at config_path and return UnifiedBeans dict."""
    beans = SpringBeanResolver([config_path]).resolve()
    return {
        "beans": {
            name: {
                "fqcn": info.fqcn,
                "scope": info.scope,
                "framework": "spring",
                "wiring": wiring,
                "metadata": metadata,
            }
            for name, info in beans.items()
            for wiring, metadata in [_split_properties(info.properties, info.autowire)]
        }
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse Spring applicationContext XML into UnifiedBeans JSON."
    )
    parser.add_argument(
        "--spring-config", type=Path, required=True, help="Entry Spring XML file"
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    out = parse_spring_beans(args.spring_config)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote spring beans to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
