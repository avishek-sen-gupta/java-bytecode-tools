package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertNotNull;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;
import picocli.CommandLine.ParseResult;

class PageMapCommandTest {

  private static final String FAKE_CP = "/tmp/fake";

  // language=xml
  private static final String PORTLET_XML =
      """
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
      </portlet-app>
      """;

  // language=xml  — mirrors the WebSphere Portal XMLAccess export structure
  private static final String PORTAL_XML =
      """
      <?xml version="1.0" encoding="UTF-8"?>
      <request>
        <portal action="locate">
          <web-app action="locate" uid="example.webmod">
            <portlet-app action="locate" name="example">
              <portlet action="locate" domain="rel" name="SearchPortlet"  objectid="Z3_AAA"/>
              <portlet action="locate" domain="rel" name="ResultsPortlet" objectid="Z3_BBB"/>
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
      """;

  // ---------------------------------------------------------------------------
  // CLI wiring
  // ---------------------------------------------------------------------------

  @Test
  void listedInUsage() {
    String usage = new CommandLine(new CLI()).getUsageMessage();
    assertTrue(usage.contains("page-map"), usage);
  }

  @Test
  void portletMapNotListedInUsage() {
    String usage = new CommandLine(new CLI()).getUsageMessage();
    assertTrue(!usage.contains("portlet-map"), usage);
  }

  @Test
  void parsesRequiredOptions() {
    ParseResult pr =
        new CommandLine(new CLI())
            .parseArgs(
                FAKE_CP,
                "page-map",
                "--app-dir", "/tmp/app",
                "--portal-xml-dir", "/tmp/portal");
    PageMapCommand cmd = (PageMapCommand) pr.subcommand().commandSpec().userObject();
    assertEquals(Path.of("/tmp/app"), cmd.appDirs.get(0));
    assertEquals(Path.of("/tmp/portal"), cmd.portalXmlDir);
    assertEquals("com.ibm.faces.portlet.page.view", cmd.viewParam);
  }

  // ---------------------------------------------------------------------------
  // Functional behaviour
  // ---------------------------------------------------------------------------

  @Test
  void mapsPageToPortletsAndViews(@TempDir Path tmp) throws Exception {
    setup(tmp);
    JsonNode result = run(tmp);

    JsonNode pages = result.get("pages");
    assertEquals(2, pages.size());

    JsonNode search = findPage(pages, "searchPage");
    assertEquals("Search", search.get("title").asText());
    assertEquals(1, search.get("portlets").size());
    assertEquals("SearchPortlet", search.get("portlets").get(0).get("portlet_name").asText());
    assertEquals("/SearchView.xhtml", search.get("portlets").get(0).get("view").asText());

    JsonNode results = findPage(pages, "resultsPage");
    assertEquals("/ResultsView.xhtml", results.get("portlets").get(0).get("view").asText());
  }

  @Test
  void portletWithNoViewHasNullView(@TempDir Path tmp) throws Exception {
    // Portlet declared in portal XML but absent from any portlet.xml → view is null
    String portalXml =
        """
        <?xml version="1.0" encoding="UTF-8"?>
        <request>
          <portal action="locate">
            <web-app action="locate" uid="x.webmod">
              <portlet-app action="locate" name="x">
                <portlet action="locate" name="GhostPortlet" objectid="Z3_GHO"/>
              </portlet-app>
            </web-app>
            <content-node action="update" type="staticpage" uniquename="ghostPage">
              <localedata locale="en"><title>Ghost</title></localedata>
              <component type="container">
                <component type="control">
                  <portletinstance portletref="Z3_GHO"/>
                </component>
              </component>
            </content-node>
          </portal>
        </request>
        """;
    Files.createDirectories(tmp.resolve("app/WEB-INF"));
    Files.writeString(tmp.resolve("app/WEB-INF/portlet.xml"), PORTLET_XML);
    Files.createDirectories(tmp.resolve("portal"));
    Files.writeString(tmp.resolve("portal/page.xml"), portalXml);

    JsonNode result = run(tmp);
    JsonNode portlet = findPage(result.get("pages"), "ghostPage").get("portlets").get(0);
    assertEquals("GhostPortlet", portlet.get("portlet_name").asText());
    assertTrue(portlet.get("view").isNull());
  }

