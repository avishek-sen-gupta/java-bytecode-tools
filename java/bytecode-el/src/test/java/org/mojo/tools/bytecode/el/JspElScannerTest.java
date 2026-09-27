package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class JspElScannerTest {

  @Test
  void scanWithProvenance_returnsFileAndExpression(@TempDir Path tmp) throws IOException {
    Path views = tmp.resolve("views");
    Files.createDirectories(views);
    Files.writeString(
        views.resolve("Order.xhtml"), "<h:commandButton action=\"#{orderBean.submit}\" />");

    JspElScanner scanner = new JspElScanner();
    List<ScannedExpression> results = scanner.scanWithProvenance(views);

    assertEquals(1, results.size());
    assertEquals("Order.xhtml", results.get(0).file());
    assertEquals("#{orderBean.submit}", results.get(0).expression());
  }

  @Test
  void scanWithProvenance_sameExpressionInTwoFiles_twoOccurrences(@TempDir Path tmp)
      throws IOException {
    Path views = tmp.resolve("v");
    Files.createDirectories(views);
    Files.writeString(views.resolve("A.xhtml"), "#{bean.prop}");
    Files.writeString(views.resolve("B.xhtml"), "#{bean.prop}");

    List<ScannedExpression> results = new JspElScanner().scanWithProvenance(views);
    assertEquals(2, results.size());
    assertTrue(results.stream().allMatch(e -> e.expression().equals("#{bean.prop}")));
    assertEquals(2, results.stream().map(ScannedExpression::file).distinct().count());
  }

  @Test
  void scanWithProvenance_nestedBraces(@TempDir Path tmp) throws IOException {
    Path views = tmp.resolve("v");
    Files.createDirectories(views);
    // Nested EL inside a composite attribute
    Files.writeString(views.resolve("A.xhtml"), "value=\"#{bean.list[#{idx}].prop}\"");

    List<ScannedExpression> results = new JspElScanner().scanWithProvenance(views);
    // The outer expression is one token; inner is a separate scan hit
    assertFalse(results.isEmpty());
  }

  @Test
  void extensions_areNormalised_forDotAndCase(@TempDir Path tmp) throws IOException {
    Path views = tmp.resolve("views");
    Files.createDirectories(views);
    Files.writeString(views.resolve("a.jsp"), "#{bean.one}");
    Files.writeString(views.resolve("b.jspf"), "#{bean.two}");

    // A leading dot, upper case, and surrounding space must all still match.
    List<ScannedExpression> found =
        new JspElScanner(Set.of(".JSP", " jspf ")).scanWithProvenance(views);

    assertEquals(
        Set.of("#{bean.one}", "#{bean.two}"),
        found.stream().map(ScannedExpression::expression).collect(Collectors.toSet()));
  }
}
