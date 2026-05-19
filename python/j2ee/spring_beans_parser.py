"""parse-spring-beans CLI — parse Spring applicationContext XML into a JSON bean map."""

import argparse
import json
import sys
from pathlib import Path

from j2ee.jspmap.spring_bean_map import SpringBeanResolver


def parse_spring_beans(config_path: Path) -> dict:
    """Parse Spring XML at config_path and return the output schema dict."""
    beans = SpringBeanResolver().resolve(config_path)
    return {
        "beans": {
            name: {
                "class": info.fqcn,
                "scope": info.scope,
                "properties": info.properties,
                **({"autowire": info.autowire} if info.autowire else {}),
            }
            for name, info in beans.items()
        }
    }


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse Spring applicationContext XML into a JSON bean map."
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
