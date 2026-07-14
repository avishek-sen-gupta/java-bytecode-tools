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
      "Output envelope: {\"refIndex\": {\"<sig>\": <body>, ...}}",
      "  No 'trace' key is emitted.",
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

  @Option(
      names = "--from",
      description =
          "Entry-point class (FQCN). When omitted, the whole program is indexed."
              + " Requires exactly one of --from-method or --from-line.")
  String fromClass;

  @Option(
      names = "--from-method",
      description = "Entry-point method name. Requires --from. Exclusive with --from-line.")
  String fromMethod;

  @Option(
      names = "--from-line",
      description =
          "Any source line within the entry-point method. Requires --from."
              + " Exclusive with --from-method.")
  Integer fromLine;

  @Override
  public void run() {
    try {
      validateRootOptions();
      long startMs = System.currentTimeMillis();

      BytecodeTracer tracer = new BytecodeTracer(parent.classpath, parent.prefixes, callGraphFile);
      ForwardTracer forwardTracer = new ForwardTracer(tracer);
      Function<String, List<ForwardTracer.CallSite>> calleeProvider =
          forwardTracer.buildCalleeProvider();

      if (isRooted()) {
        ForwardTracer.CallGraphMaps maps = forwardTracer.loadCallGraphMaps();
        runRooted(tracer, forwardTracer, calleeProvider, maps);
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

  private boolean isRooted() {
    return fromClass != null && !fromClass.isBlank();
  }

  private void validateRootOptions() {
    if (!isRooted()) {
      if (fromMethod != null || fromLine != null) {
        throw new IllegalArgumentException("--from-method and --from-line require --from");
      }
      return;
    }
    boolean hasMethod = fromMethod != null && !fromMethod.isBlank();
    boolean hasLine = fromLine != null;
    if (hasMethod == hasLine) {
      throw new IllegalArgumentException(
          "--from requires exactly one of --from-method or --from-line");
    }
  }

  private void runWholeProgram(
      BytecodeTracer tracer,
      ForwardTracer forwardTracer,
      Function<String, List<ForwardTracer.CallSite>> calleeProvider)
      throws Exception {
    System.err.println("[cfg-index] Loading project classes...");
    Map<String, SootMethod> sigToMethod = indexProjectMethods(tracer);
    System.err.println("[cfg-index] Found " + sigToMethod.size() + " methods with bodies");
    forwardTracer.writeCfgIndex(sigToMethod, calleeProvider, cfgOutput);
  }

  private void runRooted(
      BytecodeTracer tracer,
      ForwardTracer forwardTracer,
      Function<String, List<ForwardTracer.CallSite>> calleeProvider,
      ForwardTracer.CallGraphMaps maps)
      throws Exception {
    SootMethod root =
        fromMethod != null && !fromMethod.isBlank()
            ? tracer.resolveMethodByName(fromClass, fromMethod)
            : tracer.resolveMethod(fromClass, fromLine);
    String rootSig = root.getSignature().toString();
    System.err.println("[cfg-index] Root: " + rootSig);

    List<String> seededFrom = maps.seededFrom();
    if (!seededFrom.isEmpty() && !seededFrom.contains(rootSig)) {
      throw new IllegalArgumentException(
          "this call graph is root-seeded from\n  "
              + String.join("\n  ", seededFrom)
              + "\nIt cannot answer a query rooted at\n  "
              + rootSig
              + "\nRe-run buildcg with --from for that root, or without --from for a"
              + " whole-program graph.");
    }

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
    RootedDiscovery.Discovered found = discovery.discoverFrom(rootSig, root);

    System.err.println(
        "[cfg-index] Reachable from root: " + found.sigToMethod().size() + " methods");
    forwardTracer.emitCfgIndex(found.discovery(), found.sigToMethod(), cfgOutput);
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
