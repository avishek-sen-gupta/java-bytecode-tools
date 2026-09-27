package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class ELMethodResolverChainTest {

  // --- Fixture bean classes ---

  public static class OrderBean {
    public void submit() {}

    public String getName() {
      return "";
    }

    public List<OrderItem> getItems() {
      return List.of();
    }

    public OrderItem getItem() {
      return null;
    }
  }

  public static class OrderItem {
    public String getDescription() {
      return "";
    }

    public String status() {
      return "";
    } // non-getter, non-void → AMBIGUOUS

    public void delete() {}
  }

  private ELMethodResolver resolver(Map<String, Class<?>> registry) {
    return new ELMethodResolver(registry);
  }

  private Map<String, Class<?>> reg() {
    return Map.of("orderBean", OrderBean.class);
  }

  // --- ACTION: void terminal ---

  @Test
  void action_void_terminal() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.submit}");
    assertEquals(ElKind.ACTION, r.kind());
    assertEquals(1, r.chain().size());
    var step = assertInstanceOf(PropertyStep.class, r.chain().get(0));
    assertEquals("submit", step.property());
    assertEquals(OrderBean.class.getName(), step.declaringClass());
    assertEquals("submit", step.getter());
    assertEquals("void", step.returnType());
    assertNull(step.elementType());
    assertNotNull(r.terminal());
    assertEquals("submit", r.terminal().methodName());
  }

  // --- VALUE: getter terminal ---

  @Test
  void value_getter_terminal() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.name}");
    assertEquals(ElKind.VALUE, r.kind());
    var step = assertInstanceOf(PropertyStep.class, r.chain().get(0));
    assertEquals("getName", step.getter());
    assertEquals("java.lang.String", step.returnType());
    assertNotNull(r.terminal());
    assertEquals("getName", r.terminal().methodName());
    assertEquals(OrderBean.class.getName(), r.terminal().declaringClass());
  }

  // --- VALUE: deep chain (two property steps) ---

  @Test
  void value_deep_chain() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.item.description}");
    assertEquals(ElKind.VALUE, r.kind());
    assertEquals(2, r.chain().size());
    var first = assertInstanceOf(PropertyStep.class, r.chain().get(0));
    assertEquals("getItem", first.getter());
    assertEquals(OrderItem.class.getName(), first.returnType());
    var second = assertInstanceOf(PropertyStep.class, r.chain().get(1));
    assertEquals("getDescription", second.getter());
    assertEquals(OrderItem.class.getName(), second.declaringClass());
    assertNotNull(r.terminal());
    assertEquals("getDescription", r.terminal().methodName());
    assertEquals(OrderItem.class.getName(), r.terminal().declaringClass());
  }

  // --- VALUE: bracket step (List<OrderItem>[0].description) ---

  @Test
  void value_bracket_chain() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0].description}");
    assertEquals(3, r.chain().size());
    assertInstanceOf(PropertyStep.class, r.chain().get(0));
    var idx = assertInstanceOf(IndexStep.class, r.chain().get(1));
    assertEquals(OrderItem.class.getName(), idx.resolvedType());
    var last = assertInstanceOf(PropertyStep.class, r.chain().get(2));
    assertEquals("getDescription", last.getter());
  }

  // --- AMBIGUOUS: non-getter, non-void ---

  @Test
  void ambiguous_non_getter_non_void() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.item.status}");
    assertEquals(ElKind.AMBIGUOUS, r.kind());
    assertEquals(2, r.chain().size());
  }

  // --- CONDITIONAL: AstChoice branches ---

  @Test
  void conditional_both_branches_resolved() {
    // #{flag ? orderBean.submit : orderBean.name}
    // flag is a boolean literal for simplicity — EL parser accepts it
    ElResolution r = resolver(reg()).resolveChain("#{true ? orderBean.submit : orderBean.name}");
    assertEquals(ElKind.CONDITIONAL, r.kind());
    assertEquals(1, r.chain().size());
    var cond = assertInstanceOf(ConditionalStep.class, r.chain().get(0));
    assertEquals(1, cond.trueBranch().size());
    assertEquals(1, cond.falseBranch().size());
    var trueStep = assertInstanceOf(PropertyStep.class, cond.trueBranch().get(0));
    assertEquals("submit", trueStep.getter());
    var falseStep = assertInstanceOf(PropertyStep.class, cond.falseBranch().get(0));
    assertEquals("getName", falseStep.getter());
  }

  // --- UNRESOLVED: unknown bean ---

  @Test
  void unresolved_unknown_bean() {
    ElResolution r = resolver(reg()).resolveChain("#{unknownBean.action}");
    assertEquals(ElKind.UNRESOLVED, r.kind());
    assertNull(r.terminal());
    assertNotNull(r.reason());
  }

  // --- UNRESOLVED: known bean, missing property ---

  @Test
  void unresolved_missing_property() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.nonExistentProp}");
    assertEquals(ElKind.UNRESOLVED, r.kind());
    assertNull(r.terminal());
  }

  // --- UNRESOLVED: parse error ---

  @Test
  void unresolved_parse_error() {
    ElResolution r = resolver(reg()).resolveChain("not an EL expression");
    assertEquals(ElKind.UNRESOLVED, r.kind());
  }

  public static class MapBean {
    public java.util.Map<String, OrderItem> getIndex() {
      return java.util.Map.of();
    }
  }

  // Review Focus #4: subscripting a Map with a string literal must resolve to its value type,
  // rather than falling into unresolvable_index.
  @Test
  void bracket_withALiteralKey_resolvesTheMapValueType() {
    ElResolution r =
        new ELMethodResolver(Map.of("mapBean", MapBean.class))
            .resolveChain("#{mapBean.index['k'].description}");
    assertEquals(ElKind.VALUE, r.kind());
    assertEquals(3, r.chain().size());
    var idx = assertInstanceOf(IndexStep.class, r.chain().get(1));
    assertEquals(OrderItem.class.getName(), idx.resolvedType());
  }

  @Test
  void bracketTerminal_resolvesToTheCollectionGetter() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0]}");
    assertEquals(ElKind.VALUE, r.kind());
    assertEquals(2, r.chain().size());
    assertEquals(
        OrderBean.class.getName(),
        r.terminal().declaringClass(),
        "a chain ending in [i] terminates on the collection getter, not on null");
    assertEquals("getItems", r.terminal().methodName());
  }

  public static class BaseBean {
    public String getInherited() {
      return "";
    }

    public void inheritedAction() {}

    public Object getCovariant() {
      return null;
    }
  }

  public static class SubBean extends BaseBean {
    @Override
    public void inheritedAction() {}

    @Override
    public String getCovariant() {
      return "";
    }
  }

  private Map<String, Class<?>> subReg() {
    return Map.of("sub", SubBean.class);
  }

  @Test
  void inheritedGetter_reportsTheDeclaringClass() {
    ElResolution r = resolver(subReg()).resolveChain("#{sub.inherited}");
    assertEquals(BaseBean.class.getName(), r.terminal().declaringClass());
    assertEquals("getInherited", r.terminal().methodName());
  }

  @Test
  void overriddenAction_reportsTheSubclass() {
    ElResolution r = resolver(subReg()).resolveChain("#{sub.inheritedAction}");
    assertEquals(SubBean.class.getName(), r.terminal().declaringClass());
  }

  @Test
  void covariantOverride_doesNotReportItsBridgeMethod() {
    ElResolution r = resolver(subReg()).resolveChain("#{sub.covariant}");
    var step = assertInstanceOf(PropertyStep.class, r.chain().get(0));
    assertEquals(SubBean.class.getName(), step.declaringClass());
    assertEquals(
        "java.lang.String", step.returnType(), "the bridge method would report Object here");
  }

  @Test
  void implicitClassProperty_isNotABinding() {
    ElResolution r = resolver(subReg()).resolveChain("#{sub.class}");
    assertEquals(ElKind.UNRESOLVED, r.kind());
  }

  @Test
  void voidTerminalBehindAnIndex_isAnAction() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0].delete}");
    assertEquals(
        ElKind.ACTION, r.kind(), "a void method cannot be a value, however the chain reached it");
    assertEquals("delete", r.terminal().methodName());
  }

  @Test
  void nonGetterBehindAnIndex_isAmbiguous() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0].status}");
    assertEquals(ElKind.AMBIGUOUS, r.kind());
  }

  @Test
  void getterBehindAnIndex_isStillAValue() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.items[0].description}");
    assertEquals(ElKind.VALUE, r.kind());
  }

  @Test
  void unresolvedReasons_areReportedAsCodes() {
    var r = resolver(reg());
    assertEquals(UnresolvedReason.UNKNOWN_BEAN, r.resolveChain("#{nope.x}").reason());
    assertEquals(UnresolvedReason.NO_SUCH_MEMBER, r.resolveChain("#{orderBean.nosuch}").reason());
    assertEquals(UnresolvedReason.PARSE_ERROR, r.resolveChain("#{").reason());
    assertEquals(
        UnresolvedReason.NOT_A_VALUE_EXPRESSION,
        r.resolveChain("#{orderBean.name and orderBean.name}").reason());
    assertEquals(UnresolvedReason.NO_MEMBER_REFERENCED, r.resolveChain("#{orderBean}").reason());
    assertEquals(UnresolvedReason.NONE, r.resolveChain("#{orderBean.name}").reason());
  }

  @Test
  void rawCollectionIndex_isUnresolvableIndex() {
    ElResolution r = resolver(reg()).resolveChain("#{orderBean.name[0]}");
    assertEquals(UnresolvedReason.UNRESOLVABLE_INDEX, r.reason());
  }
}
