package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

class XtraceStmtAstSidecarBuilderTest {

  private static SootMethod processOrderMethod;

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    JavaView view = new JavaView(List.of(new JavaClassPathAnalysisInputLocation(cp)));
    ClassType type = view.getIdentifierFactory().getClassType("com.example.app.OrderService");
    JavaSootClass cls = view.getClass(type).orElseThrow();
    processOrderMethod =
        cls.getMethods().stream()
            .filter(m -> m.getName().equals("processOrder") && m.hasBody())
            .findFirst()
            .orElseThrow();
  }

  @Test
  @SuppressWarnings("unchecked")
  void sidecarContainsEntriesForEveryIndexedStmt() {
    StatementIdIndex ids = StatementIdIndex.create(processOrderMethod);

    Map<String, Object> result =
        new XtraceStmtAstSidecarBuilder(new StmtAnalyzer()).build(List.of(processOrderMethod));

    for (String stmtId : ids.globalIds().values()) {
      assertTrue(result.containsKey(stmtId), "missing stmt entry for " + stmtId);
    }
  }

  @Test
  @SuppressWarnings("unchecked")
  void sidecarPreservesDirectJacksonStmtStructure() {
    Map<String, Object> result =
        new XtraceStmtAstSidecarBuilder(new StmtAnalyzer()).build(List.of(processOrderMethod));

    boolean sawFieldRef = false;
    boolean sawCondition = false;
    for (Object entryObj : result.values()) {
      Map<String, Object> entry = (Map<String, Object>) entryObj;
      Map<String, Object> ast = (Map<String, Object>) entry.get("ast");
      Map<String, String> sourceNames = (Map<String, String>) entry.get("sourceNames");
      assertNotNull(sourceNames, "sourceNames should always be present");
      assertNotNull(entry.get("jimple"));

      if ("JAssignStmt".equals(entry.get("stmtKind"))) {
        Map<String, Object> rightOp = (Map<String, Object>) ast.get("rightOp");
        if (rightOp != null && rightOp.containsKey("fieldSignature")) {
          sawFieldRef = true;
          Map<String, Object> fieldSignature = (Map<String, Object>) rightOp.get("fieldSignature");
          assertEquals("repo", fieldSignature.get("name"));
          assertEquals("this", ((Map<String, Object>) rightOp.get("base")).get("name"));
        }
      }
      if ("JIfStmt".equals(entry.get("stmtKind"))) {
        Map<String, Object> condition = (Map<String, Object>) ast.get("condition");
        sawCondition = true;
        assertNotNull(condition);
        assertEquals(" != ", condition.get("symbol"));
        assertTrue(sourceNames.containsKey("order"), "condition source names should include order");
      }
    }

    assertTrue(sawFieldRef, "fixture method should include an instance field dereference");
    assertTrue(sawCondition, "fixture method should include a branch condition");
  }
}
