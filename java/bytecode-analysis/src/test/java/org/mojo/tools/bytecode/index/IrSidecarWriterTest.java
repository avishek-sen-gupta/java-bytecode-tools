package org.mojo.tools.bytecode.index;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

class IrSidecarWriterTest {
  @Test
  void writesFullMethodIrKeyedByStmtId(@TempDir Path dir) throws Exception {
    JavaView view =
        new JavaView(
            List.of(new JavaClassPathAnalysisInputLocation("../../test-fixtures/classes")));
    ClassType t = view.getIdentifierFactory().getClassType("com.example.app.OrderService");
    SootMethod m =
        view.getClass(t).orElseThrow().getMethods().stream()
            .filter(x -> x.getName().equals("processOrder") && x.hasBody())
            .findFirst()
            .orElseThrow();
    Path out = dir.resolve("ir.json");
    new IrSidecarWriter().write(List.of(m), out);
    JsonNode root = new ObjectMapper().readTree(out.toFile());
    assertTrue(root.size() > 0, "sidecar must have entries");
    JsonNode first = root.elements().next();
    for (String field :
        List.of("stmtKind", "jimple", "ast", "sourceNames", "methodSignature", "line")) {
      assertTrue(first.has(field), "entry must carry " + field);
    }
    assertTrue(first.get("ast").isObject() || first.get("ast").isNull(), "ast must be an object");
    assertEquals(m.getSignature().toString(), first.get("methodSignature").asText());
  }
}
