"""Tests for page_map."""

import json
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest

from org.mojo.tools.j2ee.page_map import (
    ViewClaim,
    _ancestor_titles,
    _collisions,
    _parse_portal_xml,
    _portlet_view_map,
    _portlet_views,
    main,
    page_map,
)

# ---------------------------------------------------------------------------
# Fixtures
# ---------------------------------------------------------------------------

PORTLET_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<portlet-app version="2.0">
  <portlet>
    <portlet-name>SearchPortlet</portlet-name>
    <portlet-class>com.example.SearchPortlet</portlet-class>
    <init-param>
      <name>com.ibm.faces.portlet.page.view</name>
      <value>/SearchView.xhtml</value>
    </init-param>
  </portlet>
  <portlet>
    <portlet-name>ResultsPortlet</portlet-name>
    <portlet-class>com.example.ResultsPortlet</portlet-class>
    <init-param>
      <name>com.ibm.faces.portlet.page.view</name>
      <value>/ResultsView.xhtml</value>
    </init-param>
  </portlet>
  <portlet>
    <portlet-name>NoViewPortlet</portlet-name>
    <portlet-class>com.example.NoViewPortlet</portlet-class>
  </portlet>
</portlet-app>
"""

PORTAL_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<request>
  <portal action="locate">
    <web-app action="locate" uid="example.webmod">
      <portlet-app action="locate" name="example">
        <portlet action="locate" name="SearchPortlet"  objectid="Z3_AAA"/>
        <portlet action="locate" name="ResultsPortlet" objectid="Z3_BBB"/>
      </portlet-app>
    </web-app>
    <content-node action="update" type="staticpage" uniquename="searchPage">
      <localedata locale="en"><title>Search</title></localedata>
      <component type="container">
        <component type="control">
          <portletinstance portletref="Z3_AAA"/>
        </component>
      </component>
    </content-node>
    <content-node action="update" type="staticpage" uniquename="resultsPage">
      <localedata locale="en"><title>Results</title></localedata>
      <component type="container">
        <component type="control">
          <portletinstance portletref="Z3_BBB"/>
        </component>
      </component>
    </content-node>
  </portal>
</request>
"""


@pytest.fixture()
def app_dir(tmp_path: Path) -> Path:
    d = tmp_path / "app" / "WEB-INF"
    d.mkdir(parents=True)
    (d / "portlet.xml").write_text(PORTLET_XML)
    return tmp_path / "app"


@pytest.fixture()
def portal_dir(tmp_path: Path) -> Path:
    d = tmp_path / "portal"
    d.mkdir()
    (d / "pages.xml").write_text(PORTAL_XML)
    return d


# ---------------------------------------------------------------------------
# _portlet_view_map
# ---------------------------------------------------------------------------


def test_portlet_view_map_extracts_views(app_dir: Path) -> None:
    m = _portlet_view_map(app_dir, "com.ibm.faces.portlet.page.view")
    assert m["SearchPortlet"] == "/SearchView.xhtml"
    assert m["ResultsPortlet"] == "/ResultsView.xhtml"


def test_portlet_view_map_empty_view_for_missing_param(app_dir: Path) -> None:
    m = _portlet_view_map(app_dir, "com.ibm.faces.portlet.page.view")
    assert (
        m["NoViewPortlet"] == ""
    ), "an unresolved view is the empty string, never None"


def test_portlet_view_map_custom_param(tmp_path: Path) -> None:
    xml = """\
<?xml version="1.0" encoding="UTF-8"?>
<portlet-app version="2.0">
  <portlet>
    <portlet-name>CustomPortlet</portlet-name>
    <portlet-class>com.example.Custom</portlet-class>
    <init-param>
      <name>my.view.param</name>
      <value>/CustomView.jsp</value>
    </init-param>
  </portlet>
</portlet-app>
"""
    d = tmp_path / "WEB-INF"
    d.mkdir()
    (d / "portlet.xml").write_text(xml)
    m = _portlet_view_map(tmp_path, "my.view.param")
    assert m["CustomPortlet"] == "/CustomView.jsp"


