package org.mojo.tools.bytecode.cli;

import com.fasterxml.jackson.core.JsonEncoding;
import com.fasterxml.jackson.core.JsonGenerator;
import java.nio.file.Files;
import java.nio.file.Path;
import org.mojo.tools.bytecode.CallGraphBuilder;
import org.mojo.tools.bytecode.cli.output.CallGraphJsonWriter;
import picocli.CommandLine.Command;
import picocli.CommandLine.Mixin;
import picocli.CommandLine.Option;

@Command(
    name = "buildcg",
    mixinStandardHelpOptions = true,
    description = {
      "Build the whole-program call graph from compiled .class files.",
      "",
      "Output: JSON map of caller signature → list of callee signatures.",
      "  {\"<Class: ReturnType method(Args)>\": [\"<callee-sig>\", ...], ...}",
      "",
      "Without --from: whole-program. With --from: CHA is seeded from just that root,",
      "  producing an identical forward tree restricted to what it can reach -- much",
      "  cheaper on a large codebase. The output records which root(s) it was seeded",
      "  from so downstream consumers (cfg-root, calltree, jspmap, cfg-ui) can refuse",
      "  queries it can't answer.",
      "",
      "The output file is consumed by cfg-root (--call-graph), calltree (--callgraph),",
      "jspmap (--call-graph), and cfg-ui (--call-graph).",
      "Build it once and reuse; rebuild only when classes change."
    })
class BuildCgCommand extends BaseCommand {

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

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

  @Override
  public void run() {
    try {
      root.validate();
      if (dispatchScope == DispatchScope.project && parent.prefixes.isEmpty()) {
        throw new IllegalArgumentException(
            "--dispatch-scope project requires at least one --prefix");
      }
      var tracer = createTracer(dispatchScope == DispatchScope.project);
      String rootSig = root.isRooted() ? root.resolve(tracer).getSignature().toString() : "";
      CallGraphBuilder.CallGraphResult result =
          new CallGraphBuilder(tracer).buildCallGraph(rootSig);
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
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }
}
