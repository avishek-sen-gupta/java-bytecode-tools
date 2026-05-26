package tools.bytecode;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Files;
import java.util.*;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.function.Function;
import java.util.stream.Collectors;
import sootup.core.graph.BasicBlock;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.common.expr.AbstractInvokeExpr;
import sootup.core.jimple.common.stmt.*;
import sootup.core.jimple.javabytecode.stmt.JSwitchStmt;
import sootup.core.model.Body;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.core.JavaSootClass;

/**
 * Forward (top-down) call tree tracer. Starting from an entry method, DFS through all callees
 * building a recursive JSON tree with per-method block-level CFG, branch conditions, and call
 * sites.
 */
public class ForwardTracer {

  public record TraceArtifacts(Map<String, Object> cfg, Map<String, Object> stmtAst) {}

  // JSON field name constants
  static final String F_CLASS = "class";
  static final String F_METHOD = "method";
  static final String F_METHOD_SIGNATURE = "methodSignature";
  static final String F_CALL_SITE_LINE = "callSiteLine";
  static final String F_REF = "ref";
  static final String F_CYCLE = "cycle";
  static final String F_FILTERED = "filtered";
  static final String F_LINE_START = "lineStart";
  static final String F_LINE_END = "lineEnd";
  static final String F_SOURCE_LINE_COUNT = "sourceLineCount";
  static final String F_SOURCE_TRACE = "sourceTrace";
  static final String F_BLOCKS = "blocks";
  static final String F_EDGES = "edges";
  static final String F_TRAPS = "traps";
  static final String F_CHILDREN = "children";
  static final String F_FROM_CLASS = "fromClass";
  static final String F_FROM_LINE = "fromLine";
  static final String F_TRACE = "trace";
  static final String F_REF_INDEX = "refIndex";
  static final String F_KIND = "kind";

  /**
   * Extract the fully qualified class name from a SootUp signature like {@code <com.example.Foo:
   * void bar(int)>}.
   */
  String extractClassName(String sig) {
    return sig.substring(1, sig.indexOf(':'));
  }

  /**
   * Extract the method name from a SootUp signature like {@code <com.example.Foo: void bar(int)>}.
   */
  String extractMethodName(String sig) {
    return sig.substring(sig.lastIndexOf(' ') + 1, sig.indexOf('('));
  }

  /**
   * Pass 1 — Discover all reachable methods from a root signature via DFS over the call graph.
   *
   * <p>Pure function over the call graph — no SootUp access. Testable with synthetic graphs.
   *
   * @param rootSig entry method signature
   * @param callGraph prebuilt caller→callees map
   * @param knownSignatures set of signatures that have bodies (project methods)
   * @param filter class-level allow/stop filter (null-safe)
   * @return discovery result with classifications and callee lists
   */
  DiscoveryResult discoverReachable(
      String rootSig,
      Function<String, List<String>> calleeProvider,
      Set<String> knownSignatures,
      FilterConfig filter) {
    Set<String> normalMethods = new LinkedHashSet<>();
    Map<String, List<DiscoveryResult.CalleeEntry>> calleeMap = new LinkedHashMap<>();
    Set<String> pathAncestors = new LinkedHashSet<>();
    Set<String> visited = new HashSet<>();

    discoverDFS(
        rootSig,
        calleeProvider,
        knownSignatures,
        filter,
        pathAncestors,
        visited,
        normalMethods,
        calleeMap);

    return new DiscoveryResult(normalMethods, calleeMap);
  }

