package org.mojo.tools.bytecode.el;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.nio.file.Files;
import java.nio.file.Path;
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

  private final ObjectMapper mapper =
      new ObjectMapper()
          .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
          .enable(SerializationFeature.INDENT_OUTPUT);

  @Override
  public void run() {
    try {
      // 1. Load bean registry JSON → name → FQCN
      @SuppressWarnings("unchecked")
      Map<String, Object> registryData;
      if ("-".equals(beanRegistry)) {
        registryData = mapper.readValue(System.in, Map.class);
      } else {
        registryData = mapper.readValue(Files.readString(Path.of(beanRegistry)), Map.class);
      }
      @SuppressWarnings("unchecked")
      Map<String, Map<String, String>> beans =
          (Map<String, Map<String, String>>) registryData.get("beans");
      Map<String, String> beanFqcns = new LinkedHashMap<>();
      for (var entry : beans.entrySet()) {
        beanFqcns.put(entry.getKey(), entry.getValue().get("fqcn"));
      }
      System.err.printf("Loaded %d beans from registry%n", beanFqcns.size());

      // 2. Load classes into bean registry
      Map<String, Class<?>> beanClasses = new LinkedHashMap<>();
      int loadFailures = 0;
      for (var entry : beanFqcns.entrySet()) {
        try {
          beanClasses.put(entry.getKey(), Class.forName(entry.getValue()));
        } catch (ClassNotFoundException | NoClassDefFoundError | ExceptionInInitializerError e) {
          loadFailures++;
        }
      }
      System.err.printf("Loaded %d bean classes (%d failed)%n", beanClasses.size(), loadFailures);

      // 3. Scan JSPs for EL expressions
      Set<String> exts = new LinkedHashSet<>(Arrays.asList(extensions.split(",")));
      JspElScanner scanner = new JspElScanner(exts);
      Set<String> expressions = scanner.scan(jspsRoot);
      System.err.printf("Found %d unique EL expressions%n", expressions.size());

      // 4. Resolve each expression
      ELMethodResolver resolver = new ELMethodResolver(beanClasses);
      Map<String, Map<String, String>> resolved = new LinkedHashMap<>();
      int resolvedCount = 0;

      for (String expr : expressions) {
        ELMethodResolver.ResolvedMethod result = resolver.resolveWithGenerics(expr);
        if (result == null) {
          result = resolver.resolve(expr);
        }
        if (result != null) {
          resolved.put(
              expr,
              Map.of(
                  "declaring_class", result.getDeclaringClass().getName(),
                  "method_name", result.getMethodName()));
          resolvedCount++;
        }
      }

      System.err.printf("Resolved %d / %d expressions%n", resolvedCount, expressions.size());

      // 5. Build output
      Map<String, Object> out = new LinkedHashMap<>();
      out.put(
          "metadata",
          Map.of(
              "bean_registry",
              beanRegistry,
              "jsps_root",
              jspsRoot.toString(),
              "total_expressions",
              expressions.size(),
              "resolved_count",
              resolvedCount,
              "unresolved_count",
              expressions.size() - resolvedCount,
              "bean_count",
              beanFqcns.size(),
              "bean_load_failures",
              loadFailures));
      out.put("resolved", resolved);

      // 6. Write output
      if (output != null) {
        Files.createDirectories(output.getParent());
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

  public static void main(String[] args) {
    System.exit(new CommandLine(new ElPrecompute()).execute(args));
  }
}
