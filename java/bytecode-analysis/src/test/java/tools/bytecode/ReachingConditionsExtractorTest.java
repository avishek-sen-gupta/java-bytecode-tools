package tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class ReachingConditionsExtractorTest {

  private static ReachingConditionsExtractor extractor;
  private static MethodResolver resolver;
  private static StmtAnalyzer stmtAnalyzer;
  private static final String FIXTURE = "com.example.app.ReachingConditionsFixture";

  @BeforeAll
  static void setUp() {
    String cp = Paths.get("../../test-fixtures/classes").toAbsolutePath().toString();
    JavaView view = new JavaView(List.of(new JavaClassPathAnalysisInputLocation(cp)));
    stmtAnalyzer = new StmtAnalyzer();
    resolver = new MethodResolver(view, stmtAnalyzer);
    extractor = new ReachingConditionsExtractor(view, resolver, stmtAnalyzer);
  }

  @Test
  void linearMethod_returnsOnePath() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "fieldAccess", maxLineOf("fieldAccess"));
    assertEquals(1, result.size());
  }

  @Test
  void linearMethod_emptyConditions() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "fieldAccess", maxLineOf("fieldAccess"));
    @SuppressWarnings("unchecked")
    List<?> conditions = (List<?>) result.get(0).get("conditions");
    // fieldAccess has no branches, so no explicit conditions
    assertTrue(
        conditions.stream().noneMatch(c -> "explicit".equals(((Map<?, ?>) c).get("type"))),
        "linear method should have no explicit branch conditions");
  }

  @Test
  void linearMethod_pathIndexIsZero() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "fieldAccess", maxLineOf("fieldAccess"));
    assertEquals(0, result.get(0).get("path_index"));
  }

  @Test
  void diamondMethod_twoPaths() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "branchThenSink", maxLineOf("branchThenSink"));
    assertEquals(2, result.size());
  }

  @Test
  void diamondMethod_pathIndicesAreSequential() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "branchThenSink", maxLineOf("branchThenSink"));
    assertEquals(0, result.get(0).get("path_index"));
    assertEquals(1, result.get(1).get("path_index"));
  }

  @Test
  void diamondMethod_eachPathHasOneExplicitCondition() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "branchThenSink", maxLineOf("branchThenSink"));
    for (Map<String, Object> path : result) {
      @SuppressWarnings("unchecked")
      List<Map<String, Object>> conditions = (List<Map<String, Object>>) path.get("conditions");
      long explicitCount =
          conditions.stream().filter(c -> "explicit".equals(c.get("type"))).count();
      assertEquals(
          1, explicitCount, "each diamond path should have exactly one explicit condition");
    }
  }

  @Test
  void diamondMethod_hasOppositePolarity() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "branchThenSink", maxLineOf("branchThenSink"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> conds0 = (List<Map<String, Object>>) result.get(0).get("conditions");
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> conds1 = (List<Map<String, Object>>) result.get(1).get("conditions");
    String polarity0 =
        conds0.stream()
            .filter(c -> "explicit".equals(c.get("type")))
            .map(c -> (String) c.get("polarity"))
            .findFirst()
            .orElseThrow();
    String polarity1 =
        conds1.stream()
            .filter(c -> "explicit".equals(c.get("type")))
            .map(c -> (String) c.get("polarity"))
            .findFirst()
            .orElseThrow();
    assertNotEquals(polarity0, polarity1, "two diamond paths must have opposite branch polarities");
    assertTrue(
        (polarity0.equals("true") && polarity1.equals("false"))
            || (polarity0.equals("false") && polarity1.equals("true")));
  }

  @Test
  void diamondMethod_conditionHasJimpleAndSourceFields() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "branchThenSink", maxLineOf("branchThenSink"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> conditions =
        (List<Map<String, Object>>) result.get(0).get("conditions");
    Map<String, Object> cond =
        conditions.stream().filter(c -> "explicit".equals(c.get("type"))).findFirst().orElseThrow();
    assertTrue(cond.containsKey("jimple"), "explicit condition must have jimple field");
    assertTrue(cond.containsKey("source"), "explicit condition must have source field");
  }

  @Test
  void fieldAccess_implicitNullCondition() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "fieldAccess", maxLineOf("fieldAccess"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> conditions =
        (List<Map<String, Object>>) result.get(0).get("conditions");
    assertFalse(conditions.isEmpty(), "fieldAccess should produce at least one condition");
    assertTrue(
        conditions.stream().anyMatch(c -> "implicit_null".equals(c.get("type"))),
        "expected an implicit_null condition from field dereference");
  }

  @Test
  void implicitNullCondition_hasNotNullPolarity() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "fieldAccess", maxLineOf("fieldAccess"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> conditions =
        (List<Map<String, Object>>) result.get(0).get("conditions");
    conditions.stream()
        .filter(c -> "implicit_null".equals(c.get("type")))
        .forEach(c -> assertEquals("not_null", c.get("polarity")));
  }

  @Test
  void implicitNullCondition_hasJimpleAndSourceFields() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "fieldAccess", maxLineOf("fieldAccess"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> conditions =
        (List<Map<String, Object>>) result.get(0).get("conditions");
    Map<String, Object> cond =
        conditions.stream()
            .filter(c -> "implicit_null".equals(c.get("type")))
            .findFirst()
            .orElseThrow();
    assertTrue(cond.containsKey("jimple"), "implicit_null condition must have jimple field");
    assertTrue(cond.containsKey("source"), "implicit_null condition must have source field");
  }

  @Test
  void explicitCondition_hasClassAndLineFields() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "branchThenSink", maxLineOf("branchThenSink"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> conditions =
        (List<Map<String, Object>>) result.get(0).get("conditions");
    Map<String, Object> cond =
        conditions.stream().filter(c -> "explicit".equals(c.get("type"))).findFirst().orElseThrow();
    assertEquals(FIXTURE, cond.get("class"), "explicit condition must carry class name");
    assertTrue(
        cond.get("line") instanceof Integer && (int) cond.get("line") > 0,
        "explicit condition must carry positive line number");
  }

  @Test
  void implicitNullCondition_hasClassAndLineFields() {
    List<Map<String, Object>> result =
        extractor.extract(FIXTURE, "fieldAccess", maxLineOf("fieldAccess"));
    @SuppressWarnings("unchecked")
    List<Map<String, Object>> conditions =
        (List<Map<String, Object>>) result.get(0).get("conditions");
    Map<String, Object> cond =
        conditions.stream()
            .filter(c -> "implicit_null".equals(c.get("type")))
            .findFirst()
            .orElseThrow();
    assertEquals(FIXTURE, cond.get("class"), "implicit_null condition must carry class name");
    assertTrue(
        cond.get("line") instanceof Integer && (int) cond.get("line") > 0,
        "implicit_null condition must carry positive line number");
  }

  private int maxLineOf(String methodName) {
    return resolver.resolveByName(FIXTURE, methodName).getBody().getStmtGraph().getNodes().stream()
        .mapToInt(stmtAnalyzer::stmtLine)
        .filter(l -> l > 0)
        .max()
        .orElseThrow();
  }
}
