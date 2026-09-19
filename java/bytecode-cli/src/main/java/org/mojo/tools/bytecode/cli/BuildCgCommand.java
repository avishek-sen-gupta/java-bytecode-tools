package org.mojo.tools.bytecode.cli;

import com.fasterxml.jackson.core.JsonEncoding;
import com.fasterxml.jackson.core.JsonGenerator;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import org.mojo.tools.bytecode.BytecodeTracer;
import org.mojo.tools.bytecode.CallGraphBuilder;
import org.mojo.tools.bytecode.cli.output.CallGraphJsonWriter;
import picocli.CommandLine.Command;
import picocli.CommandLine.Mixin;
import picocli.CommandLine.Model.CommandSpec;
import picocli.CommandLine.Option;
import picocli.CommandLine.ParameterException;
import picocli.CommandLine.Spec;

@Command(
    name = "buildcg",
    mixinStandardHelpOptions = true,
    description = {
      "Build the whole-program call graph from compiled .class files.",
      "",
      "Output: JSON map of caller signature → list of callee signatures.",
      "  {\"<Class: ReturnType method(Args)>\": [\"<callee-sig>\", ...], ...}",
      "",
      "Without --from or --seeds: whole-program. With either: CHA is seeded from just",
      "  those roots, producing an identical forward tree restricted to what they can",
      "  reach -- much cheaper on a large codebase. The output records which root(s) it",
      "  was seeded from so downstream consumers (cfg-root, calltree, jspmap, cfg-ui)",
      "  can refuse queries it can't answer.",
      "",
      "--seeds takes MANY roots from a file, and accepts a class FQCN as shorthand for",
      "  every method it declares. Use it when the entry points are a framework's",
      "  business rather than a main(): seed the classes you own, and let CHA reach the",
      "  rest through the ones you merely depend on.",
      "",
      "The output file is consumed by cfg-root (--call-graph), calltree (--callgraph),",
      "jspmap (--call-graph), and cfg-ui (--call-graph).",
      "Build it once and reuse; rebuild only when classes change."
    })
class BuildCgCommand extends BaseCommand {

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Option(
      names = "--seeds",
      description =
          "File of CHA roots, one per line: a full method signature '<C: R m(A)>' or a class"
              + " FQCN meaning every non-abstract method it declares. Blank lines and lines"
              + " starting with # are ignored. Exclusive with --from.")
  Path seeds;

  @Option(
      names = "--dispatch-scope",
      description =
          "Which receiver types get virtual-call subtype expansion: 'all' (default) or"
              + " 'project', meaning only types inside --prefix. Use 'project' when the classpath"
              + " carries an application server: CHA's cost is the sum of subtype-set sizes over"
              + " call sites, and the big sets are library-rooted (java.io.Serializable can resolve"
              + " to five figures), which is also where the least useful edges come from."
              + " Requires --prefix.")
  DispatchScope dispatchScope = DispatchScope.all;

  /** Lower-case on purpose: picocli renders the constant names in --help and error messages. */
  enum DispatchScope {
    all,
    project
  }

  @Mixin RootOptions root;

  @Spec CommandSpec spec;

  @Override
  public void run() {
    try {
      validateOptions();
      var tracer = createTracer(dispatchScope == DispatchScope.project);
      CallGraphBuilder.CallGraphResult result = buildGraph(tracer);
      CallGraphJsonWriter writer = new CallGraphJsonWriter();
      if (output != null) {
        Path parentDir = output.getParent();
        if (parentDir != null) {
          Files.createDirectories(parentDir);
        }
        try (JsonGenerator gen = mapper.createGenerator(output.toFile(), JsonEncoding.UTF8)) {
          writer.write(gen, result);
        }
        System.err.println("Wrote call graph to " + output);
      } else {
        try (JsonGenerator gen = mapper.createGenerator(System.out, JsonEncoding.UTF8)) {
          writer.write(gen, result);
        }
        System.out.println();
      }
    } catch (ParameterException e) {
      throw e;
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  private void validateOptions() {
    try {
      root.validate();
    } catch (IllegalArgumentException e) {
      throw new ParameterException(spec.commandLine(), e.getMessage());
    }
    if (seeds != null && root.isRooted()) {
      throw new ParameterException(spec.commandLine(), "--seeds and --from are mutually exclusive");
    }
    if (dispatchScope == DispatchScope.project && parent.prefixes.isEmpty()) {
      throw new ParameterException(
          spec.commandLine(), "--dispatch-scope project requires at least one --prefix");
    }
  }

  /**
   * A seed file with nothing usable in it, a {@code --from} naming no such method, and a spec list
   * matching nothing are all USER INPUT, not defects: {@link ParameterException} is picocli's idiom
   * for that, and its handler prints the message with no stack trace. Anything else -- a SootUp
   * failure, an I/O error -- is a genuine defect and must stay loud.
   */
  private CallGraphBuilder.CallGraphResult buildGraph(BytecodeTracer tracer) throws IOException {
    try {
      List<String> rootSpecs =
          seeds != null
              ? readSeeds(seeds)
              : root.isRooted()
                  ? List.of(root.resolve(tracer).getSignature().toString())
                  : List.of();
      return new CallGraphBuilder(tracer).buildCallGraph(rootSpecs);
    } catch (IllegalArgumentException e) {
      throw new ParameterException(spec.commandLine(), e.getMessage());
    }
  }

  /**
   * Reads the seed file, dropping blanks and {@code #} comments and de-duplicating while preserving
   * order. A signature contains spaces, so lines are trimmed but never split.
   */
  private static List<String> readSeeds(Path file) throws IOException {
    Set<String> specs = new LinkedHashSet<>();
    for (String line : Files.readAllLines(file)) {
      String s = line.trim();
      if (!s.isEmpty() && !s.startsWith("#")) specs.add(s);
    }
    if (specs.isEmpty()) {
      throw new IllegalArgumentException("--seeds file has no roots in it: " + file);
    }
    return List.copyOf(specs);
  }
}
