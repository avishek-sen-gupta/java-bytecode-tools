package org.mojo.tools.bytecode;

import com.fasterxml.jackson.annotation.JsonInclude;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.annotation.JsonNaming;
import java.util.*;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.ForkJoinPool;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.callgraph.CallGraph;
import sootup.callgraph.ClassHierarchyAnalysisAlgorithm;
import sootup.core.jimple.common.expr.JInterfaceInvokeExpr;
import sootup.core.jimple.common.expr.JVirtualInvokeExpr;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.Body;
import sootup.core.model.MethodModifier;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSignature;
import sootup.java.core.JavaSootClass;

/**
 * Builds a whole-program call graph from compiled .class files using SootUp's Class Hierarchy
 * Analysis algorithm. All non-abstract, body-having project methods are used as entry points,
 * giving whole-program coverage. For every virtual or interface call, all known subtypes are
 * included as targets regardless of instantiation — correct for DI-heavy codebases where objects
 * are rarely created with {@code new}.
 *
 * <p>Step 1 runs CHA to produce the caller→callee graph, extracting callsite line numbers directly
 * from the same {@code CallGraph.Call} objects CHA returns. Step 2 scans method bodies in parallel
 * to extract per-method source line ranges (and identify bridge methods) — it does NOT touch
 * callsite lines; those come exclusively from Step 1, so both outputs are keyed off one signature
 * space instead of two independently-walked ones. Step 3 collapses compiler-generated bridge
 * methods out of both outputs.
 */
public class CallGraphBuilder {

  private static final Logger log = LoggerFactory.getLogger(CallGraphBuilder.class);
  private static final int PHASE_PARALLELISM = Runtime.getRuntime().availableProcessors() * 2;

  private final BytecodeTracer tracer;
  private final StmtAnalyzer stmtAnalyzer;
  private final MethodSpecResolver specResolver;