def test_portlet_view_map_scans_recursively(tmp_path: Path) -> None:
    for sub in ("modA", "modB"):
        d = tmp_path / sub / "WEB-INF"
        d.mkdir(parents=True)
        (d / "portlet.xml").write_text(
            f'<portlet-app version="2.0">'
            f"<portlet><portlet-name>Portlet{sub}</portlet-name>"
            f"<portlet-class>c</portlet-class>"
            f"<init-param><name>com.ibm.faces.portlet.page.view</name>"
            f"<value>/{sub}View.xhtml</value></init-param>"
            f"</portlet></portlet-app>"
        )
    m = _portlet_view_map(tmp_path, "com.ibm.faces.portlet.page.view")
    assert m["PortletmodA"] == "/modAView.xhtml"
    assert m["PortletmodB"] == "/modBView.xhtml"


# ---------------------------------------------------------------------------
# _parse_portal_xml
# ---------------------------------------------------------------------------


def test_parse_portal_xml_maps_page_to_portlets(tmp_path: Path) -> None:
    f = tmp_path / "pages.xml"
    f.write_text(PORTAL_XML)
    portlet_view = {
        "SearchPortlet": "/SearchView.xhtml",
        "ResultsPortlet": "/ResultsView.xhtml",
    }
    pages = _parse_portal_xml(f, portlet_view)
    assert len(pages) == 2
    search = next(p for p in pages if p["unique_name"] == "searchPage")
    assert search["title"] == "Search"
    assert search["portlets"][0]["portlet_name"] == "SearchPortlet"
    assert search["portlets"][0]["view"] == "/SearchView.xhtml"


def test_parse_portal_xml_empty_view_for_unknown_portlet(tmp_path: Path) -> None:
    xml = """\
<?xml version="1.0" encoding="UTF-8"?>
<request><portal action="locate">
  <web-app action="locate" uid="x">
    <portlet-app action="locate" name="x">
      <portlet action="locate" name="GhostPortlet" objectid="Z3_G"/>
    </portlet-app>
  </web-app>
  <content-node action="update" type="staticpage" uniquename="ghostPage">
    <localedata locale="en"><title>Ghost</title></localedata>
    <component type="control"><portletinstance portletref="Z3_G"/></component>
  </content-node>
</portal></request>
"""
    f = tmp_path / "ghost.xml"
    f.write_text(xml)
    pages = _parse_portal_xml(f, {})
    assert pages[0]["portlets"][0]["view"] == ""


def test_parse_portal_xml_omits_pages_without_portlets(tmp_path: Path) -> None:
    xml = """\
<?xml version="1.0" encoding="UTF-8"?>
<request><portal action="locate">
  <content-node action="update" type="staticpage" uniquename="emptyPage">
    <localedata locale="en"><title>Empty</title></localedata>
  </content-node>
</portal></request>
"""
    f = tmp_path / "empty.xml"
    f.write_text(xml)
    assert _parse_portal_xml(f, {}) == []


def test_parse_portal_xml_ignores_non_staticpage_nodes(tmp_path: Path) -> None:
    xml = """\
<?xml version="1.0" encoding="UTF-8"?>
<request><portal action="locate">
  <web-app action="locate" uid="x">
    <portlet-app action="locate" name="x">
      <portlet action="locate" name="P" objectid="Z3_X"/>
    </portlet-app>
  </web-app>
  <content-node action="update" type="label" uniquename="labelNode">
    <component type="control"><portletinstance portletref="Z3_X"/></component>
  </content-node>
</portal></request>
"""
    f = tmp_path / "label.xml"
    f.write_text(xml)
    assert _parse_portal_xml(f, {"P": "/P.xhtml"}) == []


def test_parse_portal_xml_includes_type_page_nodes(tmp_path: Path) -> None:
    """Real WebSphere Portal exports use type="page" for many genuine, portlet-backed
    pages -- not only type="staticpage". Both must resolve; only unbacked nodes
    (type="label", pure navigation folders with no portlet instances of their own)
    are excluded."""
    xml = """\
<?xml version="1.0" encoding="UTF-8"?>
<request><portal action="locate">
  <web-app action="locate" uid="x">
    <portlet-app action="locate" name="x">
      <portlet action="locate" name="P" objectid="Z3_X"/>
    </portlet-app>
  </web-app>
  <content-node action="update" type="page" uniquename="typedPage">
    <localedata locale="en"><title>Typed Page</title></localedata>
    <component type="control"><portletinstance portletref="Z3_X"/></component>
  </content-node>
</portal></request>
"""
    f = tmp_path / "page.xml"
    f.write_text(xml)
    pages = _parse_portal_xml(f, {"P": "/P.xhtml"})
    assert len(pages) == 1
    assert pages[0]["unique_name"] == "typedPage"
    assert pages[0]["portlets"][0]["view"] == "/P.xhtml"


