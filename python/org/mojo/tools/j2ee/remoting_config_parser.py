"""parse-remoting-config CLI — parse remoting-servlet.xml into endpoint map."""

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

_HTTP_INVOKER_EXPORTER = (
    "org.springframework.remoting.httpinvoker.HttpInvokerServiceExporter"
)


def _local(tag: str) -> str:
    return tag.split("}")[-1] if "}" in tag else tag


def _property_value(elem: ET.Element, name: str) -> str:
    return next(
        (
            child.get("value", child.get("ref", ""))
            for child in elem
            if _local(child.tag) == "property" and child.get("name") == name
        ),
        "",
    )


def parse_remoting_config(config_path: Path) -> dict:
    """Parse remoting-servlet.xml and return url_tail → service_interface + ref map."""
    root = ET.parse(config_path).getroot()
    endpoints = {
        bean.get("name", "").lstrip("/"): {
            "service_interface": _property_value(bean, "serviceInterface"),
            "ref": _property_value(bean, "service"),
        }
        for bean in root.iter()
        if _local(bean.tag) == "bean"
        and bean.get("class") == _HTTP_INVOKER_EXPORTER
        and bean.get("name", "")
    }
    return {"endpoints": endpoints}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse remoting-servlet.xml into a URL-tail → endpoint map."
    )
    parser.add_argument(
        "--remoting-config",
        type=Path,
        required=True,
        help="Path to remoting-servlet.xml",
    )
    parser.add_argument(
        "--output", type=Path, help="Write JSON to file (default: stdout)"
    )
    args = parser.parse_args()

    out = parse_remoting_config(args.remoting_config)
    out_json = json.dumps(out, indent=2)

    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(out_json)
        print(f"Wrote remoting config to {args.output}", file=sys.stderr)
    else:
        print(out_json)


if __name__ == "__main__":
    main()
