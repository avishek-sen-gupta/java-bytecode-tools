package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

class CfgIndexCommandIntegrationTest {

  static final String ORDER_SERVICE_SIG =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  @TempDir static Path sharedDir;

  @TempDir Path outputDir;

  @BeforeAll
  static void buildCallGraph() {
    int exit =
        new CommandLine(new CLI())
            .execute(
                "--prefix",
                "com.example.app",
                Paths.get("../../test-fixtures/classes").toAbsolutePath().toString(),
                "buildcg",
                "--output",
                sharedDir.resolve("callgraph.json").toString());
    assertEquals(0, exit, "buildcg must succeed before cfg-index tests can run");
  }

  private Path fixtureClasses() {
    return Paths.get("../../test-fixtures/classes").toAbsolutePath();
  }

  private Path resolveCallGraph() {
    return sharedDir.resolve("callgraph.json");
  }

  private int runCfgIndex(Path cgPath, Path cfgOutput) {
    return new CommandLine(new CLI())
        .execute(
            "--prefix",
            "com.example.app",
            fixtureClasses().toString(),
            "cfg-index",
            "--call-graph",
            cgPath.toString(),
            "--cfg-output",
            cfgOutput.toString());
  }

  @SuppressWarnings("unchecked")
  @Test
  void outputHasNoTraceKey() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");

    int exit = runCfgIndex(cgPath, cfgOutput);
    assertEquals(0, exit, "cfg-index should exit 0");

