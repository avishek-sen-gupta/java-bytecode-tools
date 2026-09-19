package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSignature;
import sootup.java.core.JavaSootClass;

/**
 * Builds a call graph restricted to the methods that can REACH a set of targets, without running
 * CHA at all.
 *
 * <p>The output is not a reverse call graph: edges remain caller to callee. What is reversed is the
 * SEARCH. The artifact is a forward-edged call graph restricted to a backward slice, and it carries
 * PATH EDGES ONLY — a caller's non-path call sites are absent, which {@code seededTo} exists to
 * announce.
 *
 * <p>Bridge methods need no special handling: a bridge is discovered as an ordinary caller, and
 * {@link CallGraphBuilder#collapseBridgeMethods} then rewrites {@code caller -> bridge -> real}.
 * Bridge DETECTION is whole-program regardless of scope because it reads a modifier flag.
 *
 * <p>A {@code <clinit>} is a sound CALLER and an unsound TARGET, and the two halves are
 * independent. Its body is indexed like any other, so a static initialiser that reaches a target
 * appears in the slice. But the edges INTO a {@code <clinit>} come from {@code
 * AbstractCallGraphAlgorithm.resolveAllStaticInitializerCalls}, which fires on field reads and
 * {@code new} — not invoke expressions — so {@link BackwardResolver} cannot find them. Which
 * methods a class spec may therefore expand onto is {@link
 * MethodSpecResolver.ClassExpansion#ONLY_BACKWARD_REACHABLE}.
 */
public class BackwardCallGraphBuilder {

  private static final Logger log = LoggerFactory.getLogger(BackwardCallGraphBuilder.class);

  private final BytecodeTracer tracer;
  private final CallGraphBuilder forwardBuilder;
  private final MethodSpecResolver specResolver;

