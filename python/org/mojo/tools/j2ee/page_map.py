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
    -> portlet/@objectid
    -> portlet/@name
    -> portlet.xml init-param view path

Output (JSON):

  { "pages":       [ {"unique_name", "title", "portlets": [{"portlet_name", "view"}]} ],
    "collisions":  [ {"portlet_name", "views"} ],
    "unreadable":  [ "<path>" ] }

Pages with no portlet instances are omitted.  A view that portlet.xml does
not declare is the empty string.

A portlet-name is only unique within its WAR, so two WARs can claim the same
name.  The flat join keeps the first in sorted path order, and every
disagreement is reported under "collisions" rather than silently resolved.
An XML file that will not parse is tolerated -- a WEB-INF routinely holds
odd XML -- but is named under "unreadable", so a run in which every view is
empty can be explained instead of guessed at.

Usage:
    page-map --app-dir <dir> --portal-xml-dir <dir> [--output <file>]
             [--view-param <init-param-name>]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import NamedTuple, TypedDict
from xml.etree import ElementTree as ET

_DEFAULT_VIEW_PARAM = "com.ibm.faces.portlet.page.view"
_PORTLET_DESCRIPTOR = "portlet.xml"
_PAGE_TYPES = frozenset({"page", "staticpage"})

# A root that would not parse. Identity-compared, so it never collides with a real element.
_UNREADABLE = ET.Element("unreadable")


class PortletRef(TypedDict):
    portlet_name: str
    view: str


class Wire(TypedDict):
    from_portlet: str
    from_view: str
    event: str
    to_portlet: str
    to_view: str


class Page(TypedDict):
    unique_name: str
    title: str
    path: list[list[str]]
    portlets: list[PortletRef]
    wires: list[Wire]


class Collision(TypedDict):
    portlet_name: str
    views: list[str]


class PageMap(TypedDict):
    pages: list[Page]
    collisions: list[Collision]
    unreadable: list[str]


class ViewClaim(NamedTuple):
    """One WAR's claim about what view a portlet-name resolves to."""

    portlet_name: str
    view: str


class ParsedFile(NamedTuple):
    path: str
    root: ET.Element


def _local(tag: str) -> str:
    """Strip XML namespace: '{ns}local' -> 'local'."""
    return tag.split("}", 1)[-1]


def _iter(element: ET.Element, local_tag: str):
    return (child for child in element.iter() if _local(child.tag) == local_tag)


def _text(element: ET.Element, local_tag: str) -> str:
    """The first descendant with this local tag name, stripped; empty when there is none."""
    return next((child.text or "" for child in _iter(element, local_tag)), "").strip()


def _parsed(directory: Path, pattern: str) -> list[ParsedFile]:
    """Every match under directory, in sorted path order so the result never varies by run."""
    return [_parse(path) for path in sorted(directory.rglob(pattern))]


def _parse(path: Path) -> ParsedFile:
    try:
        return ParsedFile(str(path), ET.parse(path).getroot())
    except ET.ParseError:
        return ParsedFile(str(path), _UNREADABLE)


def _readable(files: list[ParsedFile]) -> list[ParsedFile]:
    return [file for file in files if file.root is not _UNREADABLE]


def _unreadable_paths(files: list[ParsedFile]) -> list[str]:
    return [file.path for file in files if file.root is _UNREADABLE]


def _view_of(portlet: ET.Element, view_param: str) -> str:
    return next(
        (
            _text(param, "value")
            for param in _iter(portlet, "init-param")
            if _text(param, "name") == view_param
        ),
        "",
    )


def _view_claims(descriptors: list[ParsedFile], view_param: str) -> list[ViewClaim]:
    return [
        ViewClaim(_text(portlet, "portlet-name"), _view_of(portlet, view_param))
        for descriptor in descriptors
        for portlet in _iter(descriptor.root, "portlet")
        if _text(portlet, "portlet-name")
    ]


