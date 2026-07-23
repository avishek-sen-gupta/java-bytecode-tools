package org.mojo.tools.bytecode.cli;

import java.nio.file.Path;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.BytecodeTracer;
import org.mojo.tools.bytecode.CalleeClassifier;
import org.mojo.tools.bytecode.ForwardTracer;
import org.mojo.tools.bytecode.RootedDiscovery;
import picocli.CommandLine.Command;
import picocli.CommandLine.Mixin;
import picocli.CommandLine.Option;
import sootup.core.model.SootMethod;

@Command(
    name = "cfg-index",
    mixinStandardHelpOptions = true,
    description = {
      "CFG index — dumps a full MethodCFG for every indexed method.",
      "",
      "Without --from: whole-program. Every method with a body is included.",
      "With --from: rooted. Only methods reachable from the entry point are",
      "  discovered and built, which is dramatically cheaper on a large codebase.",
      "",
      "Callees in the project are marked as ref leaves; callees outside the",
      "project are marked as filtered leaves. The schema is identical either way.",
      "",
      "Without --from: {\"refIndex\": {\"<sig>\": <body>, ...}}",
      "With --from: {\"trace\": <body>, \"refIndex\": {\"<sig>\": <body>, ...}}",
      "  'trace' is the root method's own CFG; 'refIndex' holds every other reachable method.",
    })
class CfgIndexCommand extends BaseCommand {

  @Option(
      names = "--call-graph",
      required = true,
      description =
          "Call graph JSON from buildcg. REQUIRED: cfg-index is layered on buildcg. The call graph"
              + " is what resolves a virtual call to its concrete implementation; without it an"
              + " interface call resolves to the declared (abstract, bodiless) type, is classified"
              + " FILTERED, and the walk dead-ends at the abstraction boundary -- silently.")
  Path callGraphFile;

  @Option(names = "--cfg-output", required = true, description = "Write CFG index JSON here")
  Path cfgOutput;

  @Mixin RootOptions root;

  @Override
  public void run() {
    try {
      root.validate();
      long startMs = System.currentTimeMillis();

      BytecodeTracer tracer = new BytecodeTracer(parent.classpath, parent.prefixes, callGraphFile);
      ForwardTracer forwardTracer = new ForwardTracer(tracer);
      Function<String, List<ForwardTracer.CallSite>> calleeProvider =
          forwardTracer.buildCalleeProvider();

      if (root.isRooted()) {
        runRooted(tracer, forwardTracer, calleeProvider);
      } else {
        runWholeProgram(tracer, forwardTracer, calleeProvider);
      }

      long elapsed = (System.currentTimeMillis() - startMs) / 1000;
      System.err.println("[cfg-index] Total time: " + elapsed + "s");
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  private void runWholeProgram(
      BytecodeTracer tracer,
      ForwardTracer forwardTracer,
      Function<String, List<ForwardTracer.CallSite>> calleeProvider)
      throws Exception {
    forwardTracer.assertWholeProgram();

    System.err.println("[cfg-index] Loading project classes...");
    Map<String, SootMethod> sigToMethod = indexProjectMethods(tracer);
    System.err.println("[cfg-index] Found " + sigToMethod.size() + " methods with bodies");
    forwardTracer.writeCfgIndex(sigToMethod, calleeProvider, cfgOutput);
  }

  private void runRooted(
      BytecodeTracer tracer,
      ForwardTracer forwardTracer,
      Function<String, List<ForwardTracer.CallSite>> calleeProvider)
      throws Exception {
    SootMethod rootMethod = root.resolve(tracer);
    String rootSig = rootMethod.getSignature().toString();
    System.err.println("[cfg-index] Root: " + rootSig);

    forwardTracer.assertCanAnswer(rootSig);

    CalleeClassifier classifier =
        new CalleeClassifier(tracer.getView(), tracer.getProjectPrefixes());
    if (!classifier.inProject(rootSig)) {
      throw new IllegalArgumentException(
          "--from root "
              + rootSig
              + " is outside the active --prefix filter "
              + tracer.getProjectPrefixes()
              + "; a rooted index built from it would not be a subset of the whole-program index");
    }
    RootedDiscovery discovery = new RootedDiscovery(classifier, calleeProvider);
    RootedDiscovery.Discovered found = discovery.discoverFrom(rootSig, rootMethod);

    System.err.println(
        "[cfg-index] Reachable from root: " + found.sigToMethod().size() + " methods");
    forwardTracer.emitEnvelope(
        found.discovery(),
        found.sigToMethod(),
        rootSig,
        root.fromClass(),
        root.fromLine(),
        cfgOutput);
  }

  private Map<String, SootMethod> indexProjectMethods(BytecodeTracer tracer) {
    return tracer.getProjectClasses().stream()
        .flatMap(cls -> cls.getMethods().stream())
        .filter(SootMethod::hasBody)
        .collect(
            Collectors.toMap(
                m -> m.getSignature().toString(), m -> m, (a, b) -> a, LinkedHashMap::new));
  }
}
