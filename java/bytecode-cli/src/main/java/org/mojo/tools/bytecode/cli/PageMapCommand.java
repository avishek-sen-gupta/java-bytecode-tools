package org.mojo.tools.bytecode.cli;

import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Stream;
import javax.xml.parsers.DocumentBuilder;
import javax.xml.parsers.DocumentBuilderFactory;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.Node;
import org.w3c.dom.NodeList;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

@Command(
    name = "page-map",
    mixinStandardHelpOptions = true,
    description = {
      "Combine portal page descriptors with portlet.xml to emit a page → portlet → view map.",
      "",
      "Two inputs:",
      "  --portal-xml-dir  Directory of WebSphere Portal XMLAccess export files (*.xml).",
      "                    Each file encodes one page subtree: content-nodes, portlet",
      "                    instance placements, and the portlet declarations they reference.",
      "  --app-dir         Root scanned recursively for portlet.xml files.  Provides the",
      "                    portlet-name → view mapping joined onto the page data.",
      "",
      "Output schema:",
      "  { \"pages\": [",
      "      { \"unique_name\": \"...\", \"title\": \"...\",",
      "        \"portlets\": [",
      "          { \"portlet_name\": \"...\", \"view\": \"...\" }",
      "        ] }",
      "    ] }",
      "",
      "Pages with no portlet instances are omitted.  Portlets whose view cannot be",
      "resolved from portlet.xml appear with a null view.",
      "",
      "Input: --app-dir and --portal-xml-dir (no classpath argument required).",
      "Output: stdout by default, or --output <file>."
    })
class PageMapCommand extends BaseCommand {

  @Option(
      names = "--app-dir",
      required = true,
      arity = "1..*",
      description =
          "Root directory of a portlet application; scanned recursively for portlet.xml files.")
  List<Path> appDirs;

  @Option(
      names = "--portal-xml-dir",
      required = true,
      description = "Directory containing WebSphere Portal XMLAccess export XML files.")
  Path portalXmlDir;

  @Option(
      names = "--view-param",
      defaultValue = "com.ibm.faces.portlet.page.view",
      description = "init-param <name> that holds the JSF view path (default: ${DEFAULT-VALUE}).")
  String viewParam;

  @Option(names = "--output", description = "Write JSON to this file instead of stdout.")
  Path output;

  @Override
  public void run() {
    try {
      DocumentBuilder builder = DocumentBuilderFactory.newInstance().newDocumentBuilder();
      builder.setErrorHandler(null);

      // Step 1: portlet-name → view from all portlet.xml files under app-dirs
      Map<String, String> portletView = buildPortletViewMap(builder);

      // Step 2: parse portal XMLAccess files to build pages
      List<PageEntry> pages = buildPageEntries(builder, portletView);

      PageMap result = new PageMap(pages);
      if (output != null) {
        writeJson(output, result, "Output");
      } else {
        writeStdout(result);
      }
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  // ---------------------------------------------------------------------------
  // Step 1: portlet-name → view
  // ---------------------------------------------------------------------------

  private Map<String, String> buildPortletViewMap(DocumentBuilder builder) throws Exception {
    var parser = new PortletXmlParser(builder, viewParam);
    Map<String, String> viewMap = new HashMap<>();
    for (Path appDir : appDirs) {
      try (Stream<Path> walk = Files.walk(appDir)) {
        for (Path descriptor :
            walk.filter(p -> p.getFileName().toString().equals("portlet.xml"))
                .filter(Files::isRegularFile)
                .toList()) {
          for (var entry : parser.parse(descriptor)) {
            if (entry.portlet_name() != null) {
              viewMap.put(entry.portlet_name(), entry.view());
            }
          }
        }
      }
    }
    return viewMap;
  }

  // ---------------------------------------------------------------------------
  // Step 2: portal XMLAccess → pages
  // ---------------------------------------------------------------------------

  private List<PageEntry> buildPageEntries(
      DocumentBuilder builder, Map<String, String> portletView) throws Exception {
    List<PageEntry> pages = new ArrayList<>();
    try (Stream<Path> walk = Files.walk(portalXmlDir)) {
      for (Path xmlFile :
          walk.filter(p -> p.getFileName().toString().endsWith(".xml"))
              .filter(Files::isRegularFile)
              .toList()) {
        pages.addAll(parsePortalXml(builder, xmlFile, portletView));
      }
    }
    return pages;
  }

  private List<PageEntry> parsePortalXml(
      DocumentBuilder builder, Path xmlFile, Map<String, String> portletView) {
    try {
      Document doc = builder.parse(xmlFile.toFile());
      doc.getDocumentElement().normalize();
      stripNamespaces(doc.getDocumentElement());

      // objectid → portlet-name from <portlet action="locate" name="..." objectid="..."/>
      Map<String, String> objectIdToPortlet = new HashMap<>();
      for (Element portletEl : elements(doc.getElementsByTagName("portlet"))) {
        String oid = portletEl.getAttribute("objectid");
        String name = portletEl.getAttribute("name");
        if (!oid.isBlank() && !name.isBlank()) {
          objectIdToPortlet.put(oid, name);
        }
      }

      // content-node elements with type="staticpage"
      List<PageEntry> pages = new ArrayList<>();
      for (Element cn : elements(doc.getElementsByTagName("content-node"))) {
        if (!"staticpage".equals(cn.getAttribute("type"))) continue;
        String uniqueName = cn.getAttribute("uniquename");
        String title = firstText(cn, "title");

        List<PortletOnPage> portlets = new ArrayList<>();
        for (Element pi : elements(cn.getElementsByTagName("portletinstance"))) {
          String portletRef = pi.getAttribute("portletref");
          String portletName = objectIdToPortlet.get(portletRef);
          if (portletName == null) continue;
          String view = portletView.get(portletName);
          portlets.add(new PortletOnPage(portletName, view));
        }

        if (!portlets.isEmpty()) {
          pages.add(new PageEntry(uniqueName.isBlank() ? null : uniqueName, title, portlets));
        }
      }
      return pages;
    } catch (Exception e) {
      // Malformed or irrelevant XML — skip silently
      return List.of();
    }
  }

  // ---------------------------------------------------------------------------
  // XML helpers
  // ---------------------------------------------------------------------------

  /** Strip namespace prefixes from all element tags in-place (recursive). */
  private static void stripNamespaces(Element el) {
    // Rename is not possible after parsing; we rely on getElementsByTagName
    // matching local names when the document was parsed without namespace awareness,
    // which is the default for DocumentBuilderFactory.newInstance().
    for (int i = 0; i < el.getChildNodes().getLength(); i++) {
      Node child = el.getChildNodes().item(i);
      if (child.getNodeType() == Node.ELEMENT_NODE) {
        stripNamespaces((Element) child);
      }
    }
  }

  private static List<Element> elements(NodeList nl) {
    List<Element> out = new ArrayList<>();
    for (int i = 0; i < nl.getLength(); i++) {
      Node n = nl.item(i);
      if (n.getNodeType() == Node.ELEMENT_NODE) out.add((Element) n);
    }
    return out;
  }

  private static String firstText(Element parent, String tag) {
    NodeList nl = parent.getElementsByTagName(tag);
    if (nl.getLength() == 0) return null;
    Node n = nl.item(0);
    return n == null ? null : n.getTextContent().strip();
  }

  // ---------------------------------------------------------------------------
  // Output records
  // ---------------------------------------------------------------------------

  record PortletOnPage(String portlet_name, String view) {}

  record PageEntry(String unique_name, String title, List<PortletOnPage> portlets) {}

  record PageMap(List<PageEntry> pages) {}
}
