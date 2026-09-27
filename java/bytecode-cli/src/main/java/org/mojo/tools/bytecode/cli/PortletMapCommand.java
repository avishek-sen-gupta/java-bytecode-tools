package org.mojo.tools.bytecode.cli;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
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
    name = "portlet-map",
    mixinStandardHelpOptions = true,
    description = {
      "Parse portlet.xml deployment descriptors and emit a JSON portlet-to-view map.",
      "",
      "Scans each --app-dir recursively for portlet.xml files.  For every",
      "<portlet> element, extracts the portlet-name, portlet-class, and the",
      "init-param whose <name> equals --view-param.  Portlets with no matching",
      "init-param are included with a null view.",
      "",
      "Output schema:",
      "  { \"portlets\": [",
      "      { \"portlet_name\": \"...\", \"portlet_class\": \"...\", \"view\": \"...\" }",
      "    ] }",
      "",
      "Input: one or more --app-dir paths (no classpath argument required).",
      "Output: stdout by default, or --output <file>."
    })
class PortletMapCommand extends BaseCommand {

  /** Name of the JSF portlet bridge init-param that declares the view file. */
  static final String DEFAULT_VIEW_PARAM = "com.ibm.faces.portlet.page.view";

  @Option(
      names = "--app-dir",
      required = true,
      arity = "1..*",
      description =
          "Root directory of a portlet application; scanned recursively for portlet.xml files.")
  List<Path> appDirs;

  @Option(
      names = "--view-param",
      defaultValue = DEFAULT_VIEW_PARAM,
      description =
          "init-param <name> that holds the JSF view path (default: ${DEFAULT-VALUE}).")
  String viewParam;

  @Option(names = "--output", description = "Write JSON to this file instead of stdout.")
  Path output;

  @Override
  public void run() {
    try {
      List<PortletEntry> portlets = new ArrayList<>();
      DocumentBuilder builder = DocumentBuilderFactory.newInstance().newDocumentBuilder();
      builder.setErrorHandler(null); // suppress SAX stderr noise

      for (Path appDir : appDirs) {
        try (Stream<Path> walk = Files.walk(appDir)) {
          List<Path> descriptors =
              walk.filter(p -> p.getFileName().toString().equals("portlet.xml"))
                  .filter(Files::isRegularFile)
                  .toList();
          for (Path descriptor : descriptors) {
            portlets.addAll(parse(builder, descriptor));
          }
        }
      }

      PortletMap result = new PortletMap(portlets);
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

  private List<PortletEntry> parse(DocumentBuilder builder, Path descriptor) throws Exception {
    Document doc = builder.parse(descriptor.toFile());
    doc.getDocumentElement().normalize();
    NodeList portletNodes = doc.getElementsByTagName("portlet");

    List<PortletEntry> entries = new ArrayList<>();
    for (int i = 0; i < portletNodes.getLength(); i++) {
      Node node = portletNodes.item(i);
      if (node.getNodeType() != Node.ELEMENT_NODE) continue;
      Element el = (Element) node;
      String name = textOf(el, "portlet-name");
      String cls = textOf(el, "portlet-class");
      String view = resolveViewParam(el);
      entries.add(new PortletEntry(name, cls, view));
    }
    return entries;
  }

  /** Scan init-param children of a portlet element for the view-param name. */
  private String resolveViewParam(Element portlet) {
    NodeList initParams = portlet.getElementsByTagName("init-param");
    for (int i = 0; i < initParams.getLength(); i++) {
      Node node = initParams.item(i);
      if (node.getNodeType() != Node.ELEMENT_NODE) continue;
      Element ip = (Element) node;
      if (viewParam.equals(textOf(ip, "name"))) {
        return textOf(ip, "value");
      }
    }
    return null;
  }

  private static String textOf(Element parent, String tag) {
    NodeList nl = parent.getElementsByTagName(tag);
    if (nl.getLength() == 0) return null;
    Node first = nl.item(0);
    return first == null ? null : first.getTextContent().strip();
  }

  // ---------------------------------------------------------------------------
  // Output records
  // ---------------------------------------------------------------------------

  record PortletEntry(String portlet_name, String portlet_class, String view) {}

  record PortletMap(List<PortletEntry> portlets) {}
}
