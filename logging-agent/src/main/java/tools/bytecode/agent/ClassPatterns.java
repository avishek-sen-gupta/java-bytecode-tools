package tools.bytecode.agent;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Loads class include patterns from a JSON config file and matches class names.
 *
 * <p>Config file format:
 *
 * <pre>{@code
 * {
 *   "patterns": [
 *     "com\\.example\\.app\\..*",
 *     "com\\.example\\.service\\.(Order|Payment).*"
 *   ]
 * }
 * }</pre>
 *
 * Each pattern is a Java regex matched against the fully-qualified class name in dot notation.
 * Internal names (slash-separated) are converted to dot notation before matching.
 */
final class ClassPatterns {

  private static final Pattern JSON_STRING = Pattern.compile("\"((?:[^\"\\\\]|\\\\.)*)\"");

  private final List<Pattern> patterns;

  ClassPatterns(List<Pattern> patterns) {
    this.patterns = List.copyOf(patterns);
  }

  /**
   * Loads patterns from a JSON config file. Fails with {@link IllegalArgumentException} if the
   * file does not contain a {@code "patterns"} key.
   */
  static ClassPatterns fromJson(Path configFile) throws IOException {
    String json = Files.readString(configFile);
    int patternsIdx = json.indexOf("\"patterns\"");
    if (patternsIdx < 0) {
      throw new IllegalArgumentException(
          "Config file missing \"patterns\" key: " + configFile);
    }
    int arrayStart = json.indexOf('[', patternsIdx);
    int arrayEnd = json.indexOf(']', arrayStart);
    if (arrayStart < 0 || arrayEnd < 0) {
      throw new IllegalArgumentException(
          "Config file missing patterns array: " + configFile);
    }
    String arrayContent = json.substring(arrayStart + 1, arrayEnd);

    List<Pattern> compiled = new ArrayList<>();
    Matcher m = JSON_STRING.matcher(arrayContent);
    while (m.find()) {
      String raw = unescapeJsonString(m.group(1));
      compiled.add(Pattern.compile(raw));
    }
    return new ClassPatterns(compiled);
  }

  /**
   * Returns true if {@code className} matches any configured pattern. Accepts both
   * slash-separated internal names ({@code com/example/Foo}) and dot-separated names ({@code
   * com.example.Foo}).
   */
  boolean matches(String className) {
    String dotName = className.replace('/', '.');
    return patterns.stream().anyMatch(p -> p.matcher(dotName).matches());
  }

  int size() {
    return patterns.size();
  }

  private static String unescapeJsonString(String raw) {
    return raw.replace("\\\\", "\\").replace("\\\"", "\"").replace("\\/", "/");
  }
}
