package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.nio.file.Paths;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

class StatementIdIndexTest {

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
  void assignsDeterministicGlobalIdsAcrossRepeatedBuilds() {
    StatementIdIndex first = StatementIdIndex.create(processOrderMethod);
    StatementIdIndex second = StatementIdIndex.create(processOrderMethod);

    assertEquals(first.globalIds(), second.globalIds());
  }

  @Test
  void usesCompoundMethodSignaturePlusOrdinalFormat() {
    StatementIdIndex index = StatementIdIndex.create(processOrderMethod);

    String methodSignature = processOrderMethod.getSignature().toString();
    int expectedOrdinal = 0;
    for (Map.Entry<Stmt, String> entry : index.globalIds().entrySet()) {
      assertEquals(methodSignature + "#s" + expectedOrdinal, entry.getValue());
      expectedOrdinal++;
    }
    assertTrue(expectedOrdinal > 0, "fixture method should contain statements");
  }
}