    Map<String, Object> output = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    assertFalse(output.containsKey("trace"), "Output must NOT contain 'trace' key");
  }

  @SuppressWarnings("unchecked")
  @Test
  void refIndexContainsOrderServiceMethod() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");

    int exit = runCfgIndex(cgPath, cfgOutput);
    assertEquals(0, exit, "cfg-index should exit 0");

    Map<String, Object> output = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    Map<String, Object> refIndex = (Map<String, Object>) output.get("refIndex");
    assertNotNull(refIndex, "Output must have 'refIndex'");
    assertTrue(
        refIndex.containsKey(ORDER_SERVICE_SIG),
        "refIndex must contain " + ORDER_SERVICE_SIG + "; keys: " + refIndex.keySet());
  }

  @SuppressWarnings("unchecked")
  @Test
  void eachRefIndexEntryHasRequiredFields() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");

    int exit = runCfgIndex(cgPath, cfgOutput);
    assertEquals(0, exit, "cfg-index should exit 0");

    Map<String, Object> output = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    Map<String, Object> refIndex = (Map<String, Object>) output.get("refIndex");
    assertFalse(refIndex.isEmpty(), "refIndex must not be empty");

    for (Map.Entry<String, Object> entry : refIndex.entrySet()) {
      Map<String, Object> methodCfg = (Map<String, Object>) entry.getValue();
      String sig = entry.getKey();
      assertTrue(methodCfg.containsKey("blocks"), sig + " missing 'blocks'");
      assertTrue(methodCfg.containsKey("edges"), sig + " missing 'edges'");
      assertTrue(methodCfg.containsKey("traps"), sig + " missing 'traps'");
      assertTrue(methodCfg.containsKey("children"), sig + " missing 'children'");
    }
  }

  @SuppressWarnings("unchecked")
  @Test
  void atLeastOneEntryHasRefChild() throws Exception {
    Path cgPath = resolveCallGraph();
    Path cfgOutput = outputDir.resolve("cfg-index.json");

    int exit = runCfgIndex(cgPath, cfgOutput);
    assertEquals(0, exit, "cfg-index should exit 0");

    Map<String, Object> output = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    Map<String, Object> refIndex = (Map<String, Object>) output.get("refIndex");

    boolean foundRefChild =
        refIndex.values().stream()
            .map(v -> (Map<String, Object>) v)
            .flatMap(m -> ((List<Map<String, Object>>) m.get("children")).stream())
            .anyMatch(child -> Boolean.TRUE.equals(child.get("ref")));

    assertTrue(foundRefChild, "At least one refIndex entry must have a child with ref==true");
  }

  private static final String CONTROLLER_CLASS = "com.example.app.OrderController";
  private static final String CONTROLLER_METHOD = "handleGet";

  /**
   * Runs cfg-index with the shared call graph. --call-graph is REQUIRED: without it cfg-index would
   * read declared invoke targets straight from bytecode and dead-end at every interface or abstract
   * method, silently under-approximating the program.
   */
  private int runCfgIndex(Path out, String... extra) {
    List<String> args =
        new java.util.ArrayList<>(
            List.of(
                "--prefix",
                "com.example.app",
                fixtureClasses().toString(),
                "cfg-index",
                "--call-graph",
                resolveCallGraph().toString(),
                "--cfg-output",
                out.toString()));
    args.addAll(List.of(extra));
    return new CommandLine(new CLI()).execute(args.toArray(new String[0]));
  }

  /** Same, but WITHOUT --call-graph -- used only to prove the command rejects that. */
  private int runCfgIndexWithoutCallGraph(Path out, String... extra) {
    List<String> args =
        new java.util.ArrayList<>(
            List.of(
                "--prefix",
                "com.example.app",
                fixtureClasses().toString(),
                "cfg-index",
                "--cfg-output",
                out.toString()));
    args.addAll(List.of(extra));
    return new CommandLine(new CLI()).execute(args.toArray(new String[0]));
  }

  @SuppressWarnings("unchecked")
  @Test
  void rootedOutputIsEnvelopeWithTraceAndScopedRefIndex() throws Exception {
    Path cfgOutput = outputDir.resolve("cfg-root.json");
    int exit =
        new CommandLine(new CLI())
            .execute(
                "--prefix",
                "com.example.app",
                fixtureClasses().toString(),
                "cfg-index",
                "--call-graph",
                resolveCallGraph().toString(),
                "--from",
                "com.example.app.OrderService",
                "--from-method",
                "processOrder",
                "--cfg-output",
                cfgOutput.toString());
    assertEquals(0, exit);
    Map<String, Object> env = new ObjectMapper().readValue(cfgOutput.toFile(), Map.class);
    assertTrue(env.containsKey("trace"), "envelope must have a trace key");
    assertTrue(env.containsKey("refIndex"), "envelope must have a refIndex key");
    Map<String, Object> trace = (Map<String, Object>) env.get("trace");
    assertEquals("com.example.app.OrderService", trace.get("fromClass"));
    assertEquals(ORDER_SERVICE_SIG, trace.get("methodSignature"));
    Map<String, Object> refIndex = (Map<String, Object>) env.get("refIndex");
    assertFalse(refIndex.containsKey(ORDER_SERVICE_SIG), "root must be excluded from refIndex");
  }

  @Test
  void callGraphIsRequired() {
    // cfg-index is layered on buildcg: the call graph is what resolves virtual dispatch to a
    // concrete implementation. Without it, an interface call resolves to the DECLARED type, which
    // is abstract, has no body, and is therefore classified FILTERED -- so the walk stops dead at
    // the abstraction boundary and never enters the implementation. Silently. Fail instead.
    assertNotEquals(
        0,
        runCfgIndexWithoutCallGraph(outputDir.resolve("no-cg.json")),
        "cfg-index must refuse to run without --call-graph");
  }

  @SuppressWarnings("unchecked")
  private Map<String, Map<String, Object>> refIndexOf(Path json) throws Exception {
    Map<String, Object> root = new ObjectMapper().readValue(json.toFile(), Map.class);
    return (Map<String, Map<String, Object>>) root.get("refIndex");
  }

  /** Replicates cfg-root's DFS: follow children with ref == true. */
  @SuppressWarnings("unchecked")
  private java.util.Set<String> reachableFrom(
      String rootSig, Map<String, Map<String, Object>> index) {
    java.util.Set<String> seen = new java.util.LinkedHashSet<>();
    java.util.Deque<String> stack = new java.util.ArrayDeque<>();
    stack.push(rootSig);
    while (!stack.isEmpty()) {
      String sig = stack.pop();
      if (!seen.add(sig)) continue;
      Map<String, Object> entry = index.get(sig);
      if (entry == null) continue;
      List<Map<String, Object>> children =
          (List<Map<String, Object>>) entry.getOrDefault("children", List.of());
      for (Map<String, Object> child : children) {
        if (Boolean.TRUE.equals(child.get("ref"))) {
          String s = (String) child.get("methodSignature");
          if (s != null && !seen.contains(s)) stack.push(s);
        }
      }
    }
    return seen;
  }

  @SuppressWarnings("unchecked")
  @Test
  void rootedIndexEqualsReachableSubsetOfWholeProgram() throws Exception {
    Path whole = outputDir.resolve("whole.json");
    Path rooted = outputDir.resolve("rooted.json");

    assertEquals(0, runCfgIndex(whole));
    assertEquals(
        0, runCfgIndex(rooted, "--from", CONTROLLER_CLASS, "--from-method", CONTROLLER_METHOD));

    Map<String, Map<String, Object>> wholeIdx = refIndexOf(whole);
    Map<String, Object> rootedRoot = new ObjectMapper().readValue(rooted.toFile(), Map.class);
    Map<String, Object> trace = (Map<String, Object>) rootedRoot.get("trace");
    Map<String, Map<String, Object>> rootedIdx =
        (Map<String, Map<String, Object>>) rootedRoot.get("refIndex");

    String rootSig =
        wholeIdx.keySet().stream()
            .filter(s -> s.startsWith("<" + CONTROLLER_CLASS + ":"))
            .filter(s -> s.contains(" " + CONTROLLER_METHOD + "("))
            .findFirst()
            .orElseThrow(() -> new AssertionError("root not found in whole-program index"));

    java.util.Set<String> expected = reachableFrom(rootSig, wholeIdx);
    expected.remove(rootSig);

    assertEquals(
        expected,
        rootedIdx.keySet(),
        "rooted refIndex must be exactly the reachable set, minus the root (which lives in trace)");
    for (String sig : expected) {
      assertEquals(wholeIdx.get(sig), rootedIdx.get(sig), "CFG must be identical for " + sig);
    }

    assertEquals(rootSig, trace.get("methodSignature"), "trace must be the root method's CFG");
    Map<String, Object> wholeRootCfg = wholeIdx.get(rootSig);
    for (String key : wholeRootCfg.keySet()) {
      assertEquals(
          wholeRootCfg.get(key),
          trace.get(key),
          "trace." + key + " must match the whole-program root CFG");
    }
  }

  @Test
  void rootedIndexIsSmallerThanWholeProgram() throws Exception {
    Path whole = outputDir.resolve("w2.json");
    Path rooted = outputDir.resolve("r2.json");
    assertEquals(0, runCfgIndex(whole));
    assertEquals(
        0, runCfgIndex(rooted, "--from", CONTROLLER_CLASS, "--from-method", CONTROLLER_METHOD));
    assertTrue(
        refIndexOf(rooted).size() < refIndexOf(whole).size(),
        "the whole point is to build fewer methods");
  }

  @SuppressWarnings("unchecked")
  @Test
  void rootedIndexHasTraceKeyAndNoCycleFlag() throws Exception {
    Path rooted = outputDir.resolve("r3.json");
    assertEquals(
        0, runCfgIndex(rooted, "--from", CONTROLLER_CLASS, "--from-method", CONTROLLER_METHOD));

    Map<String, Object> root = new ObjectMapper().readValue(rooted.toFile(), Map.class);
    assertTrue(root.containsKey("trace"), "rooted output must be the {trace, refIndex} envelope");
    assertFalse(
        new String(java.nio.file.Files.readAllBytes(rooted)).contains("\"cycle\""),
        "CYCLE must never be emitted");
  }

  @SuppressWarnings("unchecked")
  @Test
  void fromLineSelectsTheSameRootAsFromMethod() throws Exception {
    Path byMethod = outputDir.resolve("bm.json");
    assertEquals(
        0, runCfgIndex(byMethod, "--from", CONTROLLER_CLASS, "--from-method", CONTROLLER_METHOD));

    Map<String, Object> byMethodRoot = new ObjectMapper().readValue(byMethod.toFile(), Map.class);
    Map<String, Object> trace = (Map<String, Object>) byMethodRoot.get("trace");
    int line = (Integer) trace.get("lineStart");

    Path byLine = outputDir.resolve("bl.json");
    assertEquals(
        0, runCfgIndex(byLine, "--from", CONTROLLER_CLASS, "--from-line", String.valueOf(line)));
    assertEquals(refIndexOf(byMethod).keySet(), refIndexOf(byLine).keySet());
  }

  @Test
  void fromMethodWithoutFromIsRejected() {
    Path out = outputDir.resolve("bad1.json");
    assertNotEquals(0, runCfgIndex(out, "--from-method", "handleGet"));
  }

  @Test
  void fromWithBothMethodAndLineIsRejected() {
    Path out = outputDir.resolve("bad2.json");
    assertNotEquals(
        0,
        runCfgIndex(
            out, "--from", CONTROLLER_CLASS, "--from-method", "handleGet", "--from-line", "5"));
  }

  @Test
  void fromWithNeitherMethodNorLineIsRejected() {
    Path out = outputDir.resolve("bad3.json");
    assertNotEquals(0, runCfgIndex(out, "--from", CONTROLLER_CLASS));
  }

  @Test
  void unknownRootClassFails() {
    Path out = outputDir.resolve("bad4.json");
    assertNotEquals(
        0, runCfgIndex(out, "--from", "com.example.app.NoSuchClass", "--from-method", "x"));
  }

  private static final String NESTED_EXCEPTION_SIG =
      "<com.example.app.NestedExceptionService: void nestedHandle(int)>";

  @SuppressWarnings("unchecked")
  @Test
  void callSiteCalledFromTwoLinesYieldsTwoChildrenWithDifferentLines() throws Exception {
    Path cfgOutput = outputDir.resolve("nested.json");
    assertEquals(0, runCfgIndex(cfgOutput));

    Map<String, Map<String, Object>> refIndex = refIndexOf(cfgOutput);
    Map<String, Object> methodCfg = refIndex.get(NESTED_EXCEPTION_SIG);
    assertNotNull(methodCfg, "refIndex must contain " + NESTED_EXCEPTION_SIG);

    List<Map<String, Object>> printlnChildren =
        ((List<Map<String, Object>>) methodCfg.get("children"))
            .stream().filter(c -> "println".equals(c.get("method"))).toList();

    assertEquals(
        2,
        printlnChildren.size(),
        "nestedHandle calls println from two distinct lines (9 and 13); expected two children,"
            + " got: "
            + printlnChildren);

    List<Integer> lines =
        printlnChildren.stream().map(c -> (Integer) c.get("callSiteLine")).sorted().toList();
    assertEquals(List.of(9, 13), lines, "call-site lines must be the two distinct call sites");
  }

  /**
   * Every REACHABLE call site's line is a real line of its caller's blocks.
   *
   * <p>Restricted to children that carry a {@code callSiteStmtId}, and that restriction IS the
   * assertion. An UNREACHABLE call site (statement in no block — the catch-and-rethrow in {@code
   * UnreachableCallSiteFixture.relocalizeLike}) carries a genuine source line whose statement
   * belongs to no block, so its line is legitimately absent from {@code blocks[].stmts[].line}.
   *
   * <p>Asserting this over ALL children would be asserting that unreachable code does not exist —
   * which is precisely the assumption that hid this class of bug until a real corpus found it.
   */
  @SuppressWarnings("unchecked")
  @Test
  void everyReachableCallSiteLineIsARealLineOfTheMethodBody() throws Exception {
    Path cfgOutput = outputDir.resolve("lines.json");
    assertEquals(0, runCfgIndex(cfgOutput));

    Map<String, Map<String, Object>> refIndex = refIndexOf(cfgOutput);

    for (Map.Entry<String, Map<String, Object>> methodEntry : refIndex.entrySet()) {
      Map<String, Object> methodCfg = methodEntry.getValue();
      List<Map<String, Object>> blocks = (List<Map<String, Object>>) methodCfg.get("blocks");
      Set<Integer> bodyLines =
          blocks.stream()
              .flatMap(b -> ((List<Map<String, Object>>) b.get("stmts")).stream())
              .map(s -> (Integer) s.get("line"))
              .collect(java.util.stream.Collectors.toSet());

      List<Map<String, Object>> children = (List<Map<String, Object>>) methodCfg.get("children");
      for (Map<String, Object> child : children) {
        Integer csLine = (Integer) child.get("callSiteLine");
        if (csLine == null) continue;
        // No stmtId => the statement is in no block => its line cannot be a block's line.
        if (child.get("callSiteStmtId") == null) continue;
        assertTrue(
            bodyLines.contains(csLine),
            methodEntry.getKey()
                + ": callSiteLine "
                + csLine
                + " for child "
                + child
                + " is not a real line of the method body "
                + bodyLines);
      }
    }
  }

  /**
   * The invariant is exact equality: {@code drilldownEdges == childrenWithACallSiteStmtId}, NOT an
   * inequality against {@code callSiteLine}.
   *
   * <p>{@code callSiteLine} and {@code callSiteStmtId} are independent facts about a call site:
   *
   * <ul>
   *   <li><b>unreachable</b> -- the statement is in NO block (SootUp's {@code getStmts()}, the
   *       linearised statement list that buildcg walks, is a SUPERSET of {@code getBlocksSorted()},
   *       the reachable block graph that cfg-index builds blocks from). No block means no {@code
   *       stmtId} (see {@code StatementIdIndex}, which only assigns ids while walking {@code
   *       getBlocksSorted()}) and so no drilldown edge -- there is nowhere honest to hang one. It
   *       may or may not still have a line. Real-corpus evidence: on jdtcore, {@code
   *       <org.eclipse.jdt.internal.compiler.batch.Main: void relocalize()>} has 19 statements but
   *       only 5 land in blocks.
   *   <li><b>no line info</b> -- the statement IS in a block (synthetic/bridge/compiler-generated
   *       code with no source line), so it has a {@code stmtId} and a drilldown edge is emitted,
   *       even though {@code callSiteLine} is absent. On jdtcore this is 1,142 call sites.
   * </ul>
   *
   * <p>So a child may carry a {@code callSiteStmtId} with no {@code callSiteLine}, or a {@code
   * callSiteLine} with no {@code callSiteStmtId} -- neither implies the other. The only thing that
   * determines whether a drilldown edge exists is {@code callSiteStmtId}, because that is what
   * identifies the block.
   */
  @SuppressWarnings("unchecked")
  @Test
  void drilldownEdgeCountEqualsChildrenWithACallSiteStmtId() throws Exception {
    Path cfgOutput = outputDir.resolve("drilldown.json");
    assertEquals(0, runCfgIndex(cfgOutput));

    Map<String, Map<String, Object>> refIndex = refIndexOf(cfgOutput);

    long totalChildrenWithStmtId = 0;
    long totalDrilldownEdges = 0;
    for (Map.Entry<String, Map<String, Object>> methodEntry : refIndex.entrySet()) {
      Map<String, Object> methodCfg = methodEntry.getValue();
      List<Map<String, Object>> children = (List<Map<String, Object>>) methodCfg.get("children");
      long childrenWithStmtId =
          children.stream().filter(c -> c.get("callSiteStmtId") != null).count();

      List<Map<String, Object>> edges = (List<Map<String, Object>>) methodCfg.get("edges");
      long drilldownEdges = edges.stream().filter(e -> "drilldown".equals(e.get("kind"))).count();

      assertEquals(
          childrenWithStmtId,
          drilldownEdges,
          methodEntry.getKey()
              + ": drilldown edge count must equal number of children with a callSiteStmtId");

      totalChildrenWithStmtId += childrenWithStmtId;
      totalDrilldownEdges += drilldownEdges;
    }

    assertEquals(
        totalChildrenWithStmtId,
        totalDrilldownEdges,
        "total drilldown edges must equal total children with a callSiteStmtId");
  }

  @Test
  void rootOutsidePrefixFails() {
    // java.lang.String is resolvable on the classpath but outside --prefix com.example.app;
    // succeeding here would silently violate the rooted/whole-program equivalence property.
    Path out = outputDir.resolve("bad5.json");
    assertNotEquals(0, runCfgIndex(out, "--from", "java.lang.String", "--from-method", "length"));
  }

  @Test
  void sameLineTwiceYieldsTwoChildrenWithDistinctStmtIds() throws Exception {
    Path out = outputDir.resolve("samelinetwice.json");
    assertEquals(0, runCfgIndex(out));
    Map<String, Map<String, Object>> idx = refIndexOf(out);
    String caller =
        "<com.example.app.CallSiteFixture: java.lang.String"
            + " sameLineTwice(java.lang.String,java.lang.String)>";
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> children =
        (List<Map<String, Object>>) idx.get(caller).get("children");
    List<Map<String, Object>> trims =
        children.stream()
            .filter(c -> String.valueOf(c.get("methodSignature")).contains("trim"))
            .toList();
    assertEquals(2, trims.size(), "two invokes on one line => two children");
    assertEquals(
        2,
        trims.stream().map(c -> c.get("callSiteStmtId")).distinct().count(),
        "the two children must be distinguishable by callSiteStmtId");
    assertEquals(
        1,
        trims.stream().map(c -> c.get("callSiteLine")).distinct().count(),
        "...while sharing a line");
  }

  @Test
  void forEachHeaderDrilldownEdgesComeFromDifferentBlocks() throws Exception {
    Path out = outputDir.resolve("foreach.json");
    assertEquals(0, runCfgIndex(out));
    Map<String, Map<String, Object>> idx = refIndexOf(out);
    String caller = "<com.example.app.CallSiteFixture: int forEachHeader(java.util.List)>";
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> edges = (List<Map<String, Object>>) idx.get(caller).get("edges");
    List<Object> fromBlocks =
        edges.stream()
            .filter(e -> "drilldown".equals(e.get("kind")))
            .map(e -> e.get("fromBlock"))
            .toList();
    assertTrue(
        new java.util.HashSet<>(fromBlocks).size() > 1,
        "a for-each header's invokes live in DIFFERENT blocks, so their drilldown edges must "
            + "come from different blocks -- got "
            + fromBlocks);
  }

  @Test
  void everyDrilldownEdgeComesFromTheBlockContainingItsStatement() throws Exception {
    Path out = outputDir.resolve("blocks.json");
    assertEquals(0, runCfgIndex(out));
    Map<String, Map<String, Object>> idx = refIndexOf(out);
    for (var e : idx.entrySet()) {
      Map<String, Object> m = e.getValue();
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> blocks =
          (List<Map<String, Object>>) m.getOrDefault("blocks", List.of());
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> children =
          (List<Map<String, Object>>) m.getOrDefault("children", List.of());
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> edges =
          (List<Map<String, Object>>) m.getOrDefault("edges", List.of());

      // stmtId -> the block that contains it
      Map<Object, Object> stmtToBlock = new java.util.HashMap<>();
      for (Map<String, Object> b : blocks) {
        @SuppressWarnings("unchecked")
        List<Map<String, Object>> stmts =
            (List<Map<String, Object>>) b.getOrDefault("stmts", List.of());
        for (Map<String, Object> s : stmts) stmtToBlock.put(s.get("stmtId"), b.get("id"));
      }
      // R<n> -> the child it came from (children with a stmtId get ref blocks, in order)
      List<Map<String, Object>> withStmt =
          children.stream().filter(c -> c.get("callSiteStmtId") != null).toList();
      for (Map<String, Object> edge : edges) {
        if (!"drilldown".equals(edge.get("kind"))) continue;
        int n = Integer.parseInt(String.valueOf(edge.get("toBlock")).substring(1));
        Object stmtId = withStmt.get(n).get("callSiteStmtId");
        assertEquals(
            stmtToBlock.get(stmtId),
            edge.get("fromBlock"),
            "drilldown edge must originate from the block CONTAINING its invoke statement, in "
                + e.getKey());
      }
    }
  }

  private int runCfgIndexRooted(
      Path callGraph, Path cfgOutput, String fromClass, String fromMethod) {
    return new CommandLine(new CLI())
        .execute(
            "--prefix",
            "com.example.app",
            fixtureClasses().toString(),
            "cfg-index",
            "--call-graph",
            callGraph.toString(),
            "--cfg-output",
            cfgOutput.toString(),
            "--from",
            fromClass,
            "--from-method",
            fromMethod);
  }

  /**
   * A root-seeded call graph must be REFUSED for a root it was not seeded from — loudly, not by
   * silently returning an empty index. The distinction is the entire point of the guard: a
   * truncated-but-well-formed index is indistinguishable from a correct one.
   *
   * <p>picocli's {@code execute()} never rethrows a business-logic exception to the caller (see
   * {@code CommandLine.execute(String...)}): it always routes it through the default execution
   * exception handler, which prints the exception and returns a non-zero exit code. So the guard is
   * observed here via a non-zero exit code plus the printed message, not via {@code assertThrows}.
   */
  @Test
  void cfgIndexRefusesASeededGraphForADifferentRoot() throws Exception {
    Path seeded = outputDir.resolve("seeded-cg.json");
    Files.writeString(
        seeded,
        """
        {
          "seededFrom": ["%s"],
          "callees": {}, "callsites": {}, "methodLines": {}
        }
        """
            .formatted(ORDER_SERVICE_SIG));

    ByteArrayOutputStream captured = new ByteArrayOutputStream();
    PrintStream originalErr = System.err;
    int exit;
    try {
      System.setErr(new PrintStream(captured));
      exit =
          runCfgIndexRooted(
              seeded, outputDir.resolve("out.json"), CONTROLLER_CLASS, CONTROLLER_METHOD);
    } finally {
      System.setErr(originalErr);
    }
    String stderr = captured.toString();

    assertNotEquals(0, exit, "cfg-index must refuse a query the seeded graph cannot answer");
    assertTrue(stderr.contains("root-seeded"), stderr);
    assertTrue(stderr.contains("processOrder"), "must name the graph's seed root: " + stderr);
    assertTrue(stderr.contains("buildcg"), "must say how to fix it: " + stderr);
  }

  @Test
  void cfgIndexAcceptsASeededGraphForItsOwnRoot() throws Exception {
    // Same seed root as the query root: allowed. (Empty maps => empty index, but NO throw.)
    Path seeded = outputDir.resolve("seeded-own.json");
    Files.writeString(
        seeded,
        """
        {
          "seededFrom": ["%s"],
          "callees": {}, "callsites": {}, "methodLines": {}
        }
        """
            .formatted(ORDER_SERVICE_SIG));
    assertEquals(
        0,
        runCfgIndexRooted(
            seeded, outputDir.resolve("own.json"), "com.example.app.OrderService", "processOrder"));
  }

  @Test
  void cfgIndexAcceptsAWholeProgramGraphForAnyRoot() throws Exception {
    // No seededFrom => whole-program => any root is fair game. Guards must not break today's use.
    assertEquals(
        0,
        runCfgIndexRooted(
            resolveCallGraph(),
            outputDir.resolve("whole.json"),
            CONTROLLER_CLASS,
            CONTROLLER_METHOD));
  }

  /**
   * A whole-program query (no {@code --from}) is UNANSWERABLE by a root-seeded graph: there is no
   * single root whose membership in {@code seededFrom} would make "every method" a sound question.
   * Before this guard, {@code runWholeProgram} indexed every method from bytecode but took call
   * edges from the rooted graph -- a full-size, whole-program-shaped index with the call edges for
   * everything outside the seed root's reach silently deleted.
   */
  @Test
  void wholeProgramCfgIndexRefusesARootSeededGraph() throws Exception {
    Path rootedCg = outputDir.resolve("rooted-for-whole.json");
    int buildExit =
        new CommandLine(new CLI())
            .execute(
                "--prefix",
                "com.example.app",
                fixtureClasses().toString(),
                "buildcg",
                "--from",
                CONTROLLER_CLASS,
                "--from-method",
                CONTROLLER_METHOD,
                "--output",
                rootedCg.toString());
    assertEquals(0, buildExit, "buildcg --from must succeed before this test can run");

    ByteArrayOutputStream captured = new ByteArrayOutputStream();
    PrintStream originalErr = System.err;
    int exit;
    try {
      System.setErr(new PrintStream(captured));
      exit = runCfgIndex(rootedCg, outputDir.resolve("should-not-exist.json"));
    } finally {
      System.setErr(originalErr);
    }
    String stderr = captured.toString();

    assertNotEquals(0, exit, "whole-program cfg-index (no --from) must refuse a root-seeded graph");
    assertTrue(stderr.contains("root-seeded"), stderr);
    assertTrue(stderr.contains("whole-program"), "must say what it cannot do: " + stderr);
  }
}