def test_parse_portal_xml_skips_malformed_xml(tmp_path: Path) -> None:
    f = tmp_path / "bad.xml"
    f.write_text("not xml at all <<<")
    assert _parse_portal_xml(f, {}) == []


# ---------------------------------------------------------------------------
# page_map (integration)
# ---------------------------------------------------------------------------


def test_page_map_full(app_dir: Path, portal_dir: Path) -> None:
    result = page_map(app_dir, portal_dir)
    pages = result["pages"]
    assert len(pages) == 2
    names = {p["unique_name"] for p in pages}
    assert names == {"searchPage", "resultsPage"}


def test_page_map_multiple_portal_files(tmp_path: Path, app_dir: Path) -> None:
    portal_dir = tmp_path / "portal"
    portal_dir.mkdir()
    for name, portlet_name, oid, view_name in [
        ("fileA", "SearchPortlet", "Z3_S", "searchPage"),
        ("fileB", "ResultsPortlet", "Z3_R", "resultsPage"),
    ]:
        (portal_dir / f"{name}.xml").write_text(f"""\
<?xml version="1.0" encoding="UTF-8"?>
<request><portal action="locate">
  <web-app action="locate" uid="{name}">
    <portlet-app action="locate" name="{name}">
      <portlet action="locate" name="{portlet_name}" objectid="{oid}"/>
    </portlet-app>
  </web-app>
  <content-node action="update" type="staticpage" uniquename="{view_name}">
    <localedata locale="en"><title>{view_name}</title></localedata>
    <component type="control"><portletinstance portletref="{oid}"/></component>
  </content-node>
</portal></request>
""")
    result = page_map(app_dir, portal_dir)
    assert len(result["pages"]) == 2


# ---------------------------------------------------------------------------
# Namespaces -- the only reason the _local helpers exist, and real portlet.xml
# always carries a default namespace.
# ---------------------------------------------------------------------------

NAMESPACED_PORTLET_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<portlet-app xmlns="http://java.sun.com/xml/ns/portlet/portlet-app_2_0.xsd" version="2.0">
  <portlet>
    <portlet-name>NsPortlet</portlet-name>
    <init-param>
      <name>com.ibm.faces.portlet.page.view</name>
      <value>/NsView.xhtml</value>
    </init-param>
  </portlet>
</portlet-app>
"""

NAMESPACED_PORTAL_XML = """\
<?xml version="1.0" encoding="UTF-8"?>
<request xmlns="http://www.ibm.com/xmlns/prod/websphere/portal/v6.0/xmlaccess">
  <portal action="locate">
    <portlet action="locate" name="NsPortlet" objectid="Z3_NS"/>
    <content-node action="update" type="staticpage" uniquename="nsPage">
      <localedata locale="en"><title>Ns</title></localedata>
      <portletinstance portletref="Z3_NS"/>
    </content-node>
  </portal>
