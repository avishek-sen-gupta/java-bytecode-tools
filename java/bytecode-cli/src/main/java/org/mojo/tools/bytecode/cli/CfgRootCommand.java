package org.mojo.tools.bytecode.cli;

import java.nio.file.Path;
import java.util.List;
import java.util.function.Function;
import org.mojo.tools.bytecode.BytecodeTracer;
import org.mojo.tools.bytecode.CalleeClassifier;
import org.mojo.tools.bytecode.ForwardTracer;
import org.mojo.tools.bytecode.RootedDiscovery;
import picocli.CommandLine.Command;
import picocli.CommandLine.Mixin;
import picocli.CommandLine.Option;
import sootup.core.model.SootMethod;

@Command(
    name = "cfg-root",
    mixinStandardHelpOptions = true,
    description = {
      "CFG root — dumps a full MethodCFG for every method reachable from --from.",
      "",
      "--from is required and names exactly one method. Only methods reachable",
      "from the entry point are discovered and built, which keeps the build bounded on a",
      "large codebase. Whole-program mode does not exist.",
      "",
      "Callees in the project are marked as ref leaves; callees outside the",
      "project are marked as filtered leaves.",
      "",
      "Output: {\"trace\": <body>, \"refIndex\": {\"<sig>\": <body>, ...}}",
      "  'trace' is the root method's own CFG; 'refIndex' holds every other reachable method.",
    })
class CfgRootCommand extends BaseCommand {

  @Option(
      names = "--call-graph",
      required = true,
      description =
          "Call graph JSON from buildcg. REQUIRED: cfg-root is layered on buildcg. The call graph"
              + " is what resolves a virtual call to its concrete implementation; without it an"
              + " interface call resolves to the declared (abstract, bodiless) type, is classified"
              + " FILTERED, and the walk dead-ends at the abstraction boundary -- silently.")
  Path callGraphFile;

  @Option(names = "--cfg-output", required = true, description = "Write CFG index JSON here")
  Path cfgOutput;

  @Option(names = "--ir-output", description = "Also write the reaching-conditions IR sidecar here")
  Path irOutput;

  @Mixin RootOptions root;

  @Override
  public void run() {
    try {
      if (!root.isRooted()) {
        throw new IllegalArgumentException(
            "cfg-root requires --from naming exactly one method. Whole-program mode was removed;"
                + " a root keeps the build bounded to the reachable set.");
      }
      long startMs = System.currentTimeMillis();

      BytecodeTracer tracer = new BytecodeTracer(parent.classpath, parent.prefixes, callGraphFile);
      ForwardTracer forwardTracer = new ForwardTracer(tracer);
      Function<String, List<ForwardTracer.CallSite>> calleeProvider =
          forwardTracer.buildCalleeProvider();

      runRooted(tracer, forwardTracer, calleeProvider);

      long elapsed = (System.currentTimeMillis() - startMs) / 1000;
      System.err.println("[cfg-root] Total time: " + elapsed + "s");
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  /** The envelope reports where the root starts; with no --from-line to echo, that is its body. */
  private int firstLineOf(SootMethod method, BytecodeTracer tracer) {
    return method.getBody().getStmtGraph().getNodes().stream()
        .mapToInt(tracer.getStmtAnalyzer()::stmtLine)
        .filter(line -> line > 0)
        .min()
        .orElse(0);
  }

  private void runRooted(
      BytecodeTracer tracer,
      ForwardTracer forwardTracer,
      Function<String, List<ForwardTracer.CallSite>> calleeProvider)
      throws Exception {
    SootMethod rootMethod = root.resolveSingle(tracer);
    String rootSig = rootMethod.getSignature().toString();
    System.err.println("[cfg-root] Root: " + rootSig);

    forwardTracer.assertCanAnswer(rootSig);

    CalleeClassifier classifier =
        new CalleeClassifier(tracer.getView(), tracer.getProjectPrefixes());
    if (!classifier.inProject(rootSig)) {
      throw new IllegalArgumentException(
          "--from root "
              + rootSig
              + " is outside the active --prefix filter "
              + tracer.getProjectPrefixes()
              + "; a rooted index requires its root to be a project method");
    }
    RootedDiscovery discovery = new RootedDiscovery(classifier, calleeProvider);
    RootedDiscovery.Discovered found = discovery.discoverFrom(rootSig, rootMethod);

    System.err.println(
        "[cfg-root] Reachable from root: " + found.sigToMethod().size() + " methods");
    forwardTracer.emitEnvelope(
        found.discovery(),
        found.sigToMethod(),
        rootSig,
        rootMethod.getSignature().getDeclClassType().getFullyQualifiedName(),
        firstLineOf(rootMethod, tracer),
        cfgOutput);

    if (irOutput != null) {
      new org.mojo.tools.bytecode.index.IrSidecarWriter()
          .write(found.sigToMethod().values(), irOutput);
    }
  }
}
