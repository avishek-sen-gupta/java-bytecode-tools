"""page-map — resolve WebSphere Portal pages to their JSF view files.

Combines two XML sources:

  portlet.xml   One per portlet WAR (WEB-INF/portlet.xml).  Maps each
                portlet-name to the JSF view declared via the init-param
                whose name equals --view-param.

  XMLAccess     WebSphere Portal page-export files.  Each file encodes a
                page subtree: content-node (staticpage) elements contain
                portletinstance placements whose portletref object-IDs
                resolve back to portlet names in the same file.

The join:
  portletinstance/@portletref
    → portlet/@objectid
    → portlet/@name
    → portlet.xml init-param view path

Output (JSON):

  { "pages": [
      { "unique_name": "...",
        "title":       "...",
        "portlets": [
          { "portlet_name": "...", "view": "..." }
        ] }
    ] }

Pages with no portlet instances are omitted.  Portlets whose view cannot
be resolved from portlet.xml appear with a null view.

Usage:
    page-map --app-dir <dir> --portal-xml-dir <dir> [--output <file>]
             [--view-param <init-param-name>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from xml.etree import ElementTree as ET

_DEFAULT_VIEW_PARAM = "com.ibm.faces.portlet.page.view"


# ---------------------------------------------------------------------------
# Namespace-agnostic XML helpers
# ---------------------------------------------------------------------------

def _local(tag: str) -> str:
    """Strip XML namespace: '{ns}local' → 'local'."""
    return tag.split("}", 1)[-1] if "}" in tag else tag


def _iter(el: ET.Element, local_tag: str):
    """Iterate over all descendants whose local tag name equals local_tag."""
    return (c for c in el.iter() if _local(c.tag) == local_tag)


def _find(el: ET.Element, local_tag: str) -> ET.Element | None:
    """First direct or indirect child with the given local tag."""
    return next(_iter(el, local_tag), None)


# ---------------------------------------------------------------------------
# portlet.xml parsing  →  portlet_name → view
# ---------------------------------------------------------------------------

def _portlet_view_map(app_dir: Path, view_param: str) -> dict[str, str | None]:
    """Walk app_dir for portlet.xml files; return portlet_name → view (or None)."""
    result: dict[str, str | None] = {}
    for descriptor in app_dir.rglob("portlet.xml"):
        try:
            root = ET.parse(descriptor).getroot()
        except ET.ParseError:
            continue
        for portlet in _iter(root, "portlet"):
            name_el = _find(portlet, "portlet-name")
            if name_el is None or not name_el.text:
                continue
            view: str | None = None
            for ip in _iter(portlet, "init-param"):
                n = _find(ip, "name")
                v = _find(ip, "value")
                if n is not None and n.text and n.text.strip() == view_param:
                    view = v.text.strip() if v is not None and v.text else None
                    break
            result[name_el.text.strip()] = view
    return result


# ---------------------------------------------------------------------------
# XMLAccess parsing  →  pages with portlet names
# ---------------------------------------------------------------------------

def _parse_portal_xml(
    xml_file: Path,
    portlet_view: dict[str, str | None],
) -> list[dict]:
    """Parse one XMLAccess export file; return page entries."""
    try:
        root = ET.parse(xml_file).getroot()
    except ET.ParseError:
        return []

    # objectid → portlet_name from <portlet action="locate" name="..." objectid="..."/>
    objectid_to_name: dict[str, str] = {}
    for el in _iter(root, "portlet"):
        oid = el.get("objectid", "")
        name = el.get("name", "")
        if oid and name:
            objectid_to_name[oid] = name

    pages = []
    for cn in _iter(root, "content-node"):
        if cn.get("type") != "staticpage":
            continue
        unique_name = cn.get("uniquename") or None
        title_el = _find(cn, "title")
        title = title_el.text.strip() if title_el is not None and title_el.text else None

        portlets = []
        for pi in _iter(cn, "portletinstance"):
            ref = pi.get("portletref", "")
            portlet_name = objectid_to_name.get(ref)
            if portlet_name is None:
                continue
            portlets.append({
                "portlet_name": portlet_name,
                "view": portlet_view.get(portlet_name),
            })

        if portlets:
            pages.append({
                "unique_name": unique_name,
                "title": title,
                "portlets": portlets,
            })

    return pages


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------

def page_map(
    app_dir: Path,
    portal_xml_dir: Path,
    view_param: str = _DEFAULT_VIEW_PARAM,
) -> dict:
    portlet_view = _portlet_view_map(app_dir, view_param)
    pages: list[dict] = []
    for xml_file in sorted(portal_xml_dir.rglob("*.xml")):
        pages.extend(_parse_portal_xml(xml_file, portlet_view))
    return {"pages": pages}


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Resolve WebSphere Portal pages to their JSF view files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--app-dir", required=True, metavar="DIR",
        help="Root directory scanned recursively for portlet.xml files.",
    )
    parser.add_argument(
        "--portal-xml-dir", required=True, metavar="DIR",
        help="Directory containing WebSphere Portal XMLAccess export XML files.",
    )
    parser.add_argument(
        "--view-param", default=_DEFAULT_VIEW_PARAM, metavar="NAME",
        help=f"init-param name holding the JSF view path (default: {_DEFAULT_VIEW_PARAM}).",
    )
    parser.add_argument(
        "--output", metavar="FILE",
        help="Write JSON to this file instead of stdout.",
    )
    args = parser.parse_args()

    result = page_map(
        Path(args.app_dir),
        Path(args.portal_xml_dir),
        view_param=args.view_param,
    )
    text = json.dumps(result, indent=2)
    if args.output:
        Path(args.output).write_text(text, encoding="utf-8")
        print(f"Written to {args.output}", file=sys.stderr)
    else:
        print(text)
