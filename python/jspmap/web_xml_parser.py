"""web_xml_parser — extract JSF and Spring config paths from web.xml."""

import re
import sys
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class WebXmlConfig:
    """Config paths extracted from web.xml."""

    faces_config: Path | str  # resolved Path or "" if absent
    spring_configs: list[Path]


def _local(tag: str) -> str:
    """Strip XML namespace from a tag name."""
    return tag.split("}")[-1] if "}" in tag else tag


def _context_param(root: ET.Element, param_name: str) -> str:
    """Extract a <context-param> value by param-name, namespace-aware."""
    return next(
        (
            (
                next(
                    (c.text or "" for c in cp if _local(c.tag) == "param-value"),
                    "",
                )
            ).strip()
            for cp in root
            if _local(cp.tag) == "context-param"
            and next(
                (c.text or "" for c in cp if _local(c.tag) == "param-name"), ""
            ).strip()
            == param_name
        ),
        "",
    )


def _split_paths(raw: str) -> list[str]:
    """Split a comma-or-newline-separated path list, stripping whitespace."""
    return [p.strip() for p in re.split(r"[,\n]+", raw) if p.strip()]


def _resolve_faces_config(root: ET.Element, web_xml_dir: Path) -> Path | str:
    raw = _context_param(root, "javax.faces.CONFIG_FILES")
    if raw:
        # Paths in web.xml are relative to web root; resolve relative to parent of WEB-INF
        web_root = web_xml_dir.parent if web_xml_dir.name == "WEB-INF" else web_xml_dir
        resolved = (web_root / raw.lstrip("/")).resolve()
        if resolved.exists():
            return resolved
        print(f"Warning: faces-config '{raw}' not found at {resolved}", file=sys.stderr)
        return ""
    default = (web_xml_dir / "faces-config.xml").resolve()
    return default if default.exists() else ""


def _resolve_spring_configs(root: ET.Element, web_xml_dir: Path) -> list[Path]:
    raw = _context_param(root, "contextConfigLocation")
    if not raw:
        return []
    # Paths in web.xml are relative to web root; resolve relative to parent of WEB-INF
    web_root = web_xml_dir.parent if web_xml_dir.name == "WEB-INF" else web_xml_dir
    resolved = []
    for p in _split_paths(raw):
        candidate = (web_root / p.lstrip("/")).resolve()
        if candidate.exists():
            resolved.append(candidate)
        else:
            print(
                f"Warning: Spring config '{p}' not found at {candidate}",
                file=sys.stderr,
            )
    return resolved


def parse_web_xml(web_xml_path: Path) -> WebXmlConfig:
    """Parse web.xml and return discovered config paths.

    Paths are resolved relative to the web.xml parent directory.
    Missing files produce stderr warnings and are excluded from the result.
    """
    root = ET.parse(web_xml_path).getroot()
    web_xml_dir = web_xml_path.parent
    return WebXmlConfig(
        faces_config=_resolve_faces_config(root, web_xml_dir),
        spring_configs=_resolve_spring_configs(root, web_xml_dir),
    )
