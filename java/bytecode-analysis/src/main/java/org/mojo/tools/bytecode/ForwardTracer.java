package org.mojo.tools.bytecode;

import com.fasterxml.jackson.core.JsonGenerator;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicLong;
import java.util.function.Function;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.output.BlockTrace;
import org.mojo.tools.bytecode.output.CfgBlock;
import org.mojo.tools.bytecode.output.CfgBlockLike;
import org.mojo.tools.bytecode.output.CfgBlockStmt;
import org.mojo.tools.bytecode.output.CfgChild;
import org.mojo.tools.bytecode.output.CfgEdge;
import org.mojo.tools.bytecode.output.MethodCfg;
import org.mojo.tools.bytecode.output.RefBlock;
import org.mojo.tools.bytecode.output.RegularBlock;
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

  /** One invoke: the resolved callee, its line, and its statement id ("" when unreachable). */
  public record CallSite(String signature, int line, String stmtId) {}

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
   * @param callSiteStmtId id of the invoke statement ("" when unreachable, omitted from JSON)
   * @return map suitable for inclusion in the "children" list
   */
  CfgChild buildChildNode(
      String calleeSig, Classification classification, int callSiteLine, String callSiteStmtId) {
    String className = extractClassName(calleeSig);
    String method = extractMethodName(calleeSig);
    Integer csLine = callSiteLine > 0 ? callSiteLine : null;
    String csStmtId = callSiteStmtId == null || callSiteStmtId.isEmpty() ? null : callSiteStmtId;
    Boolean ref = classification == Classification.NORMAL ? Boolean.TRUE : null;
    Boolean cycle = classification == Classification.CYCLE ? Boolean.TRUE : null;
    Boolean filtered = classification == Classification.FILTERED ? Boolean.TRUE : null;
    return new CfgChild(className, method, calleeSig, csLine, csStmtId, ref, cycle, filtered);
  }

  /**
   * Pass 2 — Build a single method's CFG with ref children.
   *
   * <p>No recursion. Each callee becomes a ref/cycle/filtered leaf via {@link #buildChildNode}.
   * Called in a flat loop for all discovered methods.
   */
  private MethodCfg buildMethodCFG(
      String sig, Map<String, SootMethod> sigToMethod, DiscoveryResult discovery) {
    SootMethod method = sigToMethod.get(sig);
    CallFrame frame = tracer.buildFrame(method, sig);

    BlockTrace blockInfo = buildBlockTrace(method);
    List<CfgBlockLike> blocks = new ArrayList<>();
    for (CfgBlock block : blockInfo.blocks()) {
      blocks.add(new RegularBlock(block.id(), block.stmts()));
    }
    List<CfgEdge> edges = new ArrayList<>(blockInfo.edges());

    // stmtId -> the block containing it. Exact; no searching by line.
    Map<String, String> stmtToBlock = new HashMap<>();
    for (CfgBlock block : blockInfo.blocks())
      for (var stmt : block.stmts()) stmtToBlock.put(stmt.stmtId(), block.id());

    List<DiscoveryResult.CalleeEntry> callSites =
        discovery.calleeMap().getOrDefault(sig, List.of());
    List<CfgChild> children = new ArrayList<>();
    int refCount = 0;
    for (DiscoveryResult.CalleeEntry entry : callSites) {
      int csLine = entry.callSiteLine();
      children.add(
          buildChildNode(
              entry.signature(), entry.classification(), csLine, entry.callSiteStmtId()));

      // The block comes from the STATEMENT (via its stmtId), not from the line. A call site with
      // no line info (synthetic/bridge/compiler-generated) is still perfectly placeable -- we know
      // exactly which block its statement is in -- so it still gets a ref block and a drilldown
      // edge. Only a statement in NO block has nowhere honest to hang them:
      //
      // SootUp's getStmts() (the linearised statement list, which is what buildcg walks via
      // CallGraph.callsFrom()) is a SUPERSET of getBlocksSorted() (the reachable block graph,
      // which is what we build blocks from). Statements in unreachable code -- e.g. a catch
      // handler the block graph does not reach -- exist as call sites but belong to no block. On
      // jdtcore this is real: Main.relocalize() has 19 statements but only 5 of them are in
      // blocks. "Has no stmtId" and "is unreachable" are the same fact: StatementIdIndex only
      // assigns ids while walking getBlocksSorted().
      //
      // Such a call site still gets a CHILD (it really is called) but no ref block and no
      // drilldown edge -- we have nowhere honest to hang them. Do NOT turn this into a throw -- it
      // is reachable, and a previous attempt to do so killed cfg-index on a real corpus.
      String srcBlock = stmtToBlock.get(entry.callSiteStmtId());
      if (srcBlock == null) {
        noBlockForCallSite.incrementAndGet();
        continue;
      }

      String refBlockId = "R" + refCount++;
      blocks.add(
          new RefBlock(
              refBlockId,
              entry.signature(),
              extractClassName(entry.signature()),
              extractMethodName(entry.signature()),
              List.of()));
      edges.add(new CfgEdge(srcBlock, refBlockId, null, "drilldown", null));
    }

    return new MethodCfg(
        frame.className(),
        frame.methodName(),
        sig,
        frame.entryLine(),
        frame.exitLine(),
        frame.exitLine() - frame.entryLine() + 1,
        frame.sourceTrace(),
        blocks,
        edges,
        blockInfo.traps(),
        children);
  }

  /** Whole-program: every method with a body is indexed; every project callee is a ref leaf. */
  public void writeCfgIndex(
      Map<String, SootMethod> sigToMethod,
      Function<String, List<CallSite>> calleeProvider,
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
                                site ->
                                    new DiscoveryResult.CalleeEntry(
                                        site.signature(),
                                        knownSignatures.contains(site.signature())
                                            ? Classification.NORMAL
                                            : Classification.FILTERED,
                                        site.line(),
                                        site.stmtId()))
                            .toList(),
                    (a, b) -> a,
                    LinkedHashMap::new));

    emitCfgIndex(
        new DiscoveryResult(new LinkedHashSet<>(sigToMethod.keySet()), calleeMap),
        sigToMethod,
        output);
  }

  /**
   * Build and stream a CFG for every method in {@code discovery}. Shared by the whole-program and
   * rooted paths -- they differ only in how the DiscoveryResult was produced.
   */
  public void emitCfgIndex(
      DiscoveryResult discovery, Map<String, SootMethod> sigToMethod, Path output)
      throws IOException {
    int total = sigToMethod.size();

    // Pre-load all method bodies in the main thread, so the parallel phase below is purely
    // CPU-bound CFG analysis over already-built bodies.
    //
    // Keep this serial. A parallel pre-load was measured faster (17.0s -> 12.1s on a
    // 15,165-method corpus) but produced output differing from the serial baseline in 10,679 of
    // those methods. SootMethod.getBody() is an unsynchronised per-method memoised Supplier, so
    // concurrent first-touch is not obviously safe, and whether the serial path is even
    // deterministic run-to-run was never established. Do not parallelise this without settling
    // that first.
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
    ExecutorService pool = Executors.newFixedThreadPool(nThreads);
    List<Map.Entry<String, Future<MethodCfg>>> futures = new ArrayList<>(total);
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
      for (Map.Entry<String, Future<MethodCfg>> entry : futures) {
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
    long skipped = noBlockForCallSite.get();
    if (skipped > 0) {
      log.info(
          "[cfg-index] {} call sites had no block (unreachable code); no drilldown edge emitted"
              + " for them",
          skipped);
    }
  }

  /**
   * Rooted: build a CFG for every method in {@code discovery} and emit the {@code {trace,
   * refIndex}} envelope -- {@code trace} is the root method's own {@link MethodCfg} (plus {@code
   * fromClass}/{@code fromLine}), and {@code refIndex} is every OTHER reachable method.
   */
  public void emitEnvelope(
      DiscoveryResult discovery,
      Map<String, SootMethod> sigToMethod,
      String rootSig,
      String fromClass,
      int fromLine,
      Path output)
      throws IOException {
    sigToMethod.values().parallelStream().forEach(SootMethod::getBody);
    int nThreads = Runtime.getRuntime().availableProcessors();
    ExecutorService pool = Executors.newFixedThreadPool(nThreads);
    Map<String, MethodCfg> built = new LinkedHashMap<>();
    List<Map.Entry<String, Future<MethodCfg>>> futures = new ArrayList<>(sigToMethod.size());
    for (String sig : sigToMethod.keySet()) {
      futures.add(Map.entry(sig, pool.submit(() -> buildMethodCFG(sig, sigToMethod, discovery))));
    }
    pool.shutdown();
    try {
      for (var e : futures) {
        built.put(e.getKey(), e.getValue().get());
      }
    } catch (InterruptedException | ExecutionException e) {
      throw new IOException("CFG build failed: " + e.getMessage(), e);
    }

    MethodCfg rootCfg = built.get(rootSig);
    ObjectMapper om = new ObjectMapper();
    try (JsonGenerator gen =
        om.createGenerator(output.toFile(), com.fasterxml.jackson.core.JsonEncoding.UTF8)) {
      gen.writeStartObject();
      gen.writeFieldName("trace");
      // root MethodCfg with fromClass/fromLine grafted on
      gen.writeStartObject();
      writeMethodCfgFields(gen, om, rootCfg);
      gen.writeStringField("fromClass", fromClass);
      gen.writeNumberField("fromLine", fromLine);
      gen.writeEndObject();
      gen.writeObjectFieldStart("refIndex");
      for (var entry : built.entrySet()) {
        if (!entry.getKey().equals(rootSig)) {
          gen.writeObjectField(entry.getKey(), entry.getValue());
        }
      }
      gen.writeEndObject();
      gen.writeEndObject();
    }
  }

  /** Streams a {@link MethodCfg}'s own fields, so extra fields can be appended into the object. */
  private void writeMethodCfgFields(JsonGenerator gen, ObjectMapper om, MethodCfg cfg)
      throws IOException {
    JsonNode node = om.valueToTree(cfg);
    var it = node.fields();
    while (it.hasNext()) {
      var f = it.next();
      gen.writeFieldName(f.getKey());
      gen.writeTree(f.getValue());
    }
  }

  /**
   * Count of call sites whose statement was not found in any block (unreachable code -- see the
   * comment in {@link #buildMethodCFG}). Incremented concurrently from the {@code emitCfgIndex}
   * thread pool, so this must be atomic; it is instance state, not static, so it resets per {@link
   * ForwardTracer} instance/run.
   */
  private final AtomicLong noBlockForCallSite = new AtomicLong();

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

  /** Both maps from callgraph.json, plus the roots it was seeded from (empty = whole-program). */
  record CallGraphMaps(
      Map<String, List<String>> callees,
      Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites,
      List<String> seededFrom) {}

  /**
   * Memoised result of {@link #loadCallGraphMaps()}, populated on first use by {@link #maps()}.
   * callgraph.json can be tens of MB on a real codebase, so every caller within one {@link
   * ForwardTracer} instance -- {@link #buildCalleeProvider()} and {@link #assertCanAnswer} -- must
   * share a single parse rather than each re-reading the file.
   */
  private CallGraphMaps cachedMaps;

  private CallGraphMaps maps() throws IOException {
    if (cachedMaps == null) {
      cachedMaps = loadCallGraphMaps();
    }
    return cachedMaps;
  }

  /**
   * Refuse to answer a query rooted at {@code rootSig} if this call graph was root-seeded from
   * different root(s). Reuses the cached parse from {@link #maps()} -- does not re-read
   * callgraph.json.
   *
   * <p>The rule is membership in {@code seededFrom}, NOT reachability: a method CHA explored but
   * with no callees is absent from {@code callees}, and so is a method CHA never explored. The two
   * are indistinguishable in the output, so a reachability check would silently pass the second
   * case.
   */
  public void assertCanAnswer(String rootSig) throws IOException {
    List<String> seededFrom = maps().seededFrom();
    if (seededFrom.isEmpty() || seededFrom.contains(rootSig)) {
      return;
    }
    throw new IllegalArgumentException(
        "this call graph is root-seeded from\n  "
            + String.join("\n  ", seededFrom)
            + "\nIt cannot answer a query rooted at\n  "
            + rootSig
            + "\nRe-run buildcg with --from for that root, or without --from for a"
            + " whole-program graph.");
  }

  /**
   * Refuse a whole-program query (no {@code --from}) against a root-seeded call graph. A
   * root-seeded graph holds only what its seed root(s) reached: it CANNOT be treated as a
   * whole-program graph under any root, because there is no single root whose membership in {@code
   * seededFrom} would make that sound. Reuses the cached parse from {@link #maps()}.
   */
  public void assertWholeProgram() throws IOException {
    List<String> seededFrom = maps().seededFrom();
    if (seededFrom.isEmpty()) {
      return;
    }
    throw new IllegalArgumentException(
        "this call graph is root-seeded from\n  "
            + String.join("\n  ", seededFrom)
            + "\nIt cannot answer a whole-program query.\n"
            + "Re-run buildcg without --from for a whole-program graph.");
  }

  CallGraphMaps loadCallGraphMaps() throws IOException {
    Path cache = tracer.getCallGraphCache();
    if (cache == null || !Files.exists(cache)) {
      throw new RuntimeException("Call graph not found. Run `buildcg` first.");
    }
    return loadCallGraphMaps(cache);
  }

  /** Package-private overload taking the cache path directly, for unit-testing the JSON parsing. */
  CallGraphMaps loadCallGraphMaps(Path cache) throws IOException {
    log.info("Loading call graph from {}...", cache);
    ObjectMapper m = new ObjectMapper();
    JsonNode root = m.readTree(cache.toFile());
    Map<String, List<String>> callees =
        m.convertValue(root.get("callees"), new TypeReference<>() {});
    JsonNode callsitesNode = root.get("callsites");
    String rebuildMessage =
        "callgraph.json predates the per-call-site schema (callsites must map each callee to a"
            + " LIST of {stmtId, line} objects, one per invoke statement). Run `buildcg` again to"
            + " rebuild it.";
    if (callsitesNode == null || callsitesNode.isNull()) {
      throw new RuntimeException(rebuildMessage);
    }
    boolean hasInvalidCallsiteValue =
        callsitesNode.properties().stream()
            .flatMap(callerEntry -> callerEntry.getValue().properties().stream())
            .anyMatch(
                calleeEntry ->
                    !calleeEntry.getValue().isArray()
                        || java.util.stream.StreamSupport.stream(
                                calleeEntry.getValue().spliterator(), false)
                            .anyMatch(elem -> !elem.isObject()));
    if (hasInvalidCallsiteValue) {
      throw new RuntimeException(rebuildMessage);
    }
    Map<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> callsites;
    try {
      callsites = m.convertValue(callsitesNode, new TypeReference<>() {});
    } catch (IllegalArgumentException e) {
      throw new RuntimeException(rebuildMessage, e);
    }
    JsonNode seededNode = root.get("seededFrom");
    List<String> seededFrom = new ArrayList<>();
    if (seededNode != null && seededNode.isArray()) {
      seededNode.forEach(n -> seededFrom.add(n.asText()));
    }
    log.info("Loaded {} callers, {} with call sites", callees.size(), callsites.size());
    return new CallGraphMaps(callees, callsites, seededFrom);
  }

  /**
   * One CallSite per invoke, read from the call graph's `callsites` map.
   *
   * <p>Reads `callsites`, NOT `callees`. `callees` is project-filtered, so building from it would
   * drop every library call -- and those must still appear as `filtered` children. `callsites`
   * holds every target, project or not, each with its line list.
   *
   * <p>A callee present in `callees` but absent from `callsites` was only ever called from a
   * statement with no line info; it still yields one CallSite, with line 0.
   *
   * <p>Output is sorted by line ascending, so children/ref-blocks/drilldown-edges land in program
   * order and R-index numbering matches the DB path (which orders by statement ordinal). Line-0
   * (unknown) call sites sort LAST -- they are synthetic/bridge/compiler-generated and have no
   * program-order position of their own.
   */
  public Function<String, List<CallSite>> buildCalleeProvider() throws IOException {
    CallGraphMaps maps = maps();
    return sig -> {
      List<CallSite> out = new ArrayList<>();
      Map<String, List<CallGraphBuilder.CallSiteRef>> sites =
          maps.callsites().getOrDefault(sig, Map.of());
      sites.forEach(
          (target, refs) ->
              refs.forEach(
                  ref ->
                      // An absent line/stmtId is an ABSENT KEY on the wire (NON_NULL), so both
                      // arrive as null. CallSite's internal 0/"" are what the rest of this class
                      // already treats as "unknown"; the conversion happens here, at the boundary,
                      // and nowhere else.
                      out.add(
                          new CallSite(
                              target,
                              ref.line() == null ? 0 : ref.line(),
                              ref.stmtId() == null ? "" : ref.stmtId()))));
      // callees with no recorded line (line <= 0 statements) still need a child
      for (String callee : maps.callees().getOrDefault(sig, List.of())) {
        if (!sites.containsKey(callee)) out.add(new CallSite(callee, 0, ""));
      }
      out.sort(Comparator.comparingInt(cs -> cs.line() <= 0 ? Integer.MAX_VALUE : cs.line()));
      return out;
    };
  }

  /** Mutable accumulator used while building trap data during block traversal. */
  private static final class TrapBuilder {
    final String handler;
    final String type;
    final List<String> coveredBlocks = new ArrayList<>();
    List<String> handlerBlocks = new ArrayList<>();

    TrapBuilder(String handler, String type) {
      this.handler = handler;
      this.type = type;
    }

    TrapHandler build() {
      return new TrapHandler(
          handler, type, new ArrayList<>(coveredBlocks), new ArrayList<>(handlerBlocks));
    }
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

    Map<String, TrapBuilder> trapsMap = new LinkedHashMap<>();
    List<CfgBlock> blockList = new ArrayList<>();
    List<CfgEdge> edgeList = new ArrayList<>();

    for (BasicBlock<?> block : blocks) {
      String blockId = statementIdIndex.globalId(block.getHead());

      List<CfgBlockStmt> stmtList = new ArrayList<>();
      for (Stmt stmt : block.getStmts()) {
        int line = stmtAnalyzer.stmtLine(stmt);
        stmtList.add(new CfgBlockStmt(statementIdIndex.globalId(stmt), line));
      }

      // Build top-level edges
      List<? extends BasicBlock<?>> successors = block.getSuccessors();
      boolean isBranch = block.getTail() instanceof JIfStmt && successors.size() == 2;
      for (int si = 0; si < successors.size(); si++) {
        String succId = stmtToBlockId.get(successors.get(si).getHead());
        if (succId != null) {
          String label = isBranch ? (si == 0 ? "T" : "F") : null;
          edgeList.add(new CfgEdge(blockId, succId, label, null, null));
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
              TrapBuilder trap =
                  trapsMap.computeIfAbsent(trapKey, k -> new TrapBuilder(succId, type.toString()));
              trap.coveredBlocks.add(blockId);

              // Emit trap edge so intra-slice BFS can reach handler blocks
              edgeList.add(new CfgEdge(blockId, succId, null, "trap", type.toString()));
            }
          });

      blockList.add(new CfgBlock(blockId, stmtList));
    }

    // Build successor lookup for BFS from normal-flow edges only (exclude trap edges).
    // Trap edges are included in edgeList for intra-slice use but must not affect
    // normalFlow computation or handler-block discovery.
    Map<String, List<String>> succMap = new LinkedHashMap<>();
    for (CfgEdge edge : edgeList) {
      if ("trap".equals(edge.kind())) continue;
      succMap.computeIfAbsent(edge.fromBlock(), k -> new ArrayList<>()).add(edge.toBlock());
    }

    // Compute normal flow: blocks reachable from method entry via normal successors.
    // Handler entries are only reachable via exceptional edges, so they won't appear here.
    Set<String> normalFlow = new LinkedHashSet<>();
    Queue<String> nfQueue = new ArrayDeque<>();
    String entryBlockId = blockList.isEmpty() ? "" : blockList.get(0).id();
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
    for (TrapBuilder trap : trapsMap.values()) {
      Set<String> handlerBlocks = new LinkedHashSet<>();
      Queue<String> queue = new ArrayDeque<>();
      queue.add(trap.handler);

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
      trap.handlerBlocks = new ArrayList<>(handlerBlocks);
    }

    // --- Gap-fill: add intermediate blocks missing from coveredBlocks ---
    Map<String, Set<String>> predMap = buildPredecessorMap(succMap);
    Set<String> allHandlerEntries = new HashSet<>();
    for (TrapBuilder trap : trapsMap.values()) {
      allHandlerEntries.add(trap.handler);
    }
    for (TrapBuilder trap : trapsMap.values()) {
      Set<String> filled =
          fillCoverageGaps(
              new LinkedHashSet<>(trap.coveredBlocks), succMap, predMap, allHandlerEntries);
      trap.coveredBlocks.clear();
      trap.coveredBlocks.addAll(filled);
    }

    // --- Detect inlined handler copies (e.g., normal-path finally blocks) ---
    Map<String, CfgBlock> blockById = new LinkedHashMap<>();
    for (CfgBlock b : blockList) {
      blockById.put(b.id(), b);
    }
    Set<String> allAssigned = new HashSet<>();
    for (TrapBuilder trap : trapsMap.values()) {
      allAssigned.addAll(trap.handlerBlocks);
      allAssigned.addAll(trap.coveredBlocks);
    }
    for (TrapBuilder trap : trapsMap.values()) {
      CfgBlock handlerBlock = blockById.get(trap.handler);
      if (handlerBlock == null) continue;
      Set<Integer> handlerLines = sourceLines(handlerBlock);
      if (handlerLines.isEmpty()) continue;
      for (CfgBlock b : blockList) {
        if (allAssigned.contains(b.id())) continue;
        Set<Integer> blines = sourceLines(b);
        if (!blines.isEmpty() && handlerLines.containsAll(blines)) {
          trap.handlerBlocks.add(b.id());
          allAssigned.add(b.id());
        }
      }
    }

    List<TrapHandler> typedTraps = trapsMap.values().stream().map(TrapBuilder::build).toList();

    return new BlockTrace(blockList, edgeList, typedTraps);
  }

  /** Extract positive source line numbers from a block's stmts. */
  Set<Integer> sourceLines(CfgBlock block) {
    Set<Integer> lines = new LinkedHashSet<>();
    for (CfgBlockStmt stmt : block.stmts()) {
      if (stmt.line() > 0) lines.add(stmt.line());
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
