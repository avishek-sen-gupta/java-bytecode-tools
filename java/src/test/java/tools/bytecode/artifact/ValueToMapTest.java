package tools.bytecode.artifact;

import static org.junit.jupiter.api.Assertions.*;

import java.util.Map;
import org.junit.jupiter.api.Test;
import sootup.core.jimple.basic.Local;
import sootup.core.jimple.common.constant.*;
import sootup.core.jimple.common.expr.JAddExpr;
import sootup.core.jimple.common.expr.JCastExpr;
import sootup.core.jimple.common.expr.JLengthExpr;
import sootup.core.jimple.common.expr.JNegExpr;
import sootup.core.jimple.common.ref.JParameterRef;
import sootup.core.types.PrimitiveType;

class ValueToMapTest {

  @Test
  void localConvertsToMapWithKindNameType() {
    Local local = new Local("r0", PrimitiveType.IntType.getInstance());
    Map<String, Object> result = ValueToMap.convert(local);

    assertEquals("local", result.get("kind"));
    assertEquals("r0", result.get("name"));
    assertEquals("int", result.get("type"));
  }

  @Test
  void intConstantConvertsToMapWithValue() {
    IntConstant c = IntConstant.getInstance(42);
    Map<String, Object> result = ValueToMap.convert(c);

    assertEquals("int_constant", result.get("kind"));
    assertEquals(42, result.get("value"));
  }

  @Test
  void longConstantConvertsToMapWithValue() {
    LongConstant c = LongConstant.getInstance(123L);
    Map<String, Object> result = ValueToMap.convert(c);

    assertEquals("long_constant", result.get("kind"));
    assertEquals(123L, result.get("value"));
  }

  @Test
  void floatConstantConvertsToMapWithValue() {
    FloatConstant c = FloatConstant.getInstance(1.5f);
    Map<String, Object> result = ValueToMap.convert(c);

    assertEquals("float_constant", result.get("kind"));
    assertEquals(1.5f, result.get("value"));
  }

  @Test
  void doubleConstantConvertsToMapWithValue() {
    DoubleConstant c = DoubleConstant.getInstance(2.5);
    Map<String, Object> result = ValueToMap.convert(c);

    assertEquals("double_constant", result.get("kind"));
    assertEquals(2.5, result.get("value"));
  }

  @Test
  void booleanConstantConvertsToMapWithValue() {
    Map<String, Object> t = ValueToMap.convert(BooleanConstant.getInstance(true));
    Map<String, Object> f = ValueToMap.convert(BooleanConstant.getInstance(false));

    assertEquals("boolean_constant", t.get("kind"));
    assertEquals(true, t.get("value"));
    assertEquals(false, f.get("value"));
  }

  @Test
  void stringConstantConvertsToMapWithValue() {
    StringConstant c = new StringConstant("hello", null);
    Map<String, Object> result = ValueToMap.convert(c);

    assertEquals("string_constant", result.get("kind"));
    assertEquals("hello", result.get("value"));
  }

  @Test
  void nullConstantConvertsToMapWithoutValue() {
    Map<String, Object> result = ValueToMap.convert(NullConstant.getInstance());

    assertEquals("null_constant", result.get("kind"));
    assertFalse(result.containsKey("value"));
  }

  @Test
  void parameterRefConvertsToMapWithIndexAndType() {
    JParameterRef ref = new JParameterRef(PrimitiveType.IntType.getInstance(), 0);
    Map<String, Object> result = ValueToMap.convert(ref);

    assertEquals("parameter_ref", result.get("kind"));
    assertEquals(0, result.get("index"));
    assertEquals("int", result.get("type"));
  }

  @Test
  void binaryExprConvertsWithNestedOperands() {
    Local left = new Local("r0", PrimitiveType.IntType.getInstance());
    IntConstant right = IntConstant.getInstance(5);
    JAddExpr expr = new JAddExpr(left, right);
    Map<String, Object> result = ValueToMap.convert(expr);

    assertEquals("add_expr", result.get("kind"));
    assertInstanceOf(Map.class, result.get("op1"));
    assertInstanceOf(Map.class, result.get("op2"));

    @SuppressWarnings("unchecked")
    Map<String, Object> op1 = (Map<String, Object>) result.get("op1");
    assertEquals("local", op1.get("kind"));

    @SuppressWarnings("unchecked")
    Map<String, Object> op2 = (Map<String, Object>) result.get("op2");
    assertEquals("int_constant", op2.get("kind"));
  }

  @Test
  void negExprConvertsWithNestedOperand() {
    Local op = new Local("r0", PrimitiveType.IntType.getInstance());
    JNegExpr expr = new JNegExpr(op);
    Map<String, Object> result = ValueToMap.convert(expr);

    assertEquals("neg_expr", result.get("kind"));
    assertInstanceOf(Map.class, result.get("op"));
  }

  @Test
  void castExprConvertsWithCastType() {
    Local op = new Local("r0", PrimitiveType.IntType.getInstance());
    JCastExpr expr = new JCastExpr(op, PrimitiveType.LongType.getInstance());
    Map<String, Object> result = ValueToMap.convert(expr);

    assertEquals("cast_expr", result.get("kind"));
    assertEquals("long", result.get("cast_type"));
    assertInstanceOf(Map.class, result.get("op"));
  }

  @Test
  void lengthExprConvertsWithOp() {
    Local op = new Local("arr", PrimitiveType.IntType.getInstance());
    JLengthExpr expr = new JLengthExpr(op);
    Map<String, Object> result = ValueToMap.convert(expr);

    assertEquals("length_expr", result.get("kind"));
    assertInstanceOf(Map.class, result.get("op"));
  }

  @Test
  void nullValueReturnsNull() {
    assertNull(ValueToMap.convert(null));
  }
}