def _portlet_views(claims: list[ViewClaim]) -> dict[str, str]:
    """First claim in sorted path order wins; see _collisions for the ones it overrode."""
    resolved: dict[str, str] = {}
    for claim in claims:
        resolved.setdefault(claim.portlet_name, claim.view)
    return resolved


def _collisions(claims: list[ViewClaim]) -> list[Collision]:
    """Names two WARs describe differently. Agreeing WARs are not a conflict."""
    claimed: dict[str, list[str]] = {}
    for claim in claims:
        claimed.setdefault(claim.portlet_name, [])
        if claim.view and claim.view not in claimed[claim.portlet_name]:
            claimed[claim.portlet_name].append(claim.view)
    return [
        Collision(portlet_name=name, views=sorted(views))
        for name, views in claimed.items()
        if len(views) > 1
    ]


def _portlet_view_map(app_dir: Path, view_param: str) -> dict[str, str]:
    """Walk app_dir for portlet.xml files; return portlet_name -> view (empty when undeclared)."""
    return _portlet_views(
        _view_claims(_readable(_parsed(app_dir, _PORTLET_DESCRIPTOR)), view_param)
    )


def _portlets_on(
    page: ET.Element, names_by_objectid: dict[str, str], portlet_view: dict[str, str]
) -> list[PortletRef]:
    return [
        PortletRef(portlet_name=name, view=portlet_view.get(name, ""))
        for name in (
            names_by_objectid.get(instance.get("portletref", ""), "")
            for instance in _iter(page, "portletinstance")
        )
        if name
    ]


def _names_by_objectid(root: ET.Element) -> dict[str, str]:
    return {
        element.get("objectid", ""): element.get("name", "")
        for element in _iter(root, "portlet")
        if element.get("objectid", "") and element.get("name", "")
    }


def _instances_by_objectid(
    root: ET.Element, names_by_objectid: dict[str, str]
) -> dict[str, str]:
    """portletinstance/@objectid -> portlet name (via portletref -> objectid -> name)."""
    return {
        el.get("objectid", ""): names_by_objectid.get(el.get("portletref", ""), "")
        for el in _iter(root, "portletinstance")
        if el.get("objectid", "")
    }


def _strip_event(raw: str) -> str:
    """'publish.{ns}sendRegNoEvent' -> 'sendRegNoEvent'"""
    part = raw.split("}", 1)[-1] if "}" in raw else raw
    return part.split(".")[-1] if "." in part else part


def _wires_in(
    root: ET.Element,
    instances_by_objectid: dict[str, str],
    portlet_view: dict[str, str],
) -> list[Wire]:
    wires = []
    for wire in _iter(root, "cross-page-wire"):
        src = instances_by_objectid.get(wire.get("source-portletinstanceref", ""), "")
        tgt = instances_by_objectid.get(wire.get("target-portletinstanceref", ""), "")
        event = _strip_event(wire.get("source-property", ""))
        if src and tgt and event:
            wires.append(
                Wire(
                    from_portlet=src,
                    from_view=portlet_view.get(src, ""),
                    event=event,
                    to_portlet=tgt,
                    to_view=portlet_view.get(tgt, ""),
                )
            )
    return wires


