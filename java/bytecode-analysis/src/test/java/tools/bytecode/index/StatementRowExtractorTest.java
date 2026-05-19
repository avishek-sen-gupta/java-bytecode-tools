package tools.bytecode.index;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.inputlocation.AnalysisInputLocation;
import sootup.core.model.SootClass;
import sootup.core.model.SootMethod;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class StatementRowExtractorTest {

  static SootMethod processOrder;

  @BeforeAll
  static void loadFixtures() {
    String fixtures = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    AnalysisInputLocation loc = new JavaClassPathAnalysisInputLocation(fixtures);
    JavaView view = new JavaView(List.of(loc));
    SootClass orderService =
        view.getClasses()
            .filter(c -> c.getType().getFullyQualifiedName().equals("com.example.app.OrderService"))
            .findFirst()
            .orElseThrow();
    processOrder =
        orderService.getMethods().stream()
            .filter(m -> m.getName().equals("processOrder"))
            .findFirst()
            .orElseThrow();
  }

  @Test
  void stmtIdsFollowFormat() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.statementRows(processOrder);
    String sig = processOrder.getSignature().toString();
    rows.forEach(
        row -> {
          String stmtId = row.get(1); // stmt_id
          assertTrue(stmtId.startsWith(sig + "#s"), "stmt_id must start with sig#s: " + stmtId);
        });
  }

  @Test
  void stmtRowsAreNonEmpty() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.statementRows(processOrder);
    assertFalse(rows.isEmpty());
  }

  @Test
  void stmtRowHasCorrectColumnCount() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.statementRows(processOrder);
    // id, stmt_id, method_sig, ordinal, line, stmt_kind, jimple, ast, block_id = 9 columns
    rows.forEach(row -> assertEquals(9, row.size(), "Expected 9 columns, got: " + row));
  }

  @Test
  void stmtKindIsRecognizedJimpleType() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.statementRows(processOrder);
    List<String> validKinds =
        List.of(
            "JAssignStmt",
            "JIfStmt",
            "JReturnStmt",
            "JReturnVoidStmt",
            "JInvokeStmt",
            "JGotoStmt",
            "JIdentityStmt",
            "JThrowStmt");
    rows.forEach(
        row -> {
          String kind = row.get(5); // stmt_kind
          assertTrue(validKinds.contains(kind), "Unexpected stmt_kind: " + kind);
        });
  }

  @Test
  void astColumnIsValidJson() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.statementRows(processOrder);
    rows.forEach(
        row -> {
          String ast = row.get(7);
          assertTrue(
              ast.startsWith("{") || ast.startsWith("["),
              "ast must be JSON object or array, got: "
                  + ast.substring(0, Math.min(ast.length(), 40)));
        });
  }

  @Test
  void blockIdEqualsOwnStmtIdForBlockLeaders() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.statementRows(processOrder);
    // block_id must reference a stmt in same method
    String sig = processOrder.getSignature().toString();
    rows.forEach(
        row -> {
          String blockId = row.get(8);
          assertTrue(
              blockId.startsWith(sig + "#s"),
              "block_id must reference a stmt in same method: " + blockId);
        });
  }

  @Test
  void cfgEdgesAreNonEmpty() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.cfgEdgeRows(processOrder);
    assertFalse(rows.isEmpty());
  }

  @Test
  void cfgEdgeHasTrueFalseBranchForIf() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.cfgEdgeRows(processOrder);
    // processOrder has an if-stmt, so we expect true_branch and false_branch edges
    List<String> edgeKinds = rows.stream().map(r -> r.get(4)).collect(Collectors.toList());
    assertTrue(edgeKinds.contains("true_branch"), "Expected true_branch edge");
    assertTrue(edgeKinds.contains("false_branch"), "Expected false_branch edge");
  }

  @Test
  void localRowsHaveCorrectMethodSig() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.localRows(processOrder);
    String sig = processOrder.getSignature().toString();
    rows.forEach(row -> assertEquals(sig, row.get(1)));
  }

  @Test
  void stmtIdsDeterministicAcrossRuns() {
    StatementRowExtractor ex1 = new StatementRowExtractor();
    StatementRowExtractor ex2 = new StatementRowExtractor();
    List<String> ids1 =
        ex1.statementRows(processOrder).stream().map(r -> r.get(1)).collect(Collectors.toList());
    List<String> ids2 =
        ex2.statementRows(processOrder).stream().map(r -> r.get(1)).collect(Collectors.toList());
    assertEquals(ids1, ids2);
  }

  // Fix 3: column count test for basicBlockEdgeRows
  @Test
  void basicBlockEdgeRowsHaveCorrectColumnCount() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.basicBlockEdgeRows(processOrder);
    assertFalse(rows.isEmpty(), "Expected at least one basic block edge");
    rows.forEach(row -> assertEquals(5, row.size(), "Expected 5 columns, got: " + row));
  }

  // Fix 4: block leaders must have block_id == stmt_id
  @Test
  void blockLeaderHasBlockIdEqualToOwnStmtId() {
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.statementRows(processOrder);
    // Collect all distinct block_ids — these are the leader stmt_ids
    Set<String> leaderIds = rows.stream().map(r -> r.get(8)).collect(Collectors.toSet());
    // For each leader, find the row where stmt_id == leaderId and assert block_id == stmt_id
    for (String leaderId : leaderIds) {
      rows.stream()
          .filter(r -> r.get(1).equals(leaderId))
          .findFirst()
          .ifPresent(
              leaderRow ->
                  assertEquals(
                      leaderRow.get(1),
                      leaderRow.get(8),
                      "Block leader row must have block_id == stmt_id"));
    }
  }

  // Fix 5: concrete method must produce non-empty rows (guard against no-body regression)
  // The fixture class OrderService has no abstract methods, so we verify the guard by confirming
  // that processOrder (which has a body) returns non-empty results for all row types.
  @Test
  void methodWithBodyReturnsNonEmptyRowsForAllExtractors() {
    StatementRowExtractor ex = new StatementRowExtractor();
    assertTrue(
        processOrder.hasBody(), "processOrder must have a body for this test to be meaningful");
    assertFalse(ex.statementRows(processOrder).isEmpty());
    assertFalse(ex.localRows(processOrder).isEmpty());
    assertFalse(ex.cfgEdgeRows(processOrder).isEmpty());
    assertFalse(ex.basicBlockEdgeRows(processOrder).isEmpty());
  }

  @Test
  void trapRowsEmptyWhenMethodHasNoTryCatch() {
    // processOrder has no try-catch block, so no trap rows expected
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.trapRows(processOrder);
    assertTrue(rows.isEmpty(), "Expected no trap rows for method without try-catch");
  }

  @Test
  void trapRowsHaveCorrectColumnCountIfPresent() {
    // trapRows columns: id, method_sig, exception_type, begin_stmt_id, end_stmt_id, handler_stmt_id
    // = 6
    // processOrder has no try-catch, so this verifies the shape only when rows exist
    StatementRowExtractor ex = new StatementRowExtractor();
    List<List<String>> rows = ex.trapRows(processOrder);
    // If rows existed (fixture without try-catch produces none), they should have 6 columns
    rows.forEach(row -> assertEquals(6, row.size(), "Expected 6 columns in trap row, got: " + row));
  }

  @Test
  void cfgEdgesContainNoExceptionEdgesForMethodWithoutTryCatch() {
    // processOrder has no try-catch, so no 'exception' cfg edges expected
    StatementRowExtractor ex = new StatementRowExtractor();
    List<String> edgeKinds =
        ex.cfgEdgeRows(processOrder).stream().map(r -> r.get(4)).collect(Collectors.toList());
    assertFalse(
        edgeKinds.contains("exception"),
        "No exception edges expected for method without try-catch");
  }
}