  public BackwardCallGraphBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
    this.forwardBuilder = new CallGraphBuilder(tracer);
    this.specResolver =
        new MethodSpecResolver(
            MethodSpecResolver.SpecKind.TARGET,
            MethodSpecResolver.ClassExpansion.ONLY_BACKWARD_REACHABLE);
  }

  public CallGraphBuilder.CallGraphResult buildBackwardSlice(List<String> targetSpecs) {
    long totalStart = System.currentTimeMillis();
    List<JavaSootClass> projectClasses = tracer.getProjectClasses();
    log.info("[buildcg-to] Loaded {} classes.", projectClasses.size());

    Map<String, MethodSignature> projectMethods = projectMethodsBySignature(projectClasses);
    List<MethodSignature> targets = specResolver.resolve(projectClasses, targetSpecs);

    Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index =
        new CallSiteIndex(tracer).build(projectClasses);
    BackwardResolver resolver = new BackwardResolver(tracer.getView(), index);

    Slice slice = walkBackward(resolver, projectMethods, targets);

    // Every caller is enqueued the first time it is seen and so is itself visited; the callers and
    // the callees of the slice are both already in `visited`, and it is the whole body-scan scope.
    CallGraphBuilder.BodyExtras extras =
        forwardBuilder.scanBodyExtras(projectClasses, slice.visited());

    Map<String, List<String>> pathEdges = orderedGraph(slice.graph());
    Map<String, List<String>> graph =
        forwardBuilder.collapseBridgeMethods(pathEdges, extras.bridgeSigs());
    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites =
        forwardBuilder.collapseCallsiteBridges(
            orderedCallsites(slice.callsites()), extras.bridgeSigs(), pathEdges);

    log.info(
        "[buildcg-to] Complete: {} callers reaching {} target(s). Total: {}",
        graph.size(),
        targets.size(),
        String.format("%.1fs", (System.currentTimeMillis() - totalStart) / 1000.0));

    return new CallGraphBuilder.CallGraphResult(
        graph,
        Collections.unmodifiableMap(callsites),
        Collections.unmodifiableMap(extras.methodLines()),
        List.of(),
        targets.stream().map(MethodSignature::toString).sorted().toList());
  }

  /** What the walk accumulates: path edges, their call sites, and every method reached. */
  private record Slice(
      Map<String, Set<String>> graph,
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites,
      Set<String> visited) {}

  /**
   * The fixpoint. A method enters {@code visited} when its callers are asked for, so a cycle is
   * traversed exactly once and the loop terminates on any graph. This is the one imperative core
   * here; everything else it hands out is ordered and copied.
   */
  private Slice walkBackward(
      BackwardResolver resolver,
      Map<String, MethodSignature> projectMethods,
      List<MethodSignature> targets) {
    Map<String, Set<String>> graph = new HashMap<>();
    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites = new HashMap<>();
    Set<String> visited = new LinkedHashSet<>();

    List<MethodSignature> frontier = targets;
    int level = 0;
    while (!frontier.isEmpty()) {
      log.info(
          "[buildcg-to] Backward level {}: {} method(s) on the frontier", level++, frontier.size());
      List<MethodSignature> next = new ArrayList<>();
      for (MethodSignature target : frontier) {
        if (!visited.add(target.toString())) continue;
        for (CallSiteIndex.CallSiteEntry entry : resolver.callersOf(target)) {
          graph
              .computeIfAbsent(entry.callerSig(), k -> new LinkedHashSet<>())
              .add(target.toString());
          callsites
              .computeIfAbsent(entry.callerSig(), k -> new HashMap<>())
              .computeIfAbsent(target.toString(), k -> new ArrayList<>())
              .add(new CallGraphBuilder.CallSiteRef(entry.stmtId(), entry.line()));
          if (!visited.contains(entry.callerSig())) {
            next.add(signatureOf(projectMethods, entry.callerSig()));
          }
        }
      }
      frontier = next;
    }
    return new Slice(graph, callsites, visited);
  }

  /**
   * Keyed exactly as {@link CallSiteIndex} scans — {@code hasBody()} and nothing else. Any narrower
   * filter here makes {@link #signatureOf} a whole-run crash on the first caller the two scans
   * disagree about.
   */
  private Map<String, MethodSignature> projectMethodsBySignature(
      List<JavaSootClass> projectClasses) {
    return projectClasses.stream()
        .flatMap(c -> c.getMethods().stream())
        .filter(SootMethod::hasBody)
        .map(SootMethod::getSignature)
        .collect(Collectors.toMap(MethodSignature::toString, s -> s, (a, b) -> a));
  }

  /**
   * Every caller the index can name is a body-bearing project method, so this map is total over the
   * walk's inputs. Resolving the string through the view instead — once per discovered EDGE, not
   * once per method — would repeat work the class scan already did, and would answer {@code null}
   * for a caller the view holds only partially.
   */
  private MethodSignature signatureOf(Map<String, MethodSignature> projectMethods, String sig) {
    MethodSignature found = projectMethods.get(sig);
    if (found == null) {
      throw new IllegalStateException(
          "the call-site index named a caller the project scan did not: " + sig);
    }
    return found;
  }

  private Map<String, List<String>> orderedGraph(Map<String, Set<String>> raw) {
    Map<String, List<String>> ordered = new LinkedHashMap<>();
    raw.keySet().stream()
        .sorted()
        .forEach(caller -> ordered.put(caller, raw.get(caller).stream().sorted().toList()));
    return ordered;
  }

  private Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> orderedCallsites(
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> raw) {
    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> ordered = new LinkedHashMap<>();
    raw.keySet().stream()
        .sorted()
        .forEach(caller -> ordered.put(caller, orderedSites(raw.get(caller))));
    return ordered;
  }

  /**
   * The call-site sort here looks redundant against {@link
   * CallGraphBuilder#collapseCallsiteBridges}, which re-sorts with the same comparator — but only
   * when there is a bridge to collapse. On a classpath with no bridge methods at all that method
   * returns its input untouched, and this is then the only thing standing between the parallel
   * call-site index and non-deterministic output.
   */
  private Map<String, List<CallGraphBuilder.CallSiteRef>> orderedSites(
      Map<String, List<CallGraphBuilder.CallSiteRef>> raw) {
    Map<String, List<CallGraphBuilder.CallSiteRef>> ordered = new LinkedHashMap<>();
    raw.keySet().stream()
        .sorted()
        .forEach(
            callee ->
                ordered.put(
                    callee,
                    raw.get(callee).stream().sorted(CallGraphBuilder.CALL_SITE_ORDER).toList()));
    return ordered;
  }
}