  private void discoverDFS(
      String sig,
      Function<String, List<String>> calleeProvider,
      Set<String> knownSignatures,
      FilterConfig filter,
      Set<String> pathAncestors,
      Set<String> visited,
      Set<String> normalMethods,
      Map<String, List<DiscoveryResult.CalleeEntry>> calleeMap) {
    if (visited.contains(sig)) return;
    visited.add(sig);

    normalMethods.add(sig);
    pathAncestors.add(sig);

    List<String> callees = calleeProvider.apply(sig);
    List<DiscoveryResult.CalleeEntry> entries = new ArrayList<>();
    for (String calleeSig : callees) {
      Classification classification =
          classifyCallee(calleeSig, pathAncestors, knownSignatures, filter);
      entries.add(new DiscoveryResult.CalleeEntry(calleeSig, classification));
      if (classification == Classification.NORMAL) {
        discoverDFS(
            calleeSig,
            calleeProvider,
            knownSignatures,
            filter,
            pathAncestors,
            visited,
            normalMethods,
            calleeMap);
      }
    }

    pathAncestors.remove(sig);
    calleeMap.put(sig, List.copyOf(entries));
  }

  private Classification classifyCallee(
      String calleeSig,
      Set<String> pathAncestors,
      Set<String> knownSignatures,
      FilterConfig filter) {
    if (pathAncestors.contains(calleeSig)) return Classification.CYCLE;
    if (!knownSignatures.contains(calleeSig)) return Classification.FILTERED;
    if (filter != null && !filter.stop().isEmpty()) {
      String calleeClass = extractClassName(calleeSig);
      if (!filter.shouldRecurse(calleeClass)) return Classification.FILTERED;
    }
    return Classification.NORMAL;
  }

  /**
   * Build a child node for a callee. Always produces a leaf (ref, cycle, or filtered).
   *
   * @param calleeSig callee method signature
   * @param classification how this callee was classified during discovery
   * @param callSiteLine source line of the call site (omitted if <= 0)
   * @return map suitable for inclusion in the "children" list
   */
  Map<String, Object> buildChildNode(
      String calleeSig, Classification classification, int callSiteLine) {
    Map<String, Object> node = new LinkedHashMap<>();
    node.put(F_CLASS, extractClassName(calleeSig));
    node.put(F_METHOD, extractMethodName(calleeSig));
    node.put(F_METHOD_SIGNATURE, calleeSig);

    if (callSiteLine > 0) {
      node.put(F_CALL_SITE_LINE, callSiteLine);
    }

    switch (classification) {
      case NORMAL -> node.put(F_REF, true);
      case CYCLE -> node.put(F_CYCLE, true);
      case FILTERED -> node.put(F_FILTERED, true);
    }

    return node;
  }

  /** Return the ID of the first block whose stmts contain {@code line}, or {@code ""}. */
  @SuppressWarnings("unchecked")
  static String findBlockForLine(List<Map<String, Object>> blocks, int line) {
    return blocks.stream()
        .filter(
            b ->
                ((List<Map<String, Object>>) b.getOrDefault("stmts", List.of()))
                    .stream().anyMatch(s -> Objects.equals(s.get("line"), line)))
        .map(b -> (String) b.get("id"))
        .findFirst()
        .orElse("");
  }

  /** Return the ID of the first block, or {@code ""} if the list is empty. */
  static String firstBlockId(List<Map<String, Object>> blocks) {
    return blocks.isEmpty() ? "" : (String) blocks.get(0).get("id");
  }

  /**
   * Resolve the source line where a caller invokes a callee. Builds a lightweight CallFrame for the
   * callee (no body needed) and delegates to {@link BytecodeTracer#findCallSiteLine}.
   */
  private int resolveCallSiteLine(CallFrame callerFrame, String calleeSig) {
    String calleeClass = extractClassName(calleeSig);
    String calleeMethod = extractMethodName(calleeSig);
    CallFrame calleeFrame =
        new CallFrame(calleeClass, calleeMethod, calleeSig, -1, -1, List.of(), List.of());
    return tracer.getStmtAnalyzer().findCallSiteLine(callerFrame, calleeFrame);
  }

