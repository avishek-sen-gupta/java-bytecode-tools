"""parse-web-xml CLI — emit config file paths from web.xml."""

import argparse
import sys
from pathlib import Path

from j2ee.jspmap.web_xml_parser import parse_web_xml


def emit_faces_config(web_xml_path: Path) -> str:
    """Return the faces-config path as a string, or '' if absent."""
    config = parse_web_xml(web_xml_path)
    return str(config.faces_config) if config.faces_config else ""


def emit_spring_configs(web_xml_path: Path) -> str:
    """Return spring config paths, one per line."""
    config = parse_web_xml(web_xml_path)
    return "\n".join(str(p) for p in config.spring_configs)


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Emit config file paths discovered from web.xml."
    )
    parser.add_argument("--web-xml", type=Path, required=True, help="Path to web.xml")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument(
        "--faces", action="store_true", help="Emit faces-config.xml path"
    )
    group.add_argument(
        "--spring", action="store_true", help="Emit Spring config paths (one per line)"
    )
    args = parser.parse_args()

    if args.faces:
        result = emit_faces_config(args.web_xml)
    else:
        result = emit_spring_configs(args.web_xml)

    if result:
        print(result)


if __name__ == "__main__":
    main()
