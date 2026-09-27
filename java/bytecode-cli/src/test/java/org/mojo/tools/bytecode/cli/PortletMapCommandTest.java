package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.assertEquals;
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

class PortletMapCommandTest {

  private static final String FAKE_CP = "/tmp/fake";

  // ---------------------------------------------------------------------------
  // CLI wiring
  // ---------------------------------------------------------------------------

  @Test
  void listedInUsage() {
    String usage = new CommandLine(new CLI()).getUsageMessage();
    assertTrue(usage.contains("portlet-map"), usage);
  }

  @Test
  void parsesAppDirAndOutput() {
    ParseResult pr =
        new CommandLine(new CLI())
            .parseArgs(FAKE_CP, "portlet-map", "--app-dir", "/tmp/app", "--output", "/tmp/out.json");
    PortletMapCommand cmd = (PortletMapCommand) pr.subcommand().commandSpec().userObject();
    assertEquals(Path.of("/tmp/app"), cmd.appDirs.get(0));
    assertEquals(Path.of("/tmp/out.json"), cmd.output);
    assertEquals(PortletMapCommand.DEFAULT_VIEW_PARAM, cmd.viewParam);
  }

  @Test
  void customViewParam() {
    ParseResult pr =
        new CommandLine(new CLI())
            .parseArgs(
                FAKE_CP,
                "portlet-map",
                "--app-dir", "/tmp/app",
                "--view-param", "my.custom.param");
    PortletMapCommand cmd = (PortletMapCommand) pr.subcommand().commandSpec().userObject();
    assertEquals("my.custom.param", cmd.viewParam);
  }

  // ---------------------------------------------------------------------------
  // Parsing behaviour
  // ---------------------------------------------------------------------------

  private static final String PORTLET_XML_TEMPLATE =
      """
      <?xml version="1.0" encoding="UTF-8"?>
      <portlet-app xmlns="http://java.sun.com/xml/ns/portlet/portlet-app_2_0.xsd" version="2.0">
        <portlet>
          <portlet-name>SearchPortlet</portlet-name>
          <portlet-class>com.example.SearchPortletClass</portlet-class>
          <init-param>
            <name>com.ibm.faces.portlet.page.view</name>
            <value>/SearchView.xhtml</value>
          </init-param>
        </portlet>
        <portlet>
          <portlet-name>ResultsPortlet</portlet-name>
          <portlet-class>com.example.ResultsPortletClass</portlet-class>
          <init-param>
            <name>com.ibm.faces.portlet.page.view</name>
            <value>/ResultsView.xhtml</value>
          </init-param>
        </portlet>
        <portlet>
          <portlet-name>NoViewPortlet</portlet-name>
          <portlet-class>com.example.NoViewPortletClass</portlet-class>
        </portlet>
      </portlet-app>
      """;

  @Test
  void extractsAllPortletsFromDescriptor(@TempDir Path tmp) throws Exception {
    Path webInf = tmp.resolve("WEB-INF");
    Files.createDirectories(webInf);
    Files.writeString(webInf.resolve("portlet.xml"), PORTLET_XML_TEMPLATE);

    JsonNode result = runAndParseStdout(tmp);
    JsonNode portlets = result.get("portlets");
    assertEquals(3, portlets.size());
  }

  @Test
  void mapsViewParamToViewField(@TempDir Path tmp) throws Exception {
    Path webInf = tmp.resolve("WEB-INF");
    Files.createDirectories(webInf);
    Files.writeString(webInf.resolve("portlet.xml"), PORTLET_XML_TEMPLATE);

    JsonNode result = runAndParseStdout(tmp);
    JsonNode portlets = result.get("portlets");

    JsonNode search = findByName(portlets, "SearchPortlet");
    assertEquals("/SearchView.xhtml", search.get("view").asText());
    assertEquals("com.example.SearchPortletClass", search.get("portlet_class").asText());

    JsonNode results = findByName(portlets, "ResultsPortlet");
    assertEquals("/ResultsView.xhtml", results.get("view").asText());
  }

