package org.mojo.tools.bytecode.el;

import java.io.IOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.nio.file.attribute.BasicFileAttributes;
import java.util.*;
import java.util.stream.Collectors;

/**
 * Scans JSP/JSPF/XHTML files for EL expressions (#{...} and ${...}). Uses character-level
 * tokenization with brace-nesting awareness.
 */
public class JspElScanner {

  private static final Set<String> DEFAULT_EXTENSIONS = Set.of("jsp", "jspf", "xhtml");

  private final Set<String> extensions;

  /**
   * Extensions are normalised here because this is the one place they are compared: callers pass
   * whatever a user typed on a command line, where a leading dot and upper case both read as
   * correct and would otherwise match nothing at all.
   */
  public JspElScanner(Set<String> extensions) {
    this.extensions =
        extensions.stream()
            .map(e -> e.trim().toLowerCase())
            .map(e -> e.startsWith(".") ? e.substring(1) : e)
            .filter(e -> !e.isEmpty())
            .collect(Collectors.toUnmodifiableSet());
  }

  public JspElScanner() {
    this(DEFAULT_EXTENSIONS);
  }

  /** Scan a directory tree and return all unique EL expressions found. */
  public Set<String> scan(Path root) throws IOException {
    Set<String> expressions = new LinkedHashSet<>();
    Files.walkFileTree(
        root,
        new SimpleFileVisitor<>() {
          @Override
          public FileVisitResult visitFile(Path file, BasicFileAttributes attrs) {
            String name = file.getFileName().toString().toLowerCase();
            int dot = name.lastIndexOf('.');
            if (dot >= 0 && extensions.contains(name.substring(dot + 1))) {
              try {
                String content = Files.readString(file, StandardCharsets.ISO_8859_1);
                expressions.addAll(extractExpressions(content));
              } catch (IOException e) {
                System.err.println("Warning: could not read " + file + ": " + e.getMessage());
              }
            }
            return FileVisitResult.CONTINUE;
          }
        });
    return expressions;
  }

  /** Scan a directory tree and return all EL expression occurrences with file provenance. */
  public List<ScannedExpression> scanWithProvenance(Path root) throws IOException {
    List<ScannedExpression> results = new ArrayList<>();
    Files.walkFileTree(
        root,
        new SimpleFileVisitor<>() {
          @Override
          public FileVisitResult visitFile(Path file, BasicFileAttributes attrs) {
            String name = file.getFileName().toString().toLowerCase();
            int dot = name.lastIndexOf('.');
            if (dot >= 0 && extensions.contains(name.substring(dot + 1))) {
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