  /**
   * Pass 2 — Build a single method's CFG with ref children.
   *
   * <p>No recursion. Each callee becomes a ref/cycle/filtered leaf via {@link #buildChildNode}.
   * Called in a flat loop for all discovered methods.
   */
  private Map<String, Object> buildMethodCFG(
      String sig, Map<String, SootMethod> sigToMethod, DiscoveryResult discovery) {
    SootMethod method = sigToMethod.get(sig);
    CallFrame frame = tracer.buildFrame(method, sig);

    Map<String, Object> node = new LinkedHashMap<>();
    node.put(F_CLASS, frame.className());
    node.put(F_METHOD, frame.methodName());
    node.put(F_METHOD_SIGNATURE, sig);
    node.put(F_LINE_START, frame.entryLine());
    node.put(F_LINE_END, frame.exitLine());
    node.put(F_SOURCE_LINE_COUNT, frame.exitLine() - frame.entryLine() + 1);
    node.put(F_SOURCE_TRACE, frame.sourceTrace());

    Map<String, Object> blockInfo = buildBlockTrace(method);
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> blocks =
        new ArrayList<>((List<Map<String, Object>>) blockInfo.get("blocks"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> edges =
        new ArrayList<>((List<Map<String, Object>>) blockInfo.get("edges"));
    node.put(F_BLOCKS, blocks);
    node.put(F_EDGES, edges);
    node.put(F_TRAPS, blockInfo.get("traps"));

    List<DiscoveryResult.CalleeEntry> callees = discovery.calleeMap().getOrDefault(sig, List.of());
    List<Map<String, Object>> children = new ArrayList<>();
    for (int i = 0; i < callees.size(); i++) {
      DiscoveryResult.CalleeEntry entry = callees.get(i);
      int csLine = resolveCallSiteLine(frame, entry.signature());
      children.add(buildChildNode(entry.signature(), entry.classification(), csLine));

      String refBlockId = "R" + i;
      Map<String, Object> refBlock = new LinkedHashMap<>();
      refBlock.put("id", refBlockId);
      refBlock.put(F_METHOD_SIGNATURE, entry.signature());
      refBlock.put(F_CLASS, extractClassName(entry.signature()));
      refBlock.put(F_METHOD, extractMethodName(entry.signature()));
      refBlock.put(F_KIND, "drilldown");
      refBlock.put("stmts", List.of());
      blocks.add(refBlock);

      String srcBlock = findBlockForLine(blocks, csLine);
      Map<String, Object> drilldown = new LinkedHashMap<>();
      drilldown.put("fromBlock", srcBlock.isEmpty() ? firstBlockId(blocks) : srcBlock);
      drilldown.put("toBlock", refBlockId);
      drilldown.put(F_KIND, "drilldown");
      edges.add(drilldown);
    }
    node.put(F_CHILDREN, children);

    return node;
  }

  /**
   * Build a full refIndex map for every method in {@code sigToMethod}.
   *
   * <p>No DFS, no entry-point filtering. Every method with a body becomes a top-level entry in the
   * returned map. Callees found in {@code sigToMethod} are classified as NORMAL (ref leaves);
   * callees not in {@code sigToMethod} are classified as FILTERED. No CYCLE classification is
   * applied — cycle detection is deferred to downstream consumers.
   *
   * @param sigToMethod all project methods indexed by signature
   * @param calleeProvider maps a signature to its list of callee signatures
   * @return map from signature to MethodCFG suitable for the refIndex envelope
   */
  public Map<String, Object> buildAllCFGs(
      Map<String, SootMethod> sigToMethod, Function<String, List<String>> calleeProvider) {
    Set<String> knownSignatures = sigToMethod.keySet();
    int total = sigToMethod.size();

    System.err.println("[cfg-index] Building callee map for " + total + " methods...");
    Map<String, List<DiscoveryResult.CalleeEntry>> calleeMap =
        sigToMethod.keySet().stream()
            .collect(
                Collectors.toMap(
                    sig -> sig,
                    sig ->
                        calleeProvider.apply(sig).stream()
                            .map(
                                calleeSig ->
                                    new DiscoveryResult.CalleeEntry(
                                        calleeSig,
                                        knownSignatures.contains(calleeSig)
                                            ? Classification.NORMAL
                                            : Classification.FILTERED))
                            .toList(),
                    (a, b) -> a,
                    LinkedHashMap::new));

    DiscoveryResult discovery =
        new DiscoveryResult(new LinkedHashSet<>(sigToMethod.keySet()), calleeMap);

    int threads = Runtime.getRuntime().availableProcessors();
    System.err.println("[cfg-index] Building CFG bodies (" + threads + " threads)...");
    AtomicInteger counter = new AtomicInteger(0);
    Map<String, Object> refIndex =
        sigToMethod.keySet().parallelStream()
            .peek(
                sig -> {
                  int n = counter.incrementAndGet();
                  if (n % 50 == 0 || n == total) {
                    System.err.printf(
                        "[cfg-index]   %d/%d (%.0f%%)%n", n, total, 100.0 * n / total);
                  }
                })
            .collect(
                Collectors.toConcurrentMap(
                    sig -> sig, sig -> buildMethodCFG(sig, sigToMethod, discovery)));
    return refIndex;
  }

  private final BytecodeTracer tracer;
  private final StmtAnalyzer stmtAnalyzer;

  public ForwardTracer(BytecodeTracer tracer) {
    this.tracer = tracer;
    this.stmtAnalyzer = tracer.getStmtAnalyzer();
  }

  /** Package-private constructor for unit-testing pure helper methods without a BytecodeTracer. */
  ForwardTracer() {
    this.tracer = null;
    this.stmtAnalyzer = null;
  }

  @SuppressWarnings("unchecked")
  public Map<String, Object> traceForward(String fromClass, String fromMethod, FilterConfig filter)
      throws IOException {
    return (Map<String, Object>)
        traceForwardArtifacts(fromClass, fromMethod, filter).cfg().get(F_TRACE);
  }

  @SuppressWarnings("unchecked")
  public Map<String, Object> traceForward(String fromClass, int fromLine, FilterConfig filter)
      throws IOException {
    return (Map<String, Object>)
        traceForwardArtifacts(fromClass, fromLine, filter).cfg().get(F_TRACE);
  }

  public TraceArtifacts traceForwardArtifacts(
      String fromClass, String fromMethod, FilterConfig filter) throws IOException {
    return traceForwardFromMethod(
        tracer.resolveMethodByName(fromClass, fromMethod), fromClass, -1, filter);
  }

  public TraceArtifacts traceForwardArtifacts(String fromClass, int fromLine, FilterConfig filter)
      throws IOException {
    return traceForwardFromMethod(
        tracer.resolveMethod(fromClass, fromLine), fromClass, fromLine, filter);
  }

  private TraceArtifacts traceForwardFromMethod(
      SootMethod entryMethod, String fromClass, int fromLine, FilterConfig filter)
      throws IOException {
    String entrySig = entryMethod.getSignature().toString();

    // Index all project methods
    Map<String, SootMethod> sigToMethod = new LinkedHashMap<>();
    for (JavaSootClass cls : tracer.getProjectClasses()) {
      for (SootMethod method : cls.getMethods()) {
        if (!method.hasBody()) continue;
        sigToMethod.put(method.getSignature().toString(), method);
      }
    }
    System.err.println("Methods: " + sigToMethod.size());

    // Build calleeProvider — either from file or on-demand via SootUp.
    // knownSignatures is always sigToMethod.keySet() (all project methods with bodies),
    // not cg.keySet() (callers only), so leaf methods are not mis-classified as FILTERED.
    Function<String, List<String>> calleeProvider;
    if (tracer.getCallGraphCache() != null) {
      Map<String, List<String>> cg = loadForwardCallGraph();
      calleeProvider = sig -> cg.getOrDefault(sig, List.of());
    } else {
      calleeProvider = tracer::computeCallees;
    }
    Set<String> knownSignatures = sigToMethod.keySet();

    // Pass 1 — Discover
    System.err.println("Discovering reachable methods from " + entrySig + "...");
    DiscoveryResult discovery =
        discoverReachable(entrySig, calleeProvider, knownSignatures, filter);
    System.err.println("Discovered: " + discovery.normalMethods().size() + " methods");

    // Pass 2 — Build root
    System.err.println("Building CFGs...");
    Map<String, Object> root = buildMethodCFG(entrySig, sigToMethod, discovery);
    root.put(F_FROM_CLASS, fromClass);
    root.put(F_FROM_LINE, fromLine);

    // Pass 2 — Build refIndex (all NORMAL methods except root)
    Map<String, Object> refIndex = new LinkedHashMap<>();
    for (String sig : discovery.normalMethods()) {
      if (sig.equals(entrySig)) continue;
      refIndex.put(sig, buildMethodCFG(sig, sigToMethod, discovery));
    }

    // Envelope
    Map<String, Object> envelope = new LinkedHashMap<>();
    envelope.put(F_TRACE, root);
    envelope.put(F_REF_INDEX, refIndex);

    List<SootMethod> tracedMethods =
        discovery.normalMethods().stream().map(sigToMethod::get).filter(Objects::nonNull).toList();
    Map<String, Object> stmtAst =
        new XtraceStmtAstSidecarBuilder(stmtAnalyzer).build(tracedMethods);

    System.err.println("Done: " + (refIndex.size() + 1) + " method CFGs");
    return new TraceArtifacts(envelope, stmtAst);
  }

  Map<String, List<String>> loadForwardCallGraph() throws IOException {
    if (tracer.getCallGraphCache() != null && Files.exists(tracer.getCallGraphCache())) {
      System.err.println("Loading call graph from " + tracer.getCallGraphCache() + "...");
      ObjectMapper cgMapper = new ObjectMapper();
      @SuppressWarnings("unchecked")
      Map<String, Object> raw = cgMapper.readValue(tracer.getCallGraphCache().toFile(), Map.class);
      @SuppressWarnings("unchecked")
      Map<String, List<String>> cached =
          raw.containsKey("callees")
              ? (Map<String, List<String>>) raw.get("callees")
              : (Map<String, List<String>>) (Map<?, ?>) raw;
      System.err.println("Loaded " + cached.size() + " caller entries");
      return cached;
    }
    throw new RuntimeException("Call graph cache not found. Run `buildcg` first.");
  }

  /**
   * Build a callee-provider function from the call graph cache (if configured) or fall back to
   * on-demand SootUp computation.
   */
  public Function<String, List<String>> buildCalleeProvider() throws IOException {
    if (tracer.getCallGraphCache() != null) {
      Map<String, List<String>> cg = loadForwardCallGraph();
      return sig -> cg.getOrDefault(sig, List.of());
    }
    return tracer::computeCallees;
  }

  /** Build block-level CFG trace from a method body. */
  Map<String, Object> buildBlockTrace(SootMethod method) {
    Body body = method.getBody();
    StmtGraph<?> stmtGraph = body.getStmtGraph();
    List<? extends BasicBlock<?>> blocks = stmtGraph.getBlocksSorted();
    if (blocks.isEmpty()) return Map.of("blocks", List.of(), "traps", List.of());
    StatementIdIndex statementIdIndex = StatementIdIndex.create(method);

    Map<Stmt, String> stmtToBlockId = new LinkedHashMap<>();
    for (int i = 0; i < blocks.size(); i++) {
      stmtToBlockId.put(blocks.get(i).getHead(), "B" + i);
    }

    Map<String, Map<String, Object>> trapsMap = new LinkedHashMap<>();
    List<Map<String, Object>> blockList = new ArrayList<>();
    List<Map<String, Object>> edgeList = new ArrayList<>();

    for (int i = 0; i < blocks.size(); i++) {
      BasicBlock<?> block = blocks.get(i);
      String blockId = "B" + i;
      Map<String, Object> blockMap = new LinkedHashMap<>();
      blockMap.put("id", blockId);

      List<Map<String, Object>> stmtList = new ArrayList<>();
      for (Stmt stmt : block.getStmts()) {
        Map<String, Object> s = new LinkedHashMap<>();
        int line = stmtAnalyzer.stmtLine(stmt);
        s.put("stmtId", statementIdIndex.globalId(stmt));
        s.put("line", line);

        Optional<AbstractInvokeExpr> invoke = stmtAnalyzer.extractInvoke(stmt);
        if (invoke.isPresent()) {
          var msig = invoke.get().getMethodSignature();
          s.put("call", msig.getDeclClassType().getFullyQualifiedName() + "." + msig.getName());
        } else if (stmt instanceof JAssignStmt assign) {
          String rhs = assign.getRightOp().toString();
          String lhs = assign.getLeftOp().toString();
          if (!rhs.contains("$stack") && !rhs.contains(".<") && !lhs.startsWith("$stack")) {
            s.put("assign", lhs + " = " + rhs);
          }
        }
        if (stmt instanceof JIfStmt) {
          s.put("branch", ((JIfStmt) stmt).getCondition().toString());
        } else if (stmt instanceof JSwitchStmt) {
          s.put("branch", "switch");
        }
        stmtList.add(s);
      }
      blockMap.put("stmts", stmtList);

      // Build top-level edges
      List<? extends BasicBlock<?>> successors = block.getSuccessors();
      boolean isBranch = block.getTail() instanceof JIfStmt && successors.size() == 2;
      for (int si = 0; si < successors.size(); si++) {
        String succId = stmtToBlockId.get(successors.get(si).getHead());
        if (succId != null) {
          Map<String, Object> edge = new LinkedHashMap<>();
          edge.put("fromBlock", blockId);
          edge.put("toBlock", succId);
          if (isBranch) {
            edge.put("label", si == 0 ? "T" : "F");
          }
          edgeList.add(edge);
        }
      }

      // Collect exceptional successors into centralized traps list and emit trap edges.
      // Use block.getExceptionalSuccessors() (block-level, matches JVM exception table) rather
      // than stmtGraph.exceptionalSuccessors(block.getTail()) (tail-stmt only) so blocks whose
      // tail is a non-throwing statement (e.g. JIfStmt) are still correctly detected as covered.
      @SuppressWarnings("unchecked")
      Map<ClassType, ? extends BasicBlock<?>> exceptSucc =
          (Map<ClassType, ? extends BasicBlock<?>>) block.getExceptionalSuccessors();
      exceptSucc.forEach(
          (type, succBlock) -> {
            String succId = stmtToBlockId.get(succBlock.getHead());
            if (succId != null) {
              String trapKey = succId + ":" + type;
              Map<String, Object> trap =
                  trapsMap.computeIfAbsent(
                      trapKey,
                      k -> {
                        Map<String, Object> m = new LinkedHashMap<>();
                        m.put("handler", succId);
                        m.put("type", type.toString());
                        m.put("coveredBlocks", new ArrayList<String>());
                        return m;
                      });
              @SuppressWarnings("unchecked")
              List<String> covered = (List<String>) trap.get("coveredBlocks");
              covered.add(blockId);

              // Emit trap edge so intra-slice BFS can reach handler blocks
              Map<String, Object> trapEdge = new LinkedHashMap<>();
              trapEdge.put("fromBlock", blockId);
              trapEdge.put("toBlock", succId);
              trapEdge.put("kind", "trap");
              trapEdge.put("trapType", type.toString());
              edgeList.add(trapEdge);
            }
          });

      // Branch condition from tail statement
      Stmt tail = block.getTail();
      if (tail instanceof JIfStmt) {
        String cond = ((JIfStmt) tail).getCondition().toString();
        for (Stmt s : block.getStmts()) {
          if (s instanceof JAssignStmt assign) {
            String lhs = assign.getLeftOp().toString();
            if (lhs.startsWith("$stack") && cond.contains(lhs)) {
              Optional<AbstractInvokeExpr> inv = assign.getInvokeExpr();
              if (inv.isPresent()) {
                var msig = inv.get().getMethodSignature();
                String shortCall =
                    msig.getDeclClassType().getClassName() + "." + msig.getName() + "()";
                boolean isBool = msig.getType().toString().equals("boolean");
                cond = cond.replace(lhs, shortCall);
                if (isBool) {
                  cond =
                      cond.replace(shortCall + " == 0", shortCall + " == false")
                          .replace(shortCall + " != 0", shortCall + " == true");
                }
              } else {
                String rhs = assign.getRightOp().toString();
                cond = cond.replace(lhs, rhs);
              }
            }
          }
        }
        blockMap.put("branchCondition", cond);
      } else if (tail instanceof JSwitchStmt) {
        blockMap.put("branchCondition", "switch");
      }

      blockList.add(blockMap);
    }

    Map<String, Object> result = new LinkedHashMap<>();
    result.put("blocks", blockList);
    result.put("edges", edgeList);

    // Build successor lookup for BFS from normal-flow edges only (exclude trap edges).
    // Trap edges are included in edgeList for intra-slice use but must not affect
    // normalFlow computation or handler-block discovery.
    Map<String, List<String>> succMap = new LinkedHashMap<>();
    for (Map<String, Object> edge : edgeList) {
      if ("trap".equals(edge.get("kind"))) continue;
      String from = (String) edge.get("fromBlock");
      String to = (String) edge.get("toBlock");
      succMap.computeIfAbsent(from, k -> new ArrayList<>()).add(to);
    }

    // Compute normal flow: blocks reachable from method entry via normal successors.
    // Handler entries are only reachable via exceptional edges, so they won't appear here.
    Set<String> normalFlow = new LinkedHashSet<>();
    Queue<String> nfQueue = new ArrayDeque<>();
    nfQueue.add("B0");
    while (!nfQueue.isEmpty()) {
      String current = nfQueue.poll();
      if (normalFlow.add(current)) {
        for (String s : succMap.getOrDefault(current, List.of())) {
          if (!normalFlow.contains(s)) nfQueue.add(s);
        }
      }
    }

    // Identify handler blocks for each trap (reachability from handler start,
    // stopping at normal-flow blocks to avoid including post-handler merge points)
    for (Map<String, Object> trap : trapsMap.values()) {
      String handlerId = (String) trap.get("handler");
      Set<String> handlerBlocks = new LinkedHashSet<>();
      Queue<String> queue = new ArrayDeque<>();
      queue.add(handlerId);

      while (!queue.isEmpty()) {
        String current = queue.poll();
        if (handlerBlocks.add(current)) {
          for (String s : succMap.getOrDefault(current, List.of())) {
            if (!normalFlow.contains(s) && !handlerBlocks.contains(s)) {
              queue.add(s);
            }
          }
        }
      }
      trap.put("handlerBlocks", new ArrayList<>(handlerBlocks));
    }

    // --- Gap-fill: add intermediate blocks missing from coveredBlocks ---
    Map<String, Set<String>> predMap = buildPredecessorMap(succMap);
    Set<String> allHandlerEntries = new HashSet<>();
    for (Map<String, Object> trap : trapsMap.values()) {
      allHandlerEntries.add((String) trap.get("handler"));
    }
    for (Map<String, Object> trap : trapsMap.values()) {
      @SuppressWarnings("unchecked")
      List<String> coveredList = (List<String>) trap.get("coveredBlocks");
      Set<String> filled =
          fillCoverageGaps(new LinkedHashSet<>(coveredList), succMap, predMap, allHandlerEntries);
      trap.put("coveredBlocks", new ArrayList<>(filled));
    }

    // --- Detect inlined handler copies (e.g., normal-path finally blocks) ---
    Map<String, Map<String, Object>> blockById = new LinkedHashMap<>();
    for (Map<String, Object> b : blockList) {
      blockById.put((String) b.get("id"), b);
    }
    Set<String> allAssigned = new HashSet<>();
    for (Map<String, Object> trap : trapsMap.values()) {
      @SuppressWarnings("unchecked")
      List<String> hb = (List<String>) trap.get("handlerBlocks");
      @SuppressWarnings("unchecked")
      List<String> cb = (List<String>) trap.get("coveredBlocks");
      allAssigned.addAll(hb);
      allAssigned.addAll(cb);
    }
    for (Map<String, Object> trap : trapsMap.values()) {
      String handlerId = (String) trap.get("handler");
      Map<String, Object> handlerBlock = blockById.get(handlerId);
      if (handlerBlock == null) continue;
      Set<Integer> handlerLines = sourceLines(handlerBlock);
      if (handlerLines.isEmpty()) continue;
      @SuppressWarnings("unchecked")
      List<String> hblocks = (List<String>) trap.get("handlerBlocks");
      for (Map<String, Object> b : blockList) {
        String bid = (String) b.get("id");
        if (allAssigned.contains(bid)) continue;
        Set<Integer> blines = sourceLines(b);
        if (!blines.isEmpty() && handlerLines.containsAll(blines)) {
          hblocks.add(bid);
          allAssigned.add(bid);
        }
      }
    }

    result.put("traps", new ArrayList<>(trapsMap.values()));
    return result;
  }

  /** Extract positive source line numbers from a block's stmts. */
  @SuppressWarnings("unchecked")
  Set<Integer> sourceLines(Map<String, Object> blockMap) {
    Set<Integer> lines = new LinkedHashSet<>();
    for (Map<String, Object> stmt : (List<Map<String, Object>>) blockMap.get("stmts")) {
      int line = ((Number) stmt.get("line")).intValue();
      if (line > 0) lines.add(line);
    }
    return lines;
  }

  /** Invert a successor map to produce a predecessor map. */
  Map<String, Set<String>> buildPredecessorMap(Map<String, List<String>> succMap) {
    Map<String, Set<String>> predMap = new LinkedHashMap<>();
    for (Map.Entry<String, List<String>> entry : succMap.entrySet()) {
      for (String succ : entry.getValue()) {
        predMap.computeIfAbsent(succ, k -> new LinkedHashSet<>()).add(entry.getKey());
      }
    }
    return predMap;
  }

  /**
   * Fill gaps in trap coverage. A block is added if it can reach a covered block going forward AND
   * can be reached from a covered block going backward, without crossing handler entries. Returns a
   * new set; does not mutate the input.
   */
  Set<String> fillCoverageGaps(
      Set<String> coveredBlocks,
      Map<String, List<String>> succMap,
      Map<String, Set<String>> predMap,
      Set<String> handlerEntries) {
    // Forward reachable: blocks reachable from any covered block via successors
    Set<String> forwardReachable = bfsReachable(coveredBlocks, succMap, handlerEntries);
    // Backward reachable: blocks that can reach a covered block via predecessors
    Map<String, List<String>> predListMap = new LinkedHashMap<>();
    for (Map.Entry<String, Set<String>> e : predMap.entrySet()) {
      predListMap.put(e.getKey(), new ArrayList<>(e.getValue()));
    }
    Set<String> backwardReachable = bfsReachable(coveredBlocks, predListMap, handlerEntries);

    Set<String> result = new LinkedHashSet<>(coveredBlocks);
    for (String block : forwardReachable) {
      if (backwardReachable.contains(block) && !handlerEntries.contains(block)) {
        result.add(block);
      }
    }

    return result;
  }

  /** BFS from seed blocks through adjacency map, not crossing blocked entries. */
  private Set<String> bfsReachable(
      Set<String> seeds, Map<String, List<String>> adjMap, Set<String> blocked) {
    Set<String> visited = new LinkedHashSet<>();
    Queue<String> queue = new ArrayDeque<>(seeds);
    while (!queue.isEmpty()) {
      String current = queue.poll();
      if (visited.add(current)) {
        for (String next : adjMap.getOrDefault(current, List.of())) {
          if (!visited.contains(next) && !blocked.contains(next)) {
            queue.add(next);
          }
        }
      }
    }
    return visited;
  }
}
