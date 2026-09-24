package org.mojo.tools.sourcecfg;

import java.nio.file.Path;

/** A stretch of one source file: its lines (1-based, inclusive) and exact text. */
public record SourceSpan(Path sourcePath, int startLine, int endLine, String source) {
  public static final SourceSpan NONE = new SourceSpan(Path.of(""), 0, 0, "");
}
