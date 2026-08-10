package tools.bytecode.agent;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/**
 * Loads class and method include patterns from a JSON config file.
 *
 * <p>Config file format:
 *
 * <pre>{@code
 * {
 *   "class_patterns": [
 *     "com\\.example\\.app\\..*",
 *     "com\\.example\\.service\\.(Order|Payment).*"
 *   ],
 *   "method_patterns": [
 *     "prepareStatement",
 *     "executeQuery"
 *   ]
 * }
 * }</pre>
 *
 * <ul>
 *   <li>{@code class_patterns} — required, non-empty. Java regexes matched against FQCNs in dot
 *       notation. Both slash and dot notation are accepted at match time.
 *   <li>{@code method_patterns} — optional. If present, must be non-empty. Plain method names used
 *       for call-site interception in enabled mode.
 * </ul>
 */
final class TracePatterns {

  private static final Pattern JSON_STRING = Pattern.compile("\"((?:[^\"\\\\]|\\\\.)*)\"");

  /**
   * Always-opaque owners, added to whatever the config asks for.
   *
   * <p>You can never step into the JDK, so a call probe is the only record that such a call
   * happened. Leaving it to configuration would let a run silently lose every JDK call.
   */
  private static final List<Pattern> JDK_OPAQUE =
      List.of(
          Pattern.compile("java\\..*"),
          Pattern.compile("javax\\..*"),
          Pattern.compile("jdk\\..*"),
          Pattern.compile("sun\\..*"),
          Pattern.compile("com\\.sun\\..*"));

  private final List<Pattern> classPatterns;
  private final List<String> methodPatterns;
  private final List<Pattern> opaqueCallPatterns;

  TracePatterns(List<Pattern> classPatterns, List<String> methodPatterns) {
    this(classPatterns, methodPatterns, List.of());
  }

  TracePatterns(
      List<Pattern> classPatterns,
      List<String> methodPatterns,
      List<Pattern> opaqueCallPatterns) {
    if (classPatterns.isEmpty()) {
      throw new IllegalArgumentException("class_patterns cannot be empty");
    }
    this.classPatterns = List.copyOf(classPatterns);
    this.methodPatterns = List.copyOf(methodPatterns);
    this.opaqueCallPatterns = List.copyOf(opaqueCallPatterns);
  }

  /**
   * Loads patterns from a JSON config file. Fails with {@link IllegalArgumentException} if {@code
   * class_patterns} is missing or empty, or if {@code method_patterns} is present but empty.
   */
  static TracePatterns fromJson(Path configFile) throws IOException {
    String json = Files.readString(configFile);

    List<Pattern> classPatterns = parseClassPatterns(json, configFile);
    List<String> methodPatterns = parseMethodPatterns(json, configFile);
    List<Pattern> opaqueCallPatterns = parseOpaqueCallPatterns(json, configFile);

    if (classPatterns.isEmpty()) {
      throw new IllegalArgumentException("class_patterns cannot be empty in: " + configFile);
    }
    return new TracePatterns(classPatterns, methodPatterns, opaqueCallPatterns);
  }

  /**
   * Returns true if {@code className} matches any configured class pattern. Accepts both
   * slash-separated internal names ({@code com/example/Foo}) and dot-separated names ({@code
   * com.example.Foo}).
   */
  boolean matchesClass(String className) {
    String dotName = className.replace('/', '.');
    return classPatterns.stream().anyMatch(p -> p.matcher(dotName).matches());
  }

  /**
   * Whether a call to {@code owner} should carry an invoke probe.
   *
   * <p>A call probe is the only evidence available for a callee that is not itself instrumented:
   * such a callee emits no enter event, so without the probe the call is invisible. For a callee
   * that IS instrumented the probe is redundant, since its own enter already records the call.
   *
   * <p>The JDK is always opaque. Beyond that, only the owners named by {@code
   * opaque_call_patterns} are probed, which is how a method with thousands of call sites is kept
   * under the 64K bytecode limit.
   */
  boolean matchesOpaqueCall(String owner) {
    String dotName = owner.replace('/', '.');
    return opaqueCallPatterns.stream().anyMatch(p -> p.matcher(dotName).matches());
  }

  /** Returns the configured method names for call-site interception. May be empty. */
  List<String> methods() {
    return methodPatterns;
  }

  int classPatternCount() {
    return classPatterns.size();
  }

  private static List<Pattern> parseClassPatterns(String json, Path configFile) {
    int keyIdx = json.indexOf("\"class_patterns\"");
    if (keyIdx < 0) {
      throw new IllegalArgumentException(
          "Config file missing \"class_patterns\" key: " + configFile);
    }
    return extractStringArray(json, keyIdx).stream()
        .map(Pattern::compile)
        .toList();
  }

  /**
   * Parses opaque_call_patterns, which is required, and adds the JDK minimum.
   *
   * <p>Required because probing every call site is what pushes a call-heavy method past the 64K
   * bytecode limit; the choice has to be made rather than defaulted into. An empty list is
   * allowed and means "the JDK and nothing else".
   */
  private static List<Pattern> parseOpaqueCallPatterns(String json, Path configFile) {
    int keyIdx = json.indexOf("\"opaque_call_patterns\"");
    if (keyIdx < 0) {
      throw new IllegalArgumentException(
          "Config file missing \"opaque_call_patterns\" key: "
              + configFile
              + " — use [] for the JDK alone, or list the owners you cannot step into");
    }
    List<Pattern> configured =
        extractStringArray(json, keyIdx).stream().map(Pattern::compile).toList();
    List<Pattern> all = new ArrayList<>(JDK_OPAQUE);
    all.addAll(configured);
    return List.copyOf(all);
  }

  private static List<String> parseMethodPatterns(String json, Path configFile) {
    int keyIdx = json.indexOf("\"method_patterns\"");
    if (keyIdx < 0) {
      return List.of();
    }
    List<String> methods = extractStringArray(json, keyIdx);
    if (methods.isEmpty()) {
      throw new IllegalArgumentException(
          "method_patterns is present but empty in: " + configFile);
    }
    return methods;
  }

  private static List<String> extractStringArray(String json, int fromIndex) {
    int arrayStart = json.indexOf('[', fromIndex);
    int arrayEnd = json.indexOf(']', arrayStart);
    if (arrayStart < 0 || arrayEnd < 0) {
      return List.of();
    }
    String arrayContent = json.substring(arrayStart + 1, arrayEnd);
    List<String> result = new ArrayList<>();
    Matcher m = JSON_STRING.matcher(arrayContent);
    while (m.find()) {
      result.add(unescapeJsonString(m.group(1)));
    }
    return result;
  }

  private static String unescapeJsonString(String raw) {
    return raw.replace("\\\\", "\\").replace("\\\"", "\"").replace("\\/", "/");
  }
}
