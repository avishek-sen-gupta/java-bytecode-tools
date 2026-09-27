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

  private Set<String> expressionsIn(Path views, Set<String> extensions) throws IOException {
    return new JspElScanner(extensions)
        .scanWithProvenance(views).stream()
            .map(ScannedExpression::expression)
            .collect(Collectors.toSet());
  }

  private Path threeViews(Path tmp) throws IOException {
    Path views = tmp.resolve("views");
    Files.createDirectories(views);
    Files.writeString(views.resolve("a.jsp"), "#{bean.one}");
    Files.writeString(views.resolve("b.jspx"), "#{bean.two}");
    Files.writeString(views.resolve("c.xhtml"), "#{bean.three}");
    Files.writeString(views.resolve("d.myjsp"), "#{bean.four}");
    return views;
  }

  @Test
  void anEmptyExtensionSetIsRejected() {
    assertThrows(IllegalArgumentException.class, () -> new JspElScanner(Set.of()));
  }

  @Test
  void aBlankExtensionIsRejected() {
    assertThrows(IllegalArgumentException.class, () -> new JspElScanner(Set.of("")));
    assertThrows(IllegalArgumentException.class, () -> new JspElScanner(Set.of("   ")));
    assertThrows(IllegalArgumentException.class, () -> new JspElScanner(Set.of(".")));
  }

  @Test
  void anExtensionMayBeARegex(@TempDir Path tmp) throws IOException {
    Path views = threeViews(tmp);
    assertEquals(
        Set.of("#{bean.one}", "#{bean.two}"),
        expressionsIn(views, Set.of("jspx?")),
        "jspx? covers both .jsp and .jspx");
    assertEquals(Set.of("#{bean.one}", "#{bean.three}"), expressionsIn(views, Set.of("jsp|xhtml")));
  }

  @Test
  void anExtensionIsMatchedWholeNotAsASubstring(@TempDir Path tmp) throws IOException {
    Path views = threeViews(tmp);
    assertEquals(
        Set.of("#{bean.one}"),
        expressionsIn(views, Set.of("jsp")),
        "d.myjsp must not match: the pattern is anchored to the whole extension");
  }

  @Test
  void anInvalidRegexIsRejectedLoudly() {
    assertThrows(IllegalArgumentException.class, () -> new JspElScanner(Set.of("*tag")));
  }
}
