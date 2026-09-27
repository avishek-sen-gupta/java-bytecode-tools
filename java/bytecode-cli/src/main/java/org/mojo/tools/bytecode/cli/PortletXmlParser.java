package org.mojo.tools.bytecode.cli;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import javax.xml.parsers.DocumentBuilder;
import org.w3c.dom.Document;
import org.w3c.dom.Element;
import org.w3c.dom.Node;
import org.w3c.dom.NodeList;

/**
 * Parses portlet.xml deployment descriptors to extract portlet-name → view mappings.
 *
 * <p>The view path is read from the init-param whose {@code <name>} equals the supplied
 * {@code viewParam} string. Portlets with no such init-param are included with a {@code null}
 * view.
 */
class PortletXmlParser {

  record PortletEntry(String portlet_name, String portlet_class, String view) {}

  private final DocumentBuilder builder;
  private final String viewParam;

  PortletXmlParser(DocumentBuilder builder, String viewParam) {
    this.builder = builder;
    this.viewParam = viewParam;
  }

  /** Parse one portlet.xml file and return its portlet entries. */
  List<PortletEntry> parse(Path descriptor) throws Exception {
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

  static String textOf(Element parent, String tag) {
    NodeList nl = parent.getElementsByTagName(tag);
    if (nl.getLength() == 0) return null;
    Node first = nl.item(0);
    return first == null ? null : first.getTextContent().strip();
  }
}
