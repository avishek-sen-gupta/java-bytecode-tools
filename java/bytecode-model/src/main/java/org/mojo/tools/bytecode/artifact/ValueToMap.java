package org.mojo.tools.bytecode.artifact;

import java.util.LinkedHashMap;
import java.util.Map;
import sootup.core.jimple.basic.Local;
import sootup.core.jimple.basic.Value;
import sootup.core.jimple.common.constant.*;
import sootup.core.jimple.common.expr.*;
import sootup.core.jimple.common.ref.JArrayRef;
import sootup.core.jimple.common.ref.JCaughtExceptionRef;
import sootup.core.jimple.common.ref.JInstanceFieldRef;
import sootup.core.jimple.common.ref.JParameterRef;
import sootup.core.jimple.common.ref.JStaticFieldRef;
import sootup.core.jimple.common.ref.JThisRef;
import sootup.core.signatures.FieldSignature;

public final class ValueToMap {

  private ValueToMap() {}

  public static Map<String, Object> convert(Value value) {
    if (value == null) return null;

    if (value instanceof Local local) {
      return Map.of("kind", "local", "name", local.getName(), "type", local.getType().toString());
    }
    if (value instanceof IntConstant c) {
      return Map.of("kind", "int_constant", "value", c.getValue());
    }
    if (value instanceof LongConstant c) {
      return Map.of("kind", "long_constant", "value", c.getValue());
    }
    if (value instanceof FloatConstant c) {
      return Map.of("kind", "float_constant", "value", c.getValue());
    }
    if (value instanceof DoubleConstant c) {
      return Map.of("kind", "double_constant", "value", c.getValue());
    }
    if (value instanceof BooleanConstant c) {
      return Map.of("kind", "boolean_constant", "value", c.equals(BooleanConstant.getTrue()));
    }
    if (value instanceof StringConstant c) {
      return Map.of("kind", "string_constant", "value", c.getValue());
    }
    if (value instanceof NullConstant) {
      return Map.of("kind", "null_constant");
    }
    if (value instanceof ClassConstant c) {
      return Map.of("kind", "class_constant", "value", c.getValue());
    }
    if (value instanceof JParameterRef ref) {
      return Map.of(
          "kind", "parameter_ref", "index", ref.getIndex(), "type", ref.getType().toString());
    }
    if (value instanceof JThisRef ref) {
      return Map.of("kind", "this_ref", "type", ref.getType().toString());
    }
    if (value instanceof JCaughtExceptionRef ref) {
      return Map.of("kind", "caught_exception_ref", "type", ref.getType().toString());
    }
    if (value instanceof JInstanceFieldRef ref) {
      return serializeFieldRef(
          "instance_field_ref", ref.getFieldSignature(), Map.of("base", convert(ref.getBase())));
    }
    if (value instanceof JStaticFieldRef ref) {
      return serializeFieldRef("static_field_ref", ref.getFieldSignature(), Map.of());
    }
    if (value instanceof JArrayRef ref) {
      Map<String, Object> m = new LinkedHashMap<>();
      m.put("kind", "array_ref");
      m.put("base", convert(ref.getBase()));
      m.put("index", convert(ref.getIndex()));
      m.put("type", ref.getType().toString());
      return m;
    }
    if (value instanceof AbstractBinopExpr binop) {
      return serializeBinop(binop);
    }
    if (value instanceof JNegExpr neg) {
      Map<String, Object> m = new LinkedHashMap<>();
      m.put("kind", "neg_expr");
      m.put("op", convert(neg.getOp()));
      return m;
    }
    if (value instanceof JCastExpr cast) {
      Map<String, Object> m = new LinkedHashMap<>();
      m.put("kind", "cast_expr");
      m.put("op", convert(cast.getOp()));
      m.put("cast_type", cast.getType().toString());
      return m;
    }
    if (value instanceof JInstanceOfExpr iof) {
      Map<String, Object> m = new LinkedHashMap<>();
      m.put("kind", "instanceof_expr");
      m.put("op", convert(iof.getOp()));
      m.put("check_type", iof.getCheckType().toString());
      return m;
    }
    if (value instanceof JLengthExpr len) {
      Map<String, Object> m = new LinkedHashMap<>();
      m.put("kind", "length_expr");
      m.put("op", convert(len.getOp()));
      return m;
    }
    if (value instanceof JNewExpr ne) {
      return Map.of("kind", "new_expr", "type", ne.getType().toString());
    }
    if (value instanceof JNewArrayExpr na) {
      Map<String, Object> m = new LinkedHashMap<>();
      m.put("kind", "new_array_expr");
      m.put("base_type", na.getBaseType().toString());
      m.put("size", convert(na.getSize()));
      return m;
    }
    if (value instanceof AbstractInvokeExpr invoke) {
      return serializeInvoke(invoke);
    }
    // Fallback: toString representation
    return Map.of("kind", "unknown", "text", value.toString());
  }

  private static Map<String, Object> serializeBinop(AbstractBinopExpr expr) {
    Map<String, Object> m = new LinkedHashMap<>();
    m.put("kind", deriveBinopKind(expr));
    m.put("op1", convert(expr.getOp1()));
    m.put("op2", convert(expr.getOp2()));
    return m;
  }

  private static String deriveBinopKind(AbstractBinopExpr expr) {
    String className = expr.getClass().getSimpleName();
    String core = className.substring(1, className.length() - 4);
    return core.replaceAll("([a-z])([A-Z])", "$1_$2").toLowerCase() + "_expr";
  }

  private static Map<String, Object> serializeInvoke(AbstractInvokeExpr invoke) {
    Map<String, Object> m = new LinkedHashMap<>();
    String className = invoke.getClass().getSimpleName();
    String kind = className.substring(1).replaceAll("([a-z])([A-Z])", "$1_$2").toLowerCase();
    m.put("kind", kind);
    m.put("method", invoke.getMethodSignature().toString());
    if (invoke instanceof AbstractInstanceInvokeExpr instance) {
      m.put("base", convert(instance.getBase()));
    }
    for (int i = 0; i < invoke.getArgCount(); i++) {
      m.put("arg" + i, convert(invoke.getArg(i)));
    }
    return m;
  }

  private static Map<String, Object> serializeFieldRef(
      String kind, FieldSignature signature, Map<String, Object> extraFields) {
    Map<String, Object> m = new LinkedHashMap<>();
    m.put("kind", kind);
    m.put("field", signature.toString());
    m.put("field_name", signature.getSubSignature().getName());
    m.put("field_type", signature.getSubSignature().getType().toString());
    m.put("declaring_class", signature.getDeclClassType().getFullyQualifiedName());
    m.putAll(extraFields);
    return m;
  }
}
