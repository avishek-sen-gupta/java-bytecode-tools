package org.mojo.tools.bytecode.el;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;
import java.util.regex.Pattern;
import java.util.regex.PatternSyntaxException;

/**
 * Scans JSP/JSPF/XHTML files for EL expressions (#{...} and ${...}). Uses character-level
 * tokenization with brace-nesting awareness.
 */
public class JspElScanner {

  private static final Set<String> DEFAULT_EXTENSIONS = Set.of("jsp", "jspf", "xhtml");

  private final List<Pattern> extensionPatterns;

  /**
   * Each extension is a regex matched against the whole text after a filename's last dot, case
   * insensitively. A leading dot is stripped first, so {@code .JSP} and {@code jsp} both work --
   * which does mean a pattern intended to start with the any-character dot is rejected as invalid
   * rather than quietly matching nothing.
   *
   * <p>An empty set, or one that normalises to nothing, is refused: scanning for no extensions
   * finds no EL, and that is indistinguishable from an empty directory.
   */
  public JspElScanner(Set<String> extensions) {
    this.extensionPatterns = compilePatterns(extensions);
  }

  public JspElScanner() {
    this(DEFAULT_EXTENSIONS);
  }

  private static List<Pattern> compilePatterns(Set<String> extensions) {
    List<Pattern> patterns =
        extensions.stream()
            .map(String::trim)
            .map(e -> e.startsWith(".") ? e.substring(1) : e)
            .filter(e -> !e.isEmpty())
            .map(JspElScanner::compileOne)
            .toList();
    if (patterns.isEmpty()) {
      // Quoted, because a set holding one empty string prints as [] and reads as "you passed
      // nothing" when the actual mistake was passing a blank.
      throw new IllegalArgumentException(
          "no usable file extensions to scan, given "
              + extensions.stream().map(e -> "'" + e + "'").toList()
              + ". Give at least one, for example jsp,jspf,xhtml.");
    }
    return patterns;
  }

  private static Pattern compileOne(String extension) {
    try {
      return Pattern.compile(extension, Pattern.CASE_INSENSITIVE);
    } catch (PatternSyntaxException e) {
      throw new IllegalArgumentException(
          "not a usable file extension pattern: '" + extension + "' -- " + e.getDescription(), e);
    }
  }

  private boolean matchesExtension(String extension) {
    return extensionPatterns.stream().anyMatch(p -> p.matcher(extension).matches());
  }

  /** Scan a directory tree and return all EL expression occurrences with file provenance. */
  public List<ScannedExpression> scanWithProvenance(Path root) throws IOException {
    List<ScannedExpression> results = new ArrayList<>();
    Files.walkFileTree(
        root,
        new SimpleFileVisitor<>() {
          @Override
          public FileVisitResult visitFile(Path file, BasicFileAttributes attrs) {
            String name = file.getFileName().toString();
            int dot = name.lastIndexOf('.');
            if (dot >= 0 && matchesExtension(name.substring(dot + 1))) {
              try {
                String content = Files.readString(file, StandardCharsets.ISO_8859_1);
                String rel = root.relativize(file).toString();
                for (String expr : extractExpressions(content)) {
                  results.add(new ScannedExpression(rel, expr));
                }
              } catch (IOException e) {
                System.err.println("Warning: could not read " + file + ": " + e.getMessage());
              }
            }
            return FileVisitResult.CONTINUE;
          }
        });
    return results;
  }

  /** Extract all EL expressions from file content. Handles brace nesting and quoted strings. */
  static List<String> extractExpressions(String content) {
    List<String> result = new ArrayList<>();
    int len = content.length();

    for (int i = 0; i < len - 1; i++) {
      char c = content.charAt(i);
      char next = content.charAt(i + 1);
      if ((c == '#' || c == '$') && next == '{') {
        int start = i;
        i += 2; // skip past #{
        int depth = 1;
        boolean inSingleQuote = false;
        boolean inDoubleQuote = false;

        while (i < len && depth > 0) {
          char ch = content.charAt(i);
          if (inSingleQuote) {
            if (ch == '\'' && content.charAt(i - 1) != '\\') inSingleQuote = false;
          } else if (inDoubleQuote) {
            if (ch == '"' && content.charAt(i - 1) != '\\') inDoubleQuote = false;
          } else {
            if (ch == '\'') inSingleQuote = true;
            else if (ch == '"') inDoubleQuote = true;
            else if (ch == '{') depth++;
            else if (ch == '}') depth--;
          }
          i++;
        }

        if (depth == 0) {
          result.add(content.substring(start, i));
        }
        i--; // outer loop will increment
      }
    }
    return result;
  }
}
