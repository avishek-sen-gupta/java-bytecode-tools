package org.mojo.tools.bytecode.el;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.*;
import picocli.CommandLine;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

/**
 * Pre-computes a JSON map resolving JSF EL expressions to their target class and method.
 *
 * <p>Scans JSP files for EL expressions, reads a bean registry JSON for the bean→class mapping, and
 * uses reflection against loaded application classes to walk property chains.
 *
 * <p>Run with application JARs on the classpath:
 *
 * <pre>
 * bean-registry --web-xml WEB-INF/web.xml \
 *   | java -cp tool.jar:app-jars/* tools.bytecode.el.ElPrecompute \
 *       --bean-registry - --jsps /path/to/jsps
 * </pre>
 */
@Command(
    name = "el-precompute",
    mixinStandardHelpOptions = true,
    description = "Resolve JSF EL expressions to target class + method via reflection")
public class ElPrecompute implements Runnable {

  @Option(
      names = "--bean-registry",
      required = true,
      description = "Path to bean-registry JSON (or - for stdin)")
  String beanRegistry;

  @Option(names = "--jsps", required = true, description = "Root directory of JSP files")
  Path jspsRoot;

  @Option(
      names = "--extensions",
      defaultValue = "jsp,jspf,xhtml",
      description = "Comma-separated file extensions to scan (default: jsp,jspf,xhtml)")
  String extensions;

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Option(
      names = "--app-classpath",
      description =
          "Colon-separated application JARs/directories for bean class loading."
              + " Typically the same classpath passed as the first positional arg to bytecode.sh.")
  String appClasspath;

  private final ObjectMapper mapper =
      new ObjectMapper()
          .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
          .enable(SerializationFeature.INDENT_OUTPUT);

  @Override
  public void run() {
    try {
      // 1. Load bean registry
      @SuppressWarnings("unchecked")
      Map<String, Object> registryData =
          "-".equals(beanRegistry)
              ? mapper.readValue(System.in, Map.class)
              : mapper.readValue(Files.readString(Path.of(beanRegistry)), Map.class);
      @SuppressWarnings("unchecked")
      Map<String, Map<String, String>> beans =
          (Map<String, Map<String, String>>) registryData.get("beans");
      Map<String, String> beanFqcns = new LinkedHashMap<>();
      for (var e : beans.entrySet()) beanFqcns.put(e.getKey(), e.getValue().get("fqcn"));
      System.err.printf("Loaded %d beans from registry%n", beanFqcns.size());

      // 2. Load bean classes via URLClassLoader so application JARs are visible
      ClassLoader beanLoader = buildBeanLoader();
      ClassFileIndex index = ClassFileIndex.over(appClasspath == null ? "" : appClasspath);
      Map<String, TypeModel> beanClasses = new LinkedHashMap<>();
      int reflected = 0;
      int fromClassFile = 0;
      int unreadable = 0;
      for (var registration : beanFqcns.entrySet()) {
        String beanName = registration.getKey();
        String fqcn = registration.getValue();
        TypeModel fromFile = ClassFileType.of(fqcn, index);
        try {
          beanClasses.put(
              beanName,
              RescuingType.of(ReflectedType.of(Class.forName(fqcn, false, beanLoader)), fromFile));
          reflected++;
        } catch (ClassNotFoundException | LinkageError ex) {
          // The load failed. Its own class file may still be readable -- a supertype absent from
          // the classpath is the common case, and the bean's own method table is intact. Every
          // registered bean gets an entry either way, so one that cannot be read is never
          // mistaken for a name nobody registered.
          if (ClassFileType.isReadable(fqcn, index)) {
            beanClasses.put(beanName, fromFile);
            fromClassFile++;
          } else {
            beanClasses.put(beanName, OpaqueType.named(fqcn));
            unreadable++;
          }
        }
      }
      System.err.printf(
          "Beans: %d reflected, %d read from class files, %d unreadable%n",
          reflected, fromClassFile, unreadable);

      // 3. Scan JSPs for occurrences
      Set<String> exts = new LinkedHashSet<>(Arrays.asList(extensions.split(",")));
      JspElScanner scanner = new JspElScanner(exts);
      List<ScannedExpression> occurrenceList = scanner.scanWithProvenance(jspsRoot);
      System.err.printf("Found %d EL occurrences%n", occurrenceList.size());

      // 4. Resolve each unique expression
      ELMethodResolver resolver = new ELMethodResolver(beanClasses);
      Set<String> uniqueExprs = new LinkedHashSet<>();
      for (ScannedExpression occ : occurrenceList) uniqueExprs.add(occ.expression());
      System.err.printf("Resolving %d unique expressions...%n", uniqueExprs.size());

      Map<String, Object> resolutions = new LinkedHashMap<>();
      Map<String, Integer> byReason = new LinkedHashMap<>();
      int resolvedCount = 0;
      int conditionalCount = 0;
      for (String expr : uniqueExprs) {
        ElResolution r = resolver.resolveChain(expr);
        Map<String, Object> entry = new LinkedHashMap<>();
        entry.put("kind", r.kind().name().toLowerCase());
        entry.put("chain", r.chain().stream().map(this::stepToMap).toList());
        if (r.terminal() != null) {
          entry.put(
              "terminal",
              Map.of(
                  "declaring_class", r.terminal().declaringClass(),
                  "method_name", r.terminal().methodName()));
        } else {
          entry.put("terminal", null);
        }
        entry.put("unresolved_reason", r.reason().json());
        if (!r.detail().isEmpty()) entry.put("reason", r.detail());
        byReason.merge(r.reason().json(), 1, Integer::sum);
        resolutions.put(expr, entry);
        if (r.kind() == ElKind.CONDITIONAL) conditionalCount++;
        else if (r.kind() != ElKind.UNRESOLVED) resolvedCount++;
      }
      System.err.printf("Resolved %d / %d expressions%n", resolvedCount, uniqueExprs.size());

      // 5. Build output
      Map<String, Object> out = new LinkedHashMap<>();
      // A LinkedHashMap, not Map.of: the entries exceed that factory's ten-pair ceiling once the
      // per-reason breakdown is added, and the insertion order makes the emitted JSON stable.
      Map<String, Object> metadata = new LinkedHashMap<>();
      metadata.put("tool", "el-precompute");
      metadata.put("jsps_root", jspsRoot.toString());
      metadata.put("bean_registry", beanRegistry);
      metadata.put("total_occurrences", occurrenceList.size());
      metadata.put("unique_expressions", uniqueExprs.size());
      metadata.put("resolved", resolvedCount);
      metadata.put("conditional", conditionalCount);
      metadata.put("unresolved", uniqueExprs.size() - resolvedCount - conditionalCount);
      metadata.put("unresolved_by_reason", byReason);
      metadata.put("bean_count", beanFqcns.size());
      metadata.put("beans_reflected", reflected);
      metadata.put("beans_read_from_class_file", fromClassFile);
      metadata.put("beans_unreadable", unreadable);
      out.put("metadata", metadata);
      out.put("resolutions", resolutions);
      out.put(
          "occurrences",
          occurrenceList.stream()
              .map(o -> Map.of("file", o.file(), "expression", o.expression()))
              .toList());

      if (output != null) {
        Files.createDirectories(outputParent(output));
        mapper.writeValue(output.toFile(), out);
        System.err.println("Output: " + output);
      } else {
        System.out.println(mapper.writeValueAsString(out));
      }

    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      e.printStackTrace(System.err);
      System.exit(1);
    }
  }

