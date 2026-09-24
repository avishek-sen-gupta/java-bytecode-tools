package org.mojo.tools.sourcecfg;

import static org.junit.jupiter.api.Assertions.assertEquals;

import com.sun.source.tree.ClassTree;
import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.tree.ForLoopTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.tree.ReturnTree;
import com.sun.source.tree.Tree;
import com.sun.source.tree.TryTree;
import com.sun.source.util.TreeScanner;
import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import javax.tools.ToolProvider;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class SourceSpansTest {
  @TempDir Path tmp;

  private <T extends Tree> T first(CompilationUnitTree unit, Class<T> type) {
    List<T> found = new ArrayList<>();
    new TreeScanner<Void, Void>() {
      @Override
      public Void scan(Tree tree, Void unused) {
        if (type.isInstance(tree)) {
          found.add(type.cast(tree));
        }
        return super.scan(tree, unused);
      }
    }.scan(unit, null);
    return found.get(0);
  }

  @Test
  void decodesNonUtf8SourcesAndCrlf() throws IOException {
    String text =
        "package demo;\r\n\r\nclass Latin {\r\n  String s() {\r\n"
            + "    return \"café\"\r\n        + \"x\";\r\n  }\r\n}\r\n";
    Path file = tmp.resolve("demo/Latin.java");
    Files.createDirectories(file.getParent());
    Files.write(file, text.getBytes(StandardCharsets.ISO_8859_1));

    AttributedSources sources =
        new SourceModel(ToolProvider.getSystemJavaCompiler())
            .compile(List.of(file), List.of(), StandardCharsets.ISO_8859_1);
    SourceSpans spans = new SourceSpans(sources);
    CompilationUnitTree unit = sources.units().get(0);
    SourceSpan span = spans.of(unit, first(unit, ReturnTree.class));

    assertEquals(List.of(), sources.errors());
    assertEquals(file.toAbsolutePath().normalize(), span.sourcePath());
    assertEquals(5, span.startLine());
    assertEquals(6, span.endLine());
    assertEquals("return \"café\"\r\n        + \"x\";", span.source());
    assertEquals("return \"café\" + \"x\";", spans.label(span));
  }

  @Test
  void headersKeywordsAndBraces() {
    AttributedSources sources = new FixtureCompiler().compile("spans");
    SourceSpans spans = new SourceSpans(sources);
    CompilationUnitTree unit = sources.units().get(0);
    MethodTree method =
        ((ClassTree) unit.getTypeDecls().get(0))
            .getMembers().stream()
                .filter(MethodTree.class::isInstance)
                .map(MethodTree.class::cast)
                .filter(m -> m.getName().contentEquals("loop"))
                .findFirst()
                .orElseThrow();
    ForLoopTree loop = first(unit, ForLoopTree.class);
    TryTree attempt = first(unit, TryTree.class);

    SourceSpan header = spans.upTo(unit, method, method.getBody());
    assertEquals(List.of(4, 5), List.of(header.startLine(), header.endLine()));
    assertEquals("@Deprecated int loop(int n) throws Exception", spans.label(header));

    SourceSpan loopHeader = spans.loopHeader(unit, loop, loop.getStatement());
    assertEquals("for (int i = 0; i < n; i++)", loopHeader.source());
    assertEquals(6, loopHeader.startLine());

    SourceSpan finallyKeyword = spans.keyword(unit, "finally", attempt.getFinallyBlock());
    assertEquals(
        List.of("finally", 11), List.of(finallyKeyword.source(), finallyKeyword.startLine()));

    SourceSpan brace = spans.closingBrace(unit, method.getBody());
    assertEquals(List.of("}", 15), List.of(brace.source(), brace.startLine()));

    SourceSpan type = spans.classHeader(unit, first(unit, ClassTree.class));
    assertEquals(List.of("class Spans", 3), List.of(type.source(), type.startLine()));
  }

  @Test
  void labelsCollapseWhitespaceAndTruncate() {
    SourceSpans spans = new SourceSpans(new FixtureCompiler().compile("spans"));

    assertEquals("a b c", spans.collapse("  a\n\t b   c "));
    String longLabel = spans.collapse("x".repeat(200));
    assertEquals(120, longLabel.length());
    assertEquals("x".repeat(117) + "...", longLabel);
  }
}
