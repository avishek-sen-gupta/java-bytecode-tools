package org.mojo.tools.sourcecfg;

import com.sun.source.tree.ClassTree;
import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.tree.LineMap;
import com.sun.source.tree.Tree;
import com.sun.source.util.SourcePositions;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.file.Path;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import javax.tools.Diagnostic;

/** Source positions to spans, and spans to one-line display labels. */
public final class SourceSpans {
  private static final int MAX_LABEL = 120;
  private static final String ELLIPSIS = "...";
  private static final String NO_PREFIX = "";
  private static final char OPEN_BRACE = '{';
  private static final char CLOSE_PAREN = ')';

  private final SourcePositions positions;
  private final Map<CompilationUnitTree, String> contents;

  public SourceSpans(AttributedSources sources) {
    this.positions = sources.trees().getSourcePositions();
    this.contents =
        sources.units().stream()
            .collect(Collectors.toUnmodifiableMap(Function.identity(), this::read));
  }

  /** javac-synthesised trees (an implicit super(), a default constructor) have no end position. */
  public boolean positioned(CompilationUnitTree unit, Tree tree) {
    long start = positions.getStartPosition(unit, tree);
    long end = positions.getEndPosition(unit, tree);
    return start != Diagnostic.NOPOS && end != Diagnostic.NOPOS && end > start;
  }

  public SourceSpan of(CompilationUnitTree unit, Tree tree) {
    return between(unit, start(unit, tree), positions.getEndPosition(unit, tree));
  }

  public SourceSpan spanning(CompilationUnitTree unit, Tree first, Tree last) {
    return between(unit, start(unit, first), positions.getEndPosition(unit, last));
  }

  public SourceSpan upTo(CompilationUnitTree unit, Tree from, Tree before) {
    long start = start(unit, from);
    return between(unit, start, trimmedEnd(unit, start, start(unit, before)));
  }

  public SourceSpan loopHeader(CompilationUnitTree unit, Tree loop, Tree body) {
    int close = contents.get(unit).lastIndexOf(CLOSE_PAREN, (int) start(unit, body));
    return between(unit, start(unit, loop), close + 1);
  }

  public SourceSpan keyword(CompilationUnitTree unit, String keyword, Tree before) {
    int at = contents.get(unit).lastIndexOf(keyword, (int) start(unit, before));
    return between(unit, at, at + keyword.length());
  }

  public SourceSpan closingBrace(CompilationUnitTree unit, Tree block) {
    long end = positions.getEndPosition(unit, block);
    return between(unit, end - 1, end);
  }

  public SourceSpan classHeader(CompilationUnitTree unit, ClassTree type) {
    long start = start(unit, type);
    int brace = contents.get(unit).indexOf(OPEN_BRACE, (int) start);
    return between(unit, start, trimmedEnd(unit, start, brace));
  }

  public String label(SourceSpan span) {
    return label(NO_PREFIX, span);
  }

  public String label(String prefix, SourceSpan span) {
    return collapse(prefix + span.source());
  }

  public String collapse(String text) {
    String oneLine = text.replaceAll("\\s+", " ").trim();
    return oneLine.length() > MAX_LABEL
        ? oneLine.substring(0, MAX_LABEL - ELLIPSIS.length()) + ELLIPSIS
        : oneLine;
  }

  private SourceSpan between(CompilationUnitTree unit, long start, long end) {
    LineMap lines = unit.getLineMap();
    return new SourceSpan(
        path(unit),
        (int) lines.getLineNumber(start),
        (int) lines.getLineNumber(Math.max(start, end - 1)),
        contents.get(unit).substring((int) start, (int) end));
  }

  private long trimmedEnd(CompilationUnitTree unit, long start, long end) {
    return start + contents.get(unit).substring((int) start, (int) end).stripTrailing().length();
  }

  private long start(CompilationUnitTree unit, Tree tree) {
    return positions.getStartPosition(unit, tree);
  }

  private Path path(CompilationUnitTree unit) {
    return Path.of(unit.getSourceFile().toUri()).toAbsolutePath().normalize();
  }

  private String read(CompilationUnitTree unit) {
    try {
      return unit.getSourceFile().getCharContent(true).toString();
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }
}
