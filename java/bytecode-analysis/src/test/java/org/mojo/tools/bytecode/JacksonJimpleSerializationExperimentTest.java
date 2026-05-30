package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.databind.JsonMappingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.datatype.jdk8.Jdk8Module;
import java.nio.file.Paths;
import java.util.List;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import sootup.core.jimple.basic.Local;
import sootup.core.jimple.basic.Value;
import sootup.core.jimple.common.expr.AbstractBinopExpr;
import sootup.core.jimple.common.stmt.JAssignStmt;
import sootup.core.jimple.common.stmt.JIfStmt;
import sootup.core.jimple.common.stmt.Stmt;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

class JacksonJimpleSerializationExperimentTest {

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
  void serializesRealAssignAndIfStatementsWithDefaultJackson() throws Exception {
    ObjectMapper mapper = configuredMapper();

    Stmt assignStmt =
        processOrderMethod.getBody().getStmts().stream()
            .filter(JAssignStmt.class::isInstance)
            .findFirst()
            .orElseThrow();
    Stmt ifStmt =
        processOrderMethod.getBody().getStmts().stream()
            .filter(JIfStmt.class::isInstance)
            .findFirst()
            .orElseThrow();

    String assignJson = mapper.writeValueAsString(assignStmt);
    String ifJson = mapper.writeValueAsString(ifStmt);

    System.out.println("=== ASSIGN STMT JSON ===");
    System.out.println(assignJson);
    System.out.println("=== IF STMT JSON ===");
    System.out.println(ifJson);

    // JAssignStmt serializes its left and right operands
    assertTrue(
        assignJson.contains("leftOp") || assignJson.contains("rightOp"),
        "assign JSON must contain assignment operands (leftOp / rightOp)");
    // JIfStmt serializes its condition expression
    assertTrue(
        ifJson.contains("condition"), "if JSON must contain the branch condition expression");
  }

  @Test
  void serializingWholeMethodBodyPullsInCyclicCfgGraph() {
    var body = processOrderMethod.getBody();
    // Verify the method has branch points (if-stmts) — these create shared merge nodes
    // in the CFG object graph (diamond pattern), causing Jackson to recurse through
    // successors/predecessors cyclically until it hits the nesting depth limit.
    boolean hasBranch = body.getStmtGraph().getNodes().stream().anyMatch(JIfStmt.class::isInstance);
    assertTrue(
        hasBranch, "processOrder must contain if-statements to create a cyclic CFG object graph");

    ObjectMapper mapper = configuredMapper();
    JsonMappingException error =
        assertThrows(JsonMappingException.class, () -> mapper.writeValueAsString(body));
    assertTrue(error.getMessage().contains("Document nesting depth"));
  }

  private static ObjectMapper configuredMapper() {
    ObjectMapper mapper =
        new ObjectMapper()
            .enable(SerializationFeature.INDENT_OUTPUT)
            .disable(SerializationFeature.FAIL_ON_EMPTY_BEANS);
    mapper.registerModule(new Jdk8Module());
    mapper.addMixIn(Value.class, ValueMixin.class);
    mapper.addMixIn(Stmt.class, StmtMixin.class);
    mapper.addMixIn(Local.class, LocalMixin.class);
    mapper.addMixIn(AbstractBinopExpr.class, AbstractBinopExprMixin.class);
    return mapper;
  }

  @JsonIgnoreProperties({"uses", "defs", "defsForLocalUse", "stmtsUsingOrDefiningthisLocal"})
  private abstract static class LocalMixin {}

  @JsonIgnoreProperties({"uses"})
  private abstract static class AbstractBinopExprMixin {}

  @JsonIgnoreProperties({"uses"})
  private abstract static class ValueMixin {}

  @JsonIgnoreProperties({
    "uses",
    "usesAndDefs",
    "def",
    "arrayRef",
    "fieldRef",
    "positionInfo",
    "invokableStmt",
    "expectedSuccessorCount"
  })
  private abstract static class StmtMixin {}
}
