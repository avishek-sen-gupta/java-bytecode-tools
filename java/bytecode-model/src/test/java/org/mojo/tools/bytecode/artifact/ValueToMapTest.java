package org.mojo.tools.bytecode.artifact;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;
import sootup.core.jimple.basic.Local;
import sootup.core.jimple.common.constant.*;
import sootup.core.jimple.common.expr.JAddExpr;
import sootup.core.jimple.common.expr.JCastExpr;
import sootup.core.jimple.common.expr.JLengthExpr;
import sootup.core.jimple.common.expr.JNegExpr;
import sootup.core.jimple.common.expr.JVirtualInvokeExpr;
import sootup.core.jimple.common.ref.JCaughtExceptionRef;
import sootup.core.jimple.common.ref.JInstanceFieldRef;
import sootup.core.jimple.common.ref.JParameterRef;
import sootup.core.jimple.common.ref.JStaticFieldRef;
import sootup.core.jimple.common.ref.JThisRef;
import sootup.core.signatures.FieldSignature;
import sootup.core.signatures.MethodSignature;
import sootup.core.signatures.PackageName;
import sootup.core.types.ClassType;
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

  @Test
  void caughtExceptionRefConvertsToMapWithType() {
    JCaughtExceptionRef ref = new JCaughtExceptionRef(PrimitiveType.IntType.getInstance());
    Map<String, Object> result = ValueToMap.convert(ref);

    assertEquals("caught_exception_ref", result.get("kind"));
    assertEquals("int", result.get("type"));
  }

  @Test
  void thisRefConvertsToMapWithType() {
    ClassType fooType =
        new ClassType() {
          @Override
          public String getFullyQualifiedName() {
            return "com.example.Foo";
          }

          @Override
          public String getClassName() {
            return "Foo";
          }

          @Override
          public PackageName getPackageName() {
            return new PackageName("com.example");
          }
        };
    JThisRef ref = new JThisRef(fooType);
    Map<String, Object> result = ValueToMap.convert(ref);

    assertEquals("this_ref", result.get("kind"));
    assertEquals("com.example.Foo", result.get("type"));
  }

  @Test
  void virtualInvokeExprIncludesBaseAndMethod() {
    ClassType fooType =
        new ClassType() {
          @Override
          public String getFullyQualifiedName() {
            return "com.example.Foo";
          }

          @Override
          public String getClassName() {
            return "Foo";
          }

          @Override
          public PackageName getPackageName() {
            return new PackageName("com.example");
          }
        };
    Local base = new Local("r0", fooType);
    MethodSignature sig =
        new MethodSignature(fooType, "doWork", List.of(), PrimitiveType.IntType.getInstance());
    JVirtualInvokeExpr expr = new JVirtualInvokeExpr(base, sig, List.of());
    Map<String, Object> result = ValueToMap.convert(expr);

    assertEquals("virtual_invoke_expr", result.get("kind"));
    assertEquals("<com.example.Foo: int doWork()>", result.get("method"));

    @SuppressWarnings("unchecked")
    Map<String, Object> baseMap = (Map<String, Object>) result.get("base");
    assertNotNull(baseMap, "instance invoke must include base");
    assertEquals("local", baseMap.get("kind"));
    assertEquals("r0", baseMap.get("name"));
  }

  @Test
  void instanceFieldRefIncludesBaseAndFieldMetadata() {
    ClassType fooType = fooType();
    Local base = new Local("r0", fooType);
    FieldSignature field =
        new FieldSignature(fooType, "count", PrimitiveType.IntType.getInstance());
    JInstanceFieldRef ref = new JInstanceFieldRef(base, field);

    Map<String, Object> result = ValueToMap.convert(ref);

    assertEquals("instance_field_ref", result.get("kind"));
    assertEquals("<com.example.Foo: int count>", result.get("field"));
    assertEquals("count", result.get("field_name"));
    assertEquals("int", result.get("field_type"));
    assertEquals("com.example.Foo", result.get("declaring_class"));

    @SuppressWarnings("unchecked")
    Map<String, Object> baseMap = (Map<String, Object>) result.get("base");
    assertEquals("local", baseMap.get("kind"));
    assertEquals("r0", baseMap.get("name"));
  }

  @Test
  void staticFieldRefIncludesFieldMetadata() {
    ClassType fooType = fooType();
    FieldSignature field =
        new FieldSignature(fooType, "count", PrimitiveType.IntType.getInstance());
    JStaticFieldRef ref = new JStaticFieldRef(field);

    Map<String, Object> result = ValueToMap.convert(ref);

    assertEquals("static_field_ref", result.get("kind"));
    assertEquals("<com.example.Foo: int count>", result.get("field"));
    assertEquals("count", result.get("field_name"));
    assertEquals("int", result.get("field_type"));
    assertEquals("com.example.Foo", result.get("declaring_class"));
    assertFalse(result.containsKey("base"));
  }

  private static ClassType fooType() {
    return new ClassType() {
      @Override
      public String getFullyQualifiedName() {
        return "com.example.Foo";
      }

      @Override
      public String getClassName() {
        return "Foo";
      }

      @Override
      public PackageName getPackageName() {
        return new PackageName("com.example");
      }
    };
  }
}
