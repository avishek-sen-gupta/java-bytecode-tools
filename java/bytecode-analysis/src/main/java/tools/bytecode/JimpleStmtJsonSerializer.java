package tools.bytecode;

import com.fasterxml.jackson.annotation.JsonIgnoreProperties;
import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import com.fasterxml.jackson.datatype.jdk8.Jdk8Module;
import java.util.LinkedHashMap;
import java.util.Map;
import sootup.core.jimple.basic.Local;
import sootup.core.jimple.basic.Value;
import sootup.core.jimple.common.expr.AbstractBinopExpr;
import sootup.core.jimple.common.stmt.Stmt;

/** Jackson-backed serializer for individual Jimple statements. */
public final class JimpleStmtJsonSerializer {

  private static final TypeReference<Map<String, Object>> MAP_TYPE = new TypeReference<>() {};

  private final ObjectMapper mapper;

  public JimpleStmtJsonSerializer() {
    mapper =
        new ObjectMapper()
            .enable(SerializationFeature.INDENT_OUTPUT)
            .disable(SerializationFeature.FAIL_ON_EMPTY_BEANS);
    mapper.registerModule(new Jdk8Module());
    mapper.addMixIn(Value.class, ValueMixin.class);
    mapper.addMixIn(Stmt.class, StmtMixin.class);
    mapper.addMixIn(Local.class, LocalMixin.class);
    mapper.addMixIn(AbstractBinopExpr.class, AbstractBinopExprMixin.class);
  }

  public Map<String, Object> serialize(Stmt stmt) {
    return mapper.convertValue(stmt, MAP_TYPE);
  }

  Map<String, String> collectSourceNames(Map<String, Object> ast) {
    Map<String, String> names = new LinkedHashMap<>();
    collect(ast, names);
    return names;
  }

  @SuppressWarnings("unchecked")
  private void collect(Object node, Map<String, String> names) {
    if (node instanceof Map<?, ?> rawMap) {
      Map<String, Object> map = (Map<String, Object>) rawMap;
      if (looksLikeSerializedLocal(map)) {
        String name = (String) map.get("name");
        if (isPlausibleSourceLocal(name)) {
          names.put(name, name);
        }
      }
      for (Object value : map.values()) {
        collect(value, names);
      }
      return;
    }
    if (node instanceof Iterable<?> values) {
      for (Object value : values) {
        collect(value, names);
      }
    }
  }

  private boolean looksLikeSerializedLocal(Map<String, Object> map) {
    return map.containsKey("name") && map.containsKey("type") && map.containsKey("annotations");
  }

  private boolean isPlausibleSourceLocal(String name) {
    if (name == null || name.isBlank() || name.startsWith("$")) return false;
    if (!Character.isJavaIdentifierStart(name.charAt(0))) return false;
    for (int i = 1; i < name.length(); i++) {
      if (!Character.isJavaIdentifierPart(name.charAt(i))) return false;
    }
    return !name.matches("[a-z]\\d+");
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
