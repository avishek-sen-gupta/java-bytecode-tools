"""Tests for page_map."""
import json
from pathlib import Path

import pytest

from org.mojo.tools.j2ee.page_map import _portlet_view_map, _parse_portal_xml, page_map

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


def test_portlet_view_map_null_for_missing_param(app_dir: Path) -> None:
    m = _portlet_view_map(app_dir, "com.ibm.faces.portlet.page.view")
    assert m["NoViewPortlet"] is None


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
            f'<portlet><portlet-name>Portlet{sub}</portlet-name>'
            f'<portlet-class>c</portlet-class>'
            f'<init-param><name>com.ibm.faces.portlet.page.view</name>'
            f'<value>/{sub}View.xhtml</value></init-param>'
            f'</portlet></portlet-app>'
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
    portlet_view = {"SearchPortlet": "/SearchView.xhtml", "ResultsPortlet": "/ResultsView.xhtml"}
    pages = _parse_portal_xml(f, portlet_view)
    assert len(pages) == 2
    search = next(p for p in pages if p["unique_name"] == "searchPage")
    assert search["title"] == "Search"
    assert search["portlets"][0]["portlet_name"] == "SearchPortlet"
    assert search["portlets"][0]["view"] == "/SearchView.xhtml"


def test_parse_portal_xml_null_view_for_unknown_portlet(tmp_path: Path) -> None:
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
    assert pages[0]["portlets"][0]["view"] is None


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
        ("fileA", "SearchPortlet",  "Z3_S", "searchPage"),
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