  @Test
  void pagesWithNoPortletInstancesAreOmitted(@TempDir Path tmp) throws Exception {
    String portalXml =
        """
        <?xml version="1.0" encoding="UTF-8"?>
        <request>
          <portal action="locate">
            <content-node action="update" type="staticpage" uniquename="emptyPage">
              <localedata locale="en"><title>Empty</title></localedata>
            </content-node>
          </portal>
        </request>
        """;
    Files.createDirectories(tmp.resolve("app/WEB-INF"));
    Files.writeString(tmp.resolve("app/WEB-INF/portlet.xml"), PORTLET_XML);
    Files.createDirectories(tmp.resolve("portal"));
    Files.writeString(tmp.resolve("portal/page.xml"), portalXml);

    JsonNode result = run(tmp);
    assertEquals(0, result.get("pages").size());
  }

  @Test
  void multiplePortalXmlFilesAreMerged(@TempDir Path tmp) throws Exception {
    String pageA =
        """
        <?xml version="1.0" encoding="UTF-8"?>
        <request><portal action="locate">
          <web-app action="locate" uid="a.webmod">
            <portlet-app action="locate" name="a">
              <portlet action="locate" name="SearchPortlet" objectid="Z3_S"/>
            </portlet-app>
          </web-app>
          <content-node action="update" type="staticpage" uniquename="pageA">
            <localedata locale="en"><title>Page A</title></localedata>
            <component type="container">
              <component type="control"><portletinstance portletref="Z3_S"/></component>
            </component>
          </content-node>
        </portal></request>
        """;
    String pageB =
        """
        <?xml version="1.0" encoding="UTF-8"?>
        <request><portal action="locate">
          <web-app action="locate" uid="b.webmod">
            <portlet-app action="locate" name="b">
              <portlet action="locate" name="ResultsPortlet" objectid="Z3_R"/>
            </portlet-app>
          </web-app>
          <content-node action="update" type="staticpage" uniquename="pageB">
            <localedata locale="en"><title>Page B</title></localedata>
            <component type="container">
              <component type="control"><portletinstance portletref="Z3_R"/></component>
            </component>
          </content-node>
        </portal></request>
        """;
    Files.createDirectories(tmp.resolve("app/WEB-INF"));
    Files.writeString(tmp.resolve("app/WEB-INF/portlet.xml"), PORTLET_XML);
    Files.createDirectories(tmp.resolve("portal"));
    Files.writeString(tmp.resolve("portal/pageA.xml"), pageA);
    Files.writeString(tmp.resolve("portal/pageB.xml"), pageB);

    JsonNode result = run(tmp);
    assertEquals(2, result.get("pages").size());
    assertNotNull(findPage(result.get("pages"), "pageA"));
    assertNotNull(findPage(result.get("pages"), "pageB"));
  }

  // ---------------------------------------------------------------------------
  // Helpers
  // ---------------------------------------------------------------------------

  private void setup(Path tmp) throws Exception {
    Files.createDirectories(tmp.resolve("app/WEB-INF"));
    Files.writeString(tmp.resolve("app/WEB-INF/portlet.xml"), PORTLET_XML);
    Files.createDirectories(tmp.resolve("portal"));
    Files.writeString(tmp.resolve("portal/pages.xml"), PORTAL_XML);
  }

  private JsonNode run(Path tmp) throws Exception {
    PrintStream originalOut = System.out;
    ByteArrayOutputStream buf = new ByteArrayOutputStream();
    System.setOut(new PrintStream(buf));
    try {
      int exit =
          new CommandLine(new CLI())
              .execute(
                  FAKE_CP,
                  "page-map",
                  "--app-dir", tmp.resolve("app").toString(),
                  "--portal-xml-dir", tmp.resolve("portal").toString());
      assertEquals(0, exit, "Expected exit code 0");
    } finally {
      System.setOut(originalOut);
    }
    return new ObjectMapper().readTree(buf.toByteArray());
  }

  private JsonNode findPage(JsonNode pages, String uniqueName) {
    for (JsonNode p : pages) {
      if (uniqueName.equals(p.get("unique_name").asText())) return p;
    }
    throw new AssertionError("page not found: " + uniqueName);
  }
}