</request>
"""


def test_a_namespaced_portlet_xml_still_yields_its_views(tmp_path: Path) -> None:
    web_inf = tmp_path / "war" / "WEB-INF"
    web_inf.mkdir(parents=True)
    (web_inf / "portlet.xml").write_text(NAMESPACED_PORTLET_XML)

    assert _portlet_view_map(tmp_path, "com.ibm.faces.portlet.page.view") == {
        "NsPortlet": "/NsView.xhtml"
    }


def test_a_namespaced_portal_export_still_maps_pages(tmp_path: Path) -> None:
    export = tmp_path / "pages.xml"
    export.write_text(NAMESPACED_PORTAL_XML)

    pages = _parse_portal_xml(export, {"NsPortlet": "/NsView.xhtml"})

    assert pages == [
        {
            "unique_name": "nsPage",
            "title": "Ns",
            "path": [],
            "portlets": [{"portlet_name": "NsPortlet", "view": "/NsView.xhtml"}],
            "wires": [],
        }
    ]


# ---------------------------------------------------------------------------
# One portlet-name in two WARs: deterministic, and reported rather than lost
# ---------------------------------------------------------------------------


def _two_wars(root: Path, first_view: str, second_view: str) -> Path:
    for war, view in (("alpha", first_view), ("beta", second_view)):
        web_inf = root / war / "WEB-INF"
        web_inf.mkdir(parents=True)
        (web_inf / "portlet.xml").write_text(
            NAMESPACED_PORTLET_XML.replace("NsPortlet", "SharedPortlet").replace(
                "/NsView.xhtml", view
            )
        )
    return root


def test_one_portlet_name_claimed_by_two_wars_is_reported(tmp_path: Path) -> None:
    result = page_map(
        _two_wars(tmp_path / "app", "/FromAlpha.xhtml", "/FromBeta.xhtml"),
        tmp_path / "empty-portal",
    )

    assert result["collisions"] == [
        {
            "portlet_name": "SharedPortlet",
            "views": ["/FromAlpha.xhtml", "/FromBeta.xhtml"],
        }
    ], "two WARs claiming one name with different views is a fact the caller needs"


def test_the_view_chosen_for_a_collision_is_the_first_in_sorted_order(
    tmp_path: Path,
) -> None:
    # alpha sorts before beta, so alpha's view wins whatever order the filesystem walks in.
    views = _portlet_view_map(
        _two_wars(tmp_path / "app", "/FromAlpha.xhtml", "/FromBeta.xhtml"),
        "com.ibm.faces.portlet.page.view",
    )
    assert views["SharedPortlet"] == "/FromAlpha.xhtml"


def test_one_name_with_one_view_in_two_wars_is_not_a_collision(tmp_path: Path) -> None:
    result = page_map(
        _two_wars(tmp_path / "app", "/Same.xhtml", "/Same.xhtml"),
        tmp_path / "no-portal",
    )
    assert result["collisions"] == [], "agreeing WARs are not a conflict"


# ---------------------------------------------------------------------------
# Unreadable XML is tolerated but named
# ---------------------------------------------------------------------------


def test_an_unreadable_portlet_xml_is_named_in_the_output(tmp_path: Path) -> None:
    web_inf = tmp_path / "app" / "war" / "WEB-INF"
    web_inf.mkdir(parents=True)
    (web_inf / "portlet.xml").write_text("<portlet-app><unclosed>")

    result = page_map(tmp_path / "app", tmp_path / "portal")

    assert result["unreadable"] == [
        str(web_inf / "portlet.xml")
    ], "every view being empty must be explainable, not mysterious"


def test_an_unreadable_portal_export_is_named_in_the_output(tmp_path: Path) -> None:
    portal = tmp_path / "portal"
    portal.mkdir()
    broken = portal / "pages.xml"
    broken.write_text("<request><unclosed>")

    result = page_map(tmp_path / "app", portal)

    assert result["unreadable"] == [str(broken)]
    assert result["pages"] == []


def test_a_readable_run_names_nothing_unreadable(
    app_dir: Path, portal_dir: Path
) -> None:
    assert page_map(app_dir, portal_dir)["unreadable"] == []


# ---------------------------------------------------------------------------
# Purity
# ---------------------------------------------------------------------------


def test_collisions_does_not_mutate_input() -> None:
    claims = [ViewClaim("A", "/one.xhtml"), ViewClaim("A", "/two.xhtml")]
    before = list(claims)
    _collisions(claims)
    assert claims == before


def test_portlet_views_does_not_mutate_input() -> None:
    claims = [ViewClaim("A", "/one.xhtml"), ViewClaim("B", "")]
    before = list(claims)
    _portlet_views(claims)
    assert claims == before


# ---------------------------------------------------------------------------
# main() -- the console-script entry point
# ---------------------------------------------------------------------------


def test_main_writes_the_map_as_json_to_stdout(
    app_dir: Path, portal_dir: Path, monkeypatch, capsys
) -> None:
    monkeypatch.setattr(
        "sys.argv",
        ["page-map", "--app-dir", str(app_dir), "--portal-xml-dir", str(portal_dir)],
    )
    main()

    emitted = json.loads(capsys.readouterr().out)
    assert {p["unique_name"] for p in emitted["pages"]} == {"searchPage", "resultsPage"}


def test_main_writes_to_the_output_file_when_asked(
    app_dir: Path, portal_dir: Path, tmp_path: Path, monkeypatch
) -> None:
    out = tmp_path / "map.json"
    monkeypatch.setattr(
        "sys.argv",
        [
            "page-map",
            "--app-dir",
            str(app_dir),
            "--portal-xml-dir",
            str(portal_dir),
            "--output",
            str(out),
        ],
    )
    main()

    assert len(json.loads(out.read_text())["pages"]) == 2


def test_main_honours_a_custom_view_param(
    portal_dir: Path, tmp_path: Path, monkeypatch, capsys
) -> None:
    web_inf = tmp_path / "app" / "WEB-INF"
    web_inf.mkdir(parents=True)
    (web_inf / "portlet.xml").write_text(
        NAMESPACED_PORTLET_XML.replace("NsPortlet", "SearchPortlet").replace(
            "com.ibm.faces.portlet.page.view", "my.own.view"
        )
    )
    monkeypatch.setattr(
        "sys.argv",
        [
            "page-map",
            "--app-dir",
            str(tmp_path / "app"),
            "--portal-xml-dir",
            str(portal_dir),
            "--view-param",
            "my.own.view",
        ],
    )
    main()

    emitted = json.loads(capsys.readouterr().out)
    search = next(p for p in emitted["pages"] if p["unique_name"] == "searchPage")
    assert search["portlets"][0]["view"] == "/NsView.xhtml"


# ---------------------------------------------------------------------------
# _ancestor_titles -- locate-only stubs never clobber a real title, and
# genuinely conflicting real titles are both preserved rather than one
# being silently discarded
# ---------------------------------------------------------------------------


def test_ancestor_titles_survives_a_later_locate_stub_for_the_same_ancestor() -> None:
    """Subtree exports commonly re-declare their ancestor chain as locate-only stubs
    (no title, no content-parentref) so the file is self-contained without
    re-exporting a node it doesn't own. A stub for an objectid whose real definition
    was already seen elsewhere must never blank out that real title."""
    real = ET.fromstring(
        '<request><portal action="locate">'
        '<content-node action="update" objectid="PARENT">'
        '<localedata locale="en"><title>Parent Section</title></localedata>'
        "</content-node>"
        "</portal></request>"
    )
    child = ET.fromstring(
        '<request><portal action="locate">'
        '<content-node action="update" objectid="CHILD" content-parentref="PARENT">'
        '<localedata locale="en"><title>Child Section</title></localedata>'
        "</content-node>"
        "</portal></request>"
    )
    stub = ET.fromstring(
        '<request><portal action="locate">'
        '<content-node action="locate" objectid="PARENT"/>'
        "</portal></request>"
    )

    result = _ancestor_titles([real, child, stub])
    assert result["CHILD"] == [["Parent Section"]]


def test_ancestor_titles_preserves_both_variants_when_titles_genuinely_conflict() -> (
    None
):
    """Two different subtree exports occasionally give the same objectid genuinely
    different real titles (both action="update", neither a stub). Silently picking
    one is an arbitrary, sort-order-dependent decision -- both are recorded instead,
    deferring the choice to whoever consumes this."""
    def_a = ET.fromstring(
        '<request><portal action="locate">'
        '<content-node action="update" objectid="PARENT">'
        '<localedata locale="en"><title>Variant A Title</title></localedata>'
        "</content-node>"
        "</portal></request>"
    )
    def_b = ET.fromstring(
        '<request><portal action="locate">'
        '<content-node action="update" objectid="PARENT">'
        '<localedata locale="en"><title>Variant B Title</title></localedata>'
        "</content-node>"
        "</portal></request>"
    )
    child = ET.fromstring(
        '<request><portal action="locate">'
        '<content-node action="update" objectid="CHILD" content-parentref="PARENT">'
        '<localedata locale="en"><title>Child Page</title></localedata>'
        "</content-node>"
        "</portal></request>"
    )

    result = _ancestor_titles([def_a, def_b, child])
    assert result["CHILD"] == [["Variant A Title", "Variant B Title"]]