  public CallGraphBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
    this.stmtAnalyzer = tracer != null ? tracer.getStmtAnalyzer() : new StmtAnalyzer();
    this.specResolver = new MethodSpecResolver(MethodSpecResolver.SpecKind.ROOT);
  }

  public record MethodLineRange(int lineStart, int lineEnd) {}

  /**
   * One invoke statement: the statement it lives in, and its source line.
   *
   * <p>{@code stmtId} and {@code line} are INDEPENDENT, and either may be absent. Absent means a
   * NULL field, which {@code NON_NULL} turns into an OMITTED JSON key — never a sentinel. An
   * empty-string stmtId reads as a valid id, and "has no stmtId" and "is unreachable" are meant to
   * be the same fact; a sentinel that looks like a value destroys that. Both fields are boxed for
   * exactly this reason: a primitive {@code int} cannot say "no line", which is why it used to say
   * {@code 0} instead.
   *
   * <ul>
   *   <li>no {@code stmtId} — the statement is in NO basic block (unreachable). It may still carry
   *       a real line.
   *   <li>no {@code line} — a synthetic or bridge statement with no source position. It IS in a
   *       block, so it still has an id.
   *   <li>{@code declaredOnly} — the target is the signature the bytecode's invoke instruction
   *       names, not one CHA resolved to. Every virtual and interface dispatch records it alongside
   *       whatever CHA found, so it means "as written", NOT "unimplemented". A statement whose
   *       targets are ALL declaredOnly is one nothing on the classpath implements: CHA is defined
   *       over runtime targets, so an interface with no implementor resolves to the empty set and
   *       the invoke would otherwise leave no trace at all. Null rather than false when the target
   *       was resolved, so NON_NULL omits the key and resolved call sites serialise exactly as they
   *       did before.
   * </ul>
   *
   * <p>Pinned to camelCase regardless of the writer's ambient naming strategy (buildcg's JSON
   * writer runs under a snake_case {@code ObjectMapper}): the schema in docs/tools/buildcg.md and
   * every downstream reader (cfg-root's {@code loadCallGraphMaps}, the Python consumers) expects
   * {@code {"stmtId": ..., "line": ...}} literally, matching {@code CfgChild}'s own pin.
   */
  @JsonNaming(PropertyNamingStrategies.LowerCamelCaseStrategy.class)
  @JsonInclude(JsonInclude.Include.NON_NULL)
  public record CallSiteRef(String stmtId, Integer line, Boolean declaredOnly) {
    /** A call site CHA resolved: the common case, and the only one before declaredOnly existed. */
    public CallSiteRef(String stmtId, Integer line) {
      this(stmtId, line, null);
    }
  }

  /**
   * Every virtual and interface invoke in a body, keyed by the signature its instruction NAMES
   * rather than by anything CHA resolved.
   *
   * <p>CHA is defined over runtime targets, so an interface nothing implements resolves to the
   * empty set and {@code cg.callsFrom} returns nothing for the statement — the call disappears.
   * That is the shape a persistence mapper whose implementation is generated at runtime takes, and
   * it is exactly the call a consumer looking for a gap needs to see. Recording the declared target
   * at EVERY dispatch site, not only the unresolved ones, keeps {@code declaredOnly} meaning "as
   * written": a statement is one nothing implements when ALL of its targets carry the flag.
   *
   * <p>{@code callees} is untouched — a method with no body must never drive reachability.
   */
  private Map<String, List<CallSiteRef>> declaredTargets(SootMethod m, StatementIdIndex ids) {
    return m.getBody().getStmtGraph().getNodes().stream()
        .flatMap(
            stmt ->
                stmtAnalyzer
                    .extractInvoke(stmt)
                    .filter(
                        invoke ->
                            invoke instanceof JVirtualInvokeExpr
                                || invoke instanceof JInterfaceInvokeExpr)
                    .map(
                        invoke ->
                            Map.entry(
                                invoke.getMethodSignature().toString(), declaredRef(stmt, ids)))
                    .stream())
        .collect(
            Collectors.groupingBy(
                Map.Entry::getKey,
                LinkedHashMap::new,
                Collectors.mapping(Map.Entry::getValue, Collectors.toList())));
  }

  /**
   * A dispatch whose declared target is also what CHA resolved to — an ordinary virtual call on a
   * concrete class — is one call site, not two. Only the statements CHA reached under a DIFFERENT
   * signature, or did not reach at all, add anything.
   */
  private List<CallSiteRef> notAlreadyResolved(
      List<CallSiteRef> declared, List<CallSiteRef> known) {
    Set<String> resolvedIds =
        known == null
            ? Set.of()
            : known.stream()
                .filter(ref -> ref.declaredOnly() == null)
                .map(CallSiteRef::stmtId)
                .filter(Objects::nonNull)
                .collect(Collectors.toSet());
    return declared.stream().filter(ref -> !resolvedIds.contains(ref.stmtId())).toList();
  }

  private CallSiteRef declaredRef(Stmt stmt, StatementIdIndex ids) {
    int line = stmtAnalyzer.stmtLine(stmt);
    return new CallSiteRef(ids.globalId(stmt), line > 0 ? line : null, Boolean.TRUE);
  }

  /**
   * Deterministic order for a caller's call sites: ascending line, then statement id.
   *
   * <p>Both keys are nullable, hence {@code nullsLast} on each. Byte-identical buildcg output is an
   * existing guarantee (d352963) and this must not regress it, so the order has to be TOTAL. It is,
   * but for a subtle reason worth stating: two call sites can tie here only when both have no
   * stmtId (unreachable) AND the same line — and such records are byte-identical, so whichever
   * order they land in produces identical output.
   *
   * <p>This order is for READABILITY. No consumer may depend on it for meaning: a consumer that
   * assumed "the first entry is the lowest line" is precisely how 14,039 wrong line numbers shipped
   * (66c49d7), back when this sorted by stmtId string and '#s10' preceded '#s3'.
   */
  static final Comparator<CallSiteRef> CALL_SITE_ORDER =
      Comparator.comparing(CallSiteRef::line, Comparator.nullsLast(Comparator.naturalOrder()))
          .thenComparing(CallSiteRef::stmtId, Comparator.nullsLast(Comparator.naturalOrder()));

  /**
   * {@code seededFrom} and {@code seededTo} are MUTUALLY EXCLUSIVE, and at most one is non-empty. A
   * forward build fills {@code seededFrom} with the roots CHA was seeded from; {@link
   * BackwardCallGraphBuilder} fills {@code seededTo} with the targets a backward slice was walked
   * to. Both empty means whole-program. {@code seededTo} being non-empty additionally announces
   * that the graph carries PATH EDGES ONLY: a caller's calls that do not reach a target are absent.
   */
  public record CallGraphResult(
      Map<String, List<String>> graph,
      Map<String, Map<String, List<CallSiteRef>>> callsites,
      Map<String, MethodLineRange> methodLines,
      List<String> seededFrom,
      List<String> seededTo) {}

  record BodyExtras(Map<String, MethodLineRange> methodLines, Set<String> bridgeSigs) {}

  private record ChaResult(
      Map<String, List<String>> graph,
      Map<String, Map<String, List<CallSiteRef>>> callsites,
      List<String> entryPoints) {}

  public CallGraphResult buildCallGraph() {
    return buildCallGraph(List.of());
  }

  /** Single-root convenience: an empty signature means whole-program. */
  public CallGraphResult buildCallGraph(String rootSig) {
    return buildCallGraph(rootSig.isEmpty() ? List.<String>of() : List.of(rootSig));
  }

  /**
   * Build the call graph, optionally seeding CHA from a set of roots.
   *
   * <p>An EMPTY root list means whole-program: CHA is seeded from every non-abstract project
   * method. Given roots, CHA is seeded from those alone — its cost tracks the REACHABLE SET, not
   * the seed count, so this is dramatically faster on a large codebase and produces an IDENTICAL
   * forward tree, restricted to what is reachable from the roots.
   *
   * <p>A root is either a full method signature ({@code <C: R m(A)>}) or a class FQCN, standing for
   * every non-abstract, body-bearing method that class declares. The class form is what makes
   * seeding usable on an application whose entry points are a framework's business rather than a
   * {@code main}: name the classes you own, and let CHA find the rest through the classes you
   * merely depend on. It bounds {@link #scanBodyExtras} too, which is the other place a large
   * classpath costs real time.
   *
   * <p>The result is only valid for the roots it was seeded from. The RESOLVED method signatures —
   * not the specs — go into {@code seededFrom}, because consumers (jspmap, cfg-root) test
   * membership verbatim against a method signature.
   */
  public CallGraphResult buildCallGraph(List<String> rootSpecs) {
    long totalStart = System.currentTimeMillis();
    log.info("[buildcg] Loading project classes...");
    List<JavaSootClass> projectClasses = tracer.getProjectClasses();
    log.info("[buildcg] Loaded {} classes.", projectClasses.size());

    ChaResult cha = buildChaGraph(projectClasses, rootSpecs);

    Set<String> lineRangeScope = new HashSet<>();
    if (!rootSpecs.isEmpty()) {
      lineRangeScope.addAll(cha.entryPoints());
      lineRangeScope.addAll(cha.graph().keySet());
      cha.graph().values().forEach(lineRangeScope::addAll);
      lineRangeScope.addAll(cha.callsites().keySet());
    }
    BodyExtras extras = scanBodyExtras(projectClasses, lineRangeScope);

    log.info("[buildcg] Collapsing {} bridge method(s)...", extras.bridgeSigs().size());
    Map<String, List<String>> graph = collapseBridgeMethods(cha.graph(), extras.bridgeSigs());
    Map<String, Map<String, List<CallSiteRef>>> callsites =
        collapseCallsiteBridges(cha.callsites(), extras.bridgeSigs(), cha.graph());

    int edges = graph.values().stream().mapToInt(List::size).sum();
    log.info(
        "[buildcg] Complete: {} callers, {} edges. Total: {}",
        graph.size(),
        edges,
        elapsedSecs(totalStart));
    return new CallGraphResult(
        graph,
        Collections.unmodifiableMap(callsites),
        Collections.unmodifiableMap(extras.methodLines()),
        rootSpecs.isEmpty() ? List.of() : cha.entryPoints(),
        List.of());
  }

  /**
   * Step 1: Run SootUp CHA with all non-abstract project methods as entry points. Walks {@code
   * cg.callsFrom(sig)} ONCE per caller to build both outputs from the same {@code CallGraph.Call}
   * objects: {@code graph} (project-filtered, drives reachability) and {@code callsites}
   * (unfiltered — library targets included — keyed by the SAME CHA-resolved signature used in
   * {@code graph}, with every distinct call-site line recorded, sorted). Maps are populated in
   * deterministic signature order to ensure byte-identical output across runs.
   */
  private ChaResult buildChaGraph(List<JavaSootClass> projectClasses, List<String> rootSpecs) {
    Set<String> projectSigs =
        projectClasses.stream()
            .flatMap(c -> c.getMethods().stream())
            .filter(SootMethod::hasBody)
            .map(m -> m.getSignature().toString())
            .collect(Collectors.toSet());

    List<MethodSignature> entryPoints =
        rootSpecs.isEmpty()
            ? specResolver.everyProjectMethod(projectClasses)
            : specResolver.resolve(projectClasses, rootSpecs);
    if (!rootSpecs.isEmpty()) {
      log.info(
          "[buildcg] Root-seeded CHA: {} spec(s) -> {} entry point(s)",
          rootSpecs.size(),
          entryPoints.size());
    }

    log.info("[buildcg] Running CHA with {} entry point(s)...", entryPoints.size());
    CallGraph cg = new ClassHierarchyAnalysisAlgorithm(tracer.getView()).initialize(entryPoints);
    if (tracer.getView().getTypeHierarchy() instanceof CachingTypeHierarchy caching) {
      caching.logFinalProgress();
    }
    log.info(
        "[buildcg] CHA complete: {} methods, {} edges",
        cg.getMethodSignatures().size(),
        cg.callCount());

    Map<String, List<String>> graph = new LinkedHashMap<>();
    Map<String, Map<String, List<CallSiteRef>>> callsites = new LinkedHashMap<>();

    // Iterate callers in sorted signature order for deterministic key ordering.
    List<MethodSignature> sortedCallers =
        cg.getMethodSignatures().stream()
            .filter(sig -> projectSigs.contains(sig.toString()))
            .sorted(Comparator.comparing(MethodSignature::toString))
            .toList();

    for (MethodSignature sig : sortedCallers) {
      String caller = sig.toString();
      SootMethod m = tracer.resolveMethod(caller);
      StatementIdIndex ids = StatementIdIndex.create(m);

      List<String> callees = new ArrayList<>();
      Map<String, List<CallSiteRef>> callerSites = new LinkedHashMap<>();
      for (CallGraph.Call call : cg.callsFrom(sig)) {
        String target = call.getTargetMethodSignature().toString();

        // `graph` (callees) is PROJECT-FILTERED -- it drives reachability.
        if (projectSigs.contains(target) && !callees.contains(target)) callees.add(target);

        // `callsites` is NOT filtered -- library targets belong here, and are what make
        // `filtered` children (and their lines) possible downstream.
        Stmt st = call.getInvokableStmt();
        int line = stmtAnalyzer.stmtLine(st); // 0 or negative when unknown -- KEEP the call site
        String stmtId = ids.globalId(st); // null when the stmt is in NO block (unreachable)
        callerSites
            .computeIfAbsent(target, k -> new ArrayList<>())
            .add(new CallSiteRef(stmtId, line > 0 ? line : null));
      }
      declaredTargets(m, ids)
          .forEach(
              (target, refs) ->
                  callerSites
                      .computeIfAbsent(target, k -> new ArrayList<>())
                      .addAll(notAlreadyResolved(refs, callerSites.get(target))));
      if (!callees.isEmpty()) graph.put(caller, callees);

      // Deterministic order -- byte-identical buildcg output is an existing guarantee (d352963),
      // do NOT regress it. Sort the call-site list, and insert the callee keys in sorted order.
      callerSites.values().forEach(l -> l.sort(CALL_SITE_ORDER));
      Map<String, List<CallSiteRef>> orderedSites = new LinkedHashMap<>();
      callerSites.keySet().stream()
          .sorted()
          .forEach(k -> orderedSites.put(k, List.copyOf(callerSites.get(k))));
      if (!orderedSites.isEmpty()) callsites.put(caller, orderedSites);
    }

    return new ChaResult(
        graph, callsites, entryPoints.stream().map(MethodSignature::toString).sorted().toList());
  }

  /**
   * Step 2: Parallel body scan over project methods to extract per-method source line ranges, and
   * identify bridge methods for Step 3. Does NOT extract callsite line numbers — those come from
   * {@link #buildChaGraph}'s single walk over {@code CallGraph.Call} objects, so callee lines and
   * method lines are never derived from two separate signature key spaces. The concurrent map is
   * converted to a deterministic LinkedHashMap with sorted keys at return time.
   *
   * <p>{@code lineRangeScope} restricts the EXPENSIVE part — {@code method.getBody()} — to the
   * methods actually in the graph. An EMPTY scope means all methods (whole-program).
   *
   * <p>BRIDGE DETECTION IS ALWAYS WHOLE-PROGRAM. It reads a modifier flag, not a body, so it is
   * free and cannot be affected by the scope. This matters: {@code collapseBridgeMethods} rewrites
   * {@code Caller -> bridge -> real} into {@code Caller -> real}, and a reachable bridge missing
   * from {@code bridgeSigs} would silently skip that collapse, leaving an edge to the bridge.
   */
  BodyExtras scanBodyExtras(List<JavaSootClass> projectClasses, Set<String> lineRangeScope) {
    Map<String, MethodLineRange> methodLines = new ConcurrentHashMap<>();
    Set<String> bridgeSigs = ConcurrentHashMap.newKeySet();

    ForkJoinPool pool = new ForkJoinPool(PHASE_PARALLELISM);
    try {
      pool.submit(
              () ->
                  projectClasses.parallelStream()
                      .forEach(
                          cls -> {
                            for (SootMethod method : cls.getMethods()) {
                              if (!method.hasBody()) continue;
                              String mSig = method.getSignature().toString();
                              boolean isBridge = MethodModifier.isBridge(method.getModifiers());

                              // Whole-program, always: a modifier flag, not a body.
                              if (isBridge) {
                                bridgeSigs.add(mSig);
                              }

                              // The expensive part: only for methods in scope.
                              if (!lineRangeScope.isEmpty() && !lineRangeScope.contains(mSig)) {
                                continue;
                              }
                              Body body = method.getBody();
                              List<Stmt> stmts = new ArrayList<>(body.getStmtGraph().getNodes());

                              int minL =
                                  stmts.stream()
                                      .mapToInt(stmtAnalyzer::stmtLine)
                                      .filter(l -> l > 0)
                                      .min()
                                      .orElse(-1);
                              int maxL =
                                  stmts.stream()
                                      .mapToInt(stmtAnalyzer::stmtLine)
                                      .filter(l -> l > 0)
                                      .max()
                                      .orElse(-1);
                              if (!isBridge && minL > 0 && maxL > 0) {
                                methodLines.put(mSig, new MethodLineRange(minL, maxL));
                              }
                            }
                          }))
          .join();
    } finally {
      pool.shutdown();
    }

    // Convert concurrent map to deterministic LinkedHashMap with sorted keys.
    Map<String, MethodLineRange> sortedMethodLines = new LinkedHashMap<>();
    methodLines.keySet().stream()
        .sorted()
        .forEach(key -> sortedMethodLines.put(key, methodLines.get(key)));

    return new BodyExtras(sortedMethodLines, bridgeSigs);
  }

  private String elapsedSecs(long startMs) {
    return String.format("%.1fs", (System.currentTimeMillis() - startMs) / 1000.0);
  }

  /**
   * Removes compiler-generated bridge methods from the call graph and redirects their callers to
   * the real target methods. Bridge sigs are identified by the caller (via {@code ACC_BRIDGE}).
   */
  Map<String, List<String>> collapseBridgeMethods(
      Map<String, List<String>> graph, Set<String> bridgeSigs) {
    if (bridgeSigs.isEmpty()) return graph;

    Map<String, List<String>> result = new LinkedHashMap<>();
    for (var entry : graph.entrySet()) {
      if (bridgeSigs.contains(entry.getKey())) continue;

      List<String> redirected =
          entry.getValue().stream()
              .flatMap(
                  callee ->
                      bridgeSigs.contains(callee)
                          ? graph.getOrDefault(callee, List.of()).stream()
                              .filter(c -> !c.equals(callee))
                          : java.util.stream.Stream.of(callee))
              .distinct()
              .collect(Collectors.toList());

      result.put(entry.getKey(), redirected);
    }

    log.info("Collapsed {} bridge method(s).", bridgeSigs.size());
    return result;
  }

  /**
   * Redirects callsite entries whose callee is a bridge method to the real target(s), preserving
   * the original callsite line number. Bridge caller entries are removed. Output is deterministic:
   * callees are sorted by signature when populating the output map.
   */
  Map<String, Map<String, List<CallSiteRef>>> collapseCallsiteBridges(
      Map<String, Map<String, List<CallSiteRef>>> callsites,
      Set<String> bridgeSigs,
      Map<String, List<String>> rawGraph) {
    if (bridgeSigs.isEmpty()) return callsites;
    Map<String, Map<String, List<CallSiteRef>>> result = new LinkedHashMap<>();
    for (var outer : callsites.entrySet()) {
      String callerSig = outer.getKey();
      if (bridgeSigs.contains(callerSig)) continue;
      Map<String, List<CallSiteRef>> redirected = new LinkedHashMap<>();
      for (var inner : outer.getValue().entrySet()) {
        String calleeSig = inner.getKey();
        List<CallSiteRef> sites = inner.getValue();
        if (bridgeSigs.contains(calleeSig)) {
          for (String real : rawGraph.getOrDefault(calleeSig, List.of())) {
            if (!real.equals(calleeSig)) {
              redirected.computeIfAbsent(real, k -> new ArrayList<>()).addAll(sites);
            }
          }
        } else {
          redirected.computeIfAbsent(calleeSig, k -> new ArrayList<>()).addAll(sites);
        }
      }
      // Populate output with sorted keys and sorted call-site lists for deterministic ordering.
      Map<String, List<CallSiteRef>> out = new LinkedHashMap<>();
      redirected.keySet().stream()
          .sorted()
          .forEach(
              k -> {
                List<CallSiteRef> sorted = new ArrayList<>(redirected.get(k));
                sorted.sort(CALL_SITE_ORDER);
                out.put(k, List.copyOf(sorted));
              });
      if (!out.isEmpty()) result.put(callerSig, out);
    }
    return result;
  }
}
