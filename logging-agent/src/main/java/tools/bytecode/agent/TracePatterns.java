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
   * <p>With no {@code opaque_call_patterns} configured every call site is probed, which is the
   * behaviour every existing config already has. Configuring it narrows probing to the owners
   * named, which is how a method with thousands of call sites is kept under the 64K bytecode
   * limit.
   */
  boolean matchesOpaqueCall(String owner) {
    if (opaqueCallPatterns.isEmpty()) {
      return true;
    }
    String dotName = owner.replace('/', '.');
    return opaqueCallPatterns.stream().anyMatch(p -> p.matcher(dotName).matches());
  }

  /** Whether opaque_call_patterns was configured at all, as opposed to defaulting to everything. */
  boolean hasOpaqueCallPatterns() {
    return !opaqueCallPatterns.isEmpty();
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

  private static List<Pattern> parseOpaqueCallPatterns(String json, Path configFile) {
    int keyIdx = json.indexOf("\"opaque_call_patterns\"");
    if (keyIdx < 0) {
      return List.of();
    }
    List<String> raw = extractStringArray(json, keyIdx);
    if (raw.isEmpty()) {
      throw new IllegalArgumentException(
          "opaque_call_patterns is present but empty in: "
              + configFile
              + " — omit the key to probe every call site");
    }
    return raw.stream().map(Pattern::compile).toList();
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