  private Map<String, Object> stepToMap(ChainStep step) {
    return switch (step) {
      case PropertyStep s -> {
        Map<String, Object> m = new LinkedHashMap<>();
        m.put("step", "property");
        m.put("property", s.property());
        m.put("declaring_class", s.declaringClass());
        m.put("getter", s.getter());
        m.put("return_type", s.returnType());
        m.put("element_type", s.elementType());
        yield m;
      }
      case IndexStep s -> Map.of("step", "index", "resolved_type", s.resolvedType());
      case ConditionalStep s ->
          Map.of(
              "step", "conditional",
              "true_branch", branchToMap(s.trueBranch()),
              "false_branch", branchToMap(s.falseBranch()));
    };
  }

  private Map<String, Object> branchToMap(Branch b) {
    Map<String, Object> m = new LinkedHashMap<>();
    m.put("kind", b.kind().name().toLowerCase());
    m.put("unresolved_reason", b.reason().json());
    m.put(
        "terminal",
        b.terminal() == null
            ? null
            : Map.of(
                "declaring_class", b.terminal().declaringClass(),
                "method_name", b.terminal().methodName()));
    m.put("chain", b.chain().stream().map(this::stepToMap).toList());
    if (!b.detail().isEmpty()) m.put("reason", b.detail());
    return m;
  }

  static Path outputParent(Path output) {
    return output.toAbsolutePath().getParent();
  }

  private ClassLoader buildBeanLoader() {
    if (appClasspath == null || appClasspath.isBlank()) {
      return getClass().getClassLoader();
    }
    URL[] urls =
        Arrays.stream(appClasspath.split(":"))
            .filter(p -> !p.isBlank())
            .map(
                p -> {
                  try {
                    return Paths.get(p).toUri().toURL();
                  } catch (Exception e) {
                    throw new RuntimeException("Invalid classpath entry: " + p, e);
                  }
                })
            .toArray(URL[]::new);
    return new URLClassLoader(urls, getClass().getClassLoader());
  }

  public static void main(String[] args) {
    System.exit(new CommandLine(new ElPrecompute()).execute(args));
  }
}
