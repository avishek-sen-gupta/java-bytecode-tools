package org.mojo.tools.bytecode;

import com.fasterxml.jackson.core.JsonGenerator;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.output.BlockTrace;
import org.mojo.tools.bytecode.output.CfgBlock;
import org.mojo.tools.bytecode.output.CfgBlockStmt;
import org.mojo.tools.bytecode.output.CfgEdge;
import org.mojo.tools.bytecode.output.TrapHandler;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.graph.BasicBlock;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.common.stmt.*;
import sootup.core.model.Body;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;

/**
 * Forward (top-down) call tree tracer. Starting from an entry method, DFS through all callees
 * building a recursive JSON tree with per-method block-level CFG, branch conditions, and call
 * sites.
 */
public class ForwardTracer {

  private static final Logger log = LoggerFactory.getLogger(ForwardTracer.class);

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

    BlockTrace blockInfo = buildBlockTrace(method);
    List<Map<String, Object>> blocks = new ArrayList<>();
    for (CfgBlock block : blockInfo.blocks()) {
      Map<String, Object> blockMap = new LinkedHashMap<>();
      blockMap.put("id", block.id());
      List<Map<String, Object>> stmts = new ArrayList<>();
      for (CfgBlockStmt stmt : block.stmts()) {
        Map<String, Object> s = new LinkedHashMap<>();
        s.put("stmtId", stmt.stmtId());
        s.put("line", stmt.line());
        stmts.add(s);
      }
      blockMap.put("stmts", stmts);
      blocks.add(blockMap);
    }
    List<Map<String, Object>> edges = new ArrayList<>();
    for (CfgEdge edge : blockInfo.edges()) {
      Map<String, Object> edgeMap = new LinkedHashMap<>();
      edgeMap.put("fromBlock", edge.fromBlock());
      edgeMap.put("toBlock", edge.toBlock());
      if (edge.label() != null) edgeMap.put("label", edge.label());
      if (edge.kind() != null) edgeMap.put(F_KIND, edge.kind());
      if (edge.trapType() != null) edgeMap.put("trapType", edge.trapType());
      edges.add(edgeMap);
    }
    List<Map<String, Object>> traps = new ArrayList<>();
    for (TrapHandler trap : blockInfo.traps()) {
      Map<String, Object> trapMap = new LinkedHashMap<>();
      trapMap.put("handler", trap.handler());
      trapMap.put("type", trap.type());
      trapMap.put("coveredBlocks", trap.coveredBlocks());
      trapMap.put("handlerBlocks", trap.handlerBlocks());
      traps.add(trapMap);
    }
    node.put(F_BLOCKS, blocks);
    node.put(F_EDGES, edges);
    node.put(F_TRAPS, traps);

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
  /**
   * Build all per-method CFGs and stream the {@code {"refIndex": {...}}} envelope directly to
   * {@code output}, writing each method entry as soon as it is built to avoid accumulating the
   * entire index in heap.
   *
   * @param sigToMethod all project methods indexed by signature
   * @param calleeProvider maps a signature to its list of callee signatures
   * @param output path to write the CFG index JSON envelope
   */
  public void writeCfgIndex(
      Map<String, SootMethod> sigToMethod,
      Function<String, List<String>> calleeProvider,
      Path output)
      throws IOException {
    Set<String> knownSignatures = sigToMethod.keySet();
    int total = sigToMethod.size();

    log.info("[cfg-index] Building callee map for {} methods...", total);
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

    // Pre-load all method bodies in the main thread. SootUp's body-parsing path is synchronized
    // inside JavaView, so loading bodies from worker threads serializes them anyway. Loading here
    // first means the parallel phase is purely CPU-bound CFG analysis.
    log.info("[cfg-index] Pre-loading {} method bodies...", total);
    long t0 = System.currentTimeMillis();
    sigToMethod.values().forEach(SootMethod::getBody);
    log.info(
        "[cfg-index] Pre-load done in {}s",
        String.format("%.1f", (System.currentTimeMillis() - t0) / 1000.0));

    int nThreads = Runtime.getRuntime().availableProcessors();
    log.info(
        "[cfg-index] Building and streaming CFG bodies for {} methods ({} threads)...",
        total,
        nThreads);
    long t1 = System.currentTimeMillis();

    // Submit all buildMethodCFG calls in sig order; drain in the same order so output is
    // deterministic and the JsonGenerator (not thread-safe) is always written from this thread.
    // Memory is bounded by nThreads in-flight bodies, not the full corpus.
    ExecutorService pool = Executors.newFixedThreadPool(nThreads);
    List<Map.Entry<String, Future<Map<String, Object>>>> futures = new ArrayList<>(total);
    for (String sig : sigToMethod.keySet()) {
      futures.add(Map.entry(sig, pool.submit(() -> buildMethodCFG(sig, sigToMethod, discovery))));
    }
    pool.shutdown();

    ObjectMapper om = new ObjectMapper();
    int count = 0;
    try (JsonGenerator gen =
        om.createGenerator(output.toFile(), com.fasterxml.jackson.core.JsonEncoding.UTF8)) {
      gen.writeStartObject();
      gen.writeObjectFieldStart("refIndex");
      for (Map.Entry<String, Future<Map<String, Object>>> entry : futures) {
        count++;
        if (count % 50 == 0 || count == total) {
          log.info(
              "[cfg-index]   {}/{} ({}%)",
              count, total, String.format("%.0f", 100.0 * count / total));
        }
        gen.writeObjectField(entry.getKey(), entry.getValue().get());
      }
      gen.writeEndObject();
      gen.writeEndObject();
    } catch (InterruptedException | ExecutionException e) {
      throw new IOException("CFG build failed: " + e.getMessage(), e);
    }
    log.info(
        "[cfg-index] CFG build+stream done in {}s. {} methods written to {}",
        String.format("%.1f", (System.currentTimeMillis() - t1) / 1000.0),
        count,
        output);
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

  /** Constructor for use by index extractors that only need buildBlockTrace, not DFS tracing. */
  public ForwardTracer(StmtAnalyzer stmtAnalyzer) {
    this.tracer = null;
    this.stmtAnalyzer = stmtAnalyzer;
  }

  Map<String, List<String>> loadForwardCallGraph() throws IOException {
    if (tracer.getCallGraphCache() != null && Files.exists(tracer.getCallGraphCache())) {
      log.info("Loading call graph from {}...", tracer.getCallGraphCache());
      ObjectMapper cgMapper = new ObjectMapper();
      @SuppressWarnings("unchecked")
      Map<String, Object> raw = cgMapper.readValue(tracer.getCallGraphCache().toFile(), Map.class);
      @SuppressWarnings("unchecked")
      Map<String, List<String>> cached =
          raw.containsKey("callees")
              ? (Map<String, List<String>>) raw.get("callees")
              : (Map<String, List<String>>) (Map<?, ?>) raw;
      log.info("Loaded {} caller entries", cached.size());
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
  public BlockTrace buildBlockTrace(SootMethod method) {
    Body body = method.getBody();
    StmtGraph<?> stmtGraph = body.getStmtGraph();
    List<? extends BasicBlock<?>> blocks = stmtGraph.getBlocksSorted();
    if (blocks.isEmpty()) return new BlockTrace(List.of(), List.of(), List.of());
    StatementIdIndex statementIdIndex = StatementIdIndex.create(method);

    Map<Stmt, String> stmtToBlockId = new LinkedHashMap<>();
    for (BasicBlock<?> block : blocks) {
      stmtToBlockId.put(block.getHead(), statementIdIndex.globalId(block.getHead()));
    }

    Map<String, Map<String, Object>> trapsMap = new LinkedHashMap<>();
    List<Map<String, Object>> blockList = new ArrayList<>();
    List<Map<String, Object>> edgeList = new ArrayList<>();

    for (BasicBlock<?> block : blocks) {
      String blockId = statementIdIndex.globalId(block.getHead());
      Map<String, Object> blockMap = new LinkedHashMap<>();
      blockMap.put("id", blockId);

      List<Map<String, Object>> stmtList = new ArrayList<>();
      for (Stmt stmt : block.getStmts()) {
        Map<String, Object> s = new LinkedHashMap<>();
        int line = stmtAnalyzer.stmtLine(stmt);
        s.put("stmtId", statementIdIndex.globalId(stmt));
        s.put("line", line);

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
    String entryBlockId = blockList.isEmpty() ? "" : (String) blockList.get(0).get("id");
    if (!entryBlockId.isEmpty()) nfQueue.add(entryBlockId);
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

    List<CfgBlock> typedBlocks =
        blockList.stream()
            .map(
                m -> {
                  @SuppressWarnings("unchecked")
                  List<Map<String, Object>> rawStmts = (List<Map<String, Object>>) m.get("stmts");
                  List<CfgBlockStmt> stmts =
                      rawStmts.stream()
                          .map(
                              s ->
                                  new CfgBlockStmt(
                                      (String) s.get("stmtId"),
                                      ((Number) s.get("line")).intValue()))
                          .toList();
                  return new CfgBlock((String) m.get("id"), stmts);
                })
            .toList();

    List<CfgEdge> typedEdges =
        edgeList.stream()
            .map(
                m ->
                    new CfgEdge(
                        (String) m.get("fromBlock"),
                        (String) m.get("toBlock"),
                        (String) m.get("label"),
                        (String) m.get("kind"),
                        (String) m.get("trapType")))
            .toList();

    List<TrapHandler> typedTraps =
        trapsMap.values().stream()
            .map(
                m -> {
                  @SuppressWarnings("unchecked")
                  List<String> covered = (List<String>) m.get("coveredBlocks");
                  @SuppressWarnings("unchecked")
                  List<String> handlerBlocks = (List<String>) m.get("handlerBlocks");
                  return new TrapHandler(
                      (String) m.get("handler"),
                      (String) m.get("type"),
                      new ArrayList<>(covered),
                      handlerBlocks != null ? new ArrayList<>(handlerBlocks) : List.of());
                })
            .toList();

    return new BlockTrace(typedBlocks, typedEdges, typedTraps);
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