def _ancestor_titles(roots: list[ET.Element]) -> dict[str, list[list[str]]]:
    """objectid -> ancestor title-chain (root-first, excluding the node itself).

    Each level of the chain is a list of every distinct non-empty title seen for
    that ancestor's objectid across all files -- ordinarily exactly one, but more
    when two subtree exports genuinely disagree on a node's label. Which variant is
    "correct" is left to the caller; recording both rather than silently picking one
    loses no information.

    Portal subtree exports commonly re-declare an ancestor via a locate-only stub
    (no title, no content-parentref) so the file is self-contained without
    re-exporting a node it doesn't own; such a stub never registers a title, and
    never overrides an already-known content-parentref (0 real conflicts have ever
    been observed there, unlike titles).

    Accepts multiple roots so the parent chain can be resolved across files.
    """
    titles_by_id: dict[str, list[str]] = {}
    parent_by_id: dict[str, str] = {}
    for root in roots:
        for node in _iter(root, "content-node"):
            oid = node.get("objectid", "")
            if not oid:
                continue
            parent_by_id.setdefault(oid, "")
            title = _text(node, "title")
            if title:
                variants = titles_by_id.setdefault(oid, [])
                if title not in variants:
                    variants.append(title)
            parent = node.get("content-parentref", "")
            if parent and not parent_by_id.get(oid):
                parent_by_id[oid] = parent

    def _ancestors(oid: str) -> list[list[str]]:
        parts: list[list[str]] = []
        current = parent_by_id.get(oid, "")
        while current:
            variants = titles_by_id.get(current, [])
            if variants:
                parts.append(variants)
            current = parent_by_id.get(current, "")
        parts.reverse()
        return parts

    return {oid: _ancestors(oid) for oid in parent_by_id}


def _pages_in(
    root: ET.Element,
    portlet_view: dict[str, str],
    ancestors: dict[str, list[list[str]]],
) -> list[Page]:
    names_by_objectid = _names_by_objectid(root)
    instances_by_objectid = _instances_by_objectid(root, names_by_objectid)
    wires = _wires_in(root, instances_by_objectid, portlet_view)
    pages = []
    for node in _iter(root, "content-node"):
        if node.get("type", "") not in _PAGE_TYPES:
            continue
        portlets = _portlets_on(node, names_by_objectid, portlet_view)
        if not portlets:
            continue
        oid = node.get("objectid", "")
        portlet_names = {p["portlet_name"] for p in portlets}
        pages.append(
            Page(
                unique_name=node.get("uniquename", ""),
                title=_text(node, "title"),
                path=ancestors.get(oid, []),
                portlets=portlets,
                wires=[
                    w
                    for w in wires
                    if w["from_portlet"] in portlet_names
                    or w["to_portlet"] in portlet_names
                ],
            )
        )
    return pages


def _parse_portal_xml(
    xml_file: Path,
    portlet_view: dict[str, str],
    ancestors: dict[str, list[list[str]]] | None = None,
) -> list[Page]:
    """Parse one XMLAccess export file; return its page entries."""
    parsed = _parse(xml_file)
    return (
        []
        if parsed.root is _UNREADABLE
        else _pages_in(parsed.root, portlet_view, ancestors or {})
    )


def page_map(
    app_dir: Path,
    portal_xml_dir: Path,
    view_param: str = _DEFAULT_VIEW_PARAM,
) -> PageMap:
    descriptors = _parsed(app_dir, _PORTLET_DESCRIPTOR)
    exports = _parsed(portal_xml_dir, "*.xml")
    claims = _view_claims(_readable(descriptors), view_param)
    portlet_view = _portlet_views(claims)
    readable_exports = _readable(exports)
    ancestors = _ancestor_titles([e.root for e in readable_exports])
    return PageMap(
        pages=[
            page
            for export in readable_exports
            for page in _pages_in(export.root, portlet_view, ancestors)
        ],
        collisions=_collisions(claims),
        unreadable=_unreadable_paths(descriptors) + _unreadable_paths(exports),
    )


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Resolve WebSphere Portal pages to their JSF view files.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--app-dir",
        required=True,
        metavar="DIR",
        help="Root directory scanned recursively for portlet.xml files.",
    )
    parser.add_argument(
        "--portal-xml-dir",
        required=True,
        metavar="DIR",
        help="Directory containing WebSphere Portal XMLAccess export XML files.",
    )
    parser.add_argument(
        "--view-param",
        default=_DEFAULT_VIEW_PARAM,
        metavar="NAME",
        help=f"init-param name holding the JSF view path (default: {_DEFAULT_VIEW_PARAM}).",
    )
    parser.add_argument(
        "--output",
        metavar="FILE",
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
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(text, encoding="utf-8")
        print(f"Written to {args.output}", file=sys.stderr)
    else:
        print(text)
