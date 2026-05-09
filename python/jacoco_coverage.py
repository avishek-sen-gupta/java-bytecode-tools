"""Report uncovered lines from a JaCoCo XML coverage report."""

import argparse
import json
import xml.etree.ElementTree as ET
from pathlib import Path


def _missed_lines(sf: ET.Element) -> list[dict]:
    return sorted(
        [
            {
                "line": int(line.get("nr", 0)),
                "missed_instructions": int(line.get("mi", 0)),
                "covered_instructions": int(line.get("ci", 0)),
                "missed_branches": int(line.get("mb", 0)),
                "covered_branches": int(line.get("cb", 0)),
            }
            for line in sf.findall("line")
            if int(line.get("mi", 0)) > 0
        ],
        key=lambda r: r["line"],
    )


def _in_range(lines: list[dict], lo: int | None, hi: int | None) -> list[dict]:
    return [
        r
        for r in lines
        if (lo is None or r["line"] >= lo) and (hi is None or r["line"] <= hi)
    ]


def _sourcefiles(
    root: ET.Element, package: str | None, class_name: str | None
) -> list[ET.Element]:
    pkg_sel = f'.//package[@name="{package}"]' if package else ".//package"
    sf_sel = f'sourcefile[@name="{class_name}"]' if class_name else "sourcefile"
    return [sf for pkg in root.findall(pkg_sel) for sf in pkg.findall(sf_sel)]


def report(
    xml_path: Path,
    package: str | None,
    class_name: str | None,
    lo: int | None,
    hi: int | None,
) -> dict:
    root = ET.parse(xml_path).getroot()
    sfs = _sourcefiles(root, package, class_name)
    results = [
        {
            "sourcefile": sf.get("name", "?"),
            "missed_lines": _in_range(_missed_lines(sf), lo, hi),
        }
        for sf in sfs
    ]
    return {
        "sourcefiles": results,
        "total_uncovered_lines": sum(len(r["missed_lines"]) for r in results),
    }


def main() -> None:
    p = argparse.ArgumentParser(
        description="Report uncovered lines from a JaCoCo XML report."
    )
    p.add_argument("--input", type=Path, required=True, help="Path to jacoco.xml")
    p.add_argument(
        "--package", help="Package filter, slash-separated (e.g. com/example/app)"
    )
    p.add_argument(
        "--class", dest="class_name", help="Sourcefile name (e.g. OrderService.java)"
    )
    p.add_argument("--from-line", type=int)
    p.add_argument("--to-line", type=int)
    p.add_argument("--output", type=Path)
    args = p.parse_args()

    result = json.dumps(
        report(args.input, args.package, args.class_name, args.from_line, args.to_line),
        indent=2,
    )
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(result)
    else:
        print(result)


if __name__ == "__main__":
    main()