  @Test
  void portletWithNoViewParamHasNullView(@TempDir Path tmp) throws Exception {
    Path webInf = tmp.resolve("WEB-INF");
    Files.createDirectories(webInf);
    Files.writeString(webInf.resolve("portlet.xml"), PORTLET_XML_TEMPLATE);

    JsonNode result = runAndParseStdout(tmp);
    JsonNode noView = findByName(result.get("portlets"), "NoViewPortlet");
    assertTrue(noView.get("view").isNull());
  }

  @Test
  void scansRecursivelyForMultipleDescriptors(@TempDir Path tmp) throws Exception {
    // Nested: app/moduleA/WEB-INF/portlet.xml and app/moduleB/WEB-INF/portlet.xml
    String xmlA =
        """
        <?xml version="1.0" encoding="UTF-8"?>
        <portlet-app version="2.0">
          <portlet>
            <portlet-name>PortletA</portlet-name>
            <portlet-class>com.example.A</portlet-class>
            <init-param>
              <name>com.ibm.faces.portlet.page.view</name>
              <value>/ViewA.xhtml</value>
            </init-param>
          </portlet>
        </portlet-app>
        """;
    String xmlB =
        """
        <?xml version="1.0" encoding="UTF-8"?>
        <portlet-app version="2.0">
          <portlet>
            <portlet-name>PortletB</portlet-name>
            <portlet-class>com.example.B</portlet-class>
            <init-param>
              <name>com.ibm.faces.portlet.page.view</name>
              <value>/ViewB.xhtml</value>
            </init-param>
          </portlet>
        </portlet-app>
        """;
    Files.createDirectories(tmp.resolve("moduleA/WEB-INF"));
    Files.createDirectories(tmp.resolve("moduleB/WEB-INF"));
    Files.writeString(tmp.resolve("moduleA/WEB-INF/portlet.xml"), xmlA);
    Files.writeString(tmp.resolve("moduleB/WEB-INF/portlet.xml"), xmlB);

    JsonNode result = runAndParseStdout(tmp);
    JsonNode portlets = result.get("portlets");
    assertEquals(2, portlets.size());
    assertEquals("/ViewA.xhtml", findByName(portlets, "PortletA").get("view").asText());
    assertEquals("/ViewB.xhtml", findByName(portlets, "PortletB").get("view").asText());
  }

  @Test
  void customViewParamIsRespected(@TempDir Path tmp) throws Exception {
    String xml =
        """
        <?xml version="1.0" encoding="UTF-8"?>
        <portlet-app version="2.0">
          <portlet>
            <portlet-name>CustomPortlet</portlet-name>
            <portlet-class>com.example.CustomPortlet</portlet-class>
            <init-param>
              <name>my.custom.view.param</name>
              <value>/CustomView.jsp</value>
            </init-param>
          </portlet>
        </portlet-app>
        """;
    Files.createDirectories(tmp.resolve("WEB-INF"));
    Files.writeString(tmp.resolve("WEB-INF/portlet.xml"), xml);

    JsonNode result =
        runAndParseStdout(tmp, "--view-param", "my.custom.view.param");
    assertEquals("/CustomView.jsp", result.get("portlets").get(0).get("view").asText());
  }

  // ---------------------------------------------------------------------------
  // Helpers
  // ---------------------------------------------------------------------------

  private JsonNode runAndParseStdout(Path appDir, String... extraArgs) throws Exception {
    String[] base = {FAKE_CP, "portlet-map", "--app-dir", appDir.toString()};
    String[] args = new String[base.length + extraArgs.length];
    System.arraycopy(base, 0, args, 0, base.length);
    System.arraycopy(extraArgs, 0, args, base.length, extraArgs.length);

    PrintStream originalOut = System.out;
    ByteArrayOutputStream buf = new ByteArrayOutputStream();
    System.setOut(new PrintStream(buf));
    try {
      int exit = new CommandLine(new CLI()).execute(args);
      assertEquals(0, exit, "Expected exit code 0");
    } finally {
      System.setOut(originalOut);
    }
    return new ObjectMapper().readTree(buf.toByteArray());
  }

  private JsonNode findByName(JsonNode portlets, String name) {
    for (JsonNode p : portlets) {
      if (name.equals(p.get("portlet_name").asText())) return p;
    }
    throw new AssertionError("portlet not found: " + name);
  }

}
