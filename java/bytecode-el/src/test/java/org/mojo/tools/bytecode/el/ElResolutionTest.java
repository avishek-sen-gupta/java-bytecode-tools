package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import org.junit.jupiter.api.Test;

class ElResolutionTest {
  @Test
  void elResolution_unresolved_hasNullTerminal() {
    ElResolution r =
        new ElResolution(
            ElKind.UNRESOLVED, List.of(), null, UnresolvedReason.UNKNOWN_BEAN, "bean not found");
    assertNull(r.terminal());
    assertEquals(ElKind.UNRESOLVED, r.kind());
    assertEquals("bean not found", r.detail());
  }

  @Test
  void elResolution_action_hasTerminal() {
    var step = new PropertyStep("submit", "com.example.Bean", "submit", "void", null);
    var r = new ElResolution(ElKind.ACTION, List.of(step), null, UnresolvedReason.NONE, "");
    assertEquals(ElKind.ACTION, r.kind());
    assertEquals(1, r.chain().size());
    assertInstanceOf(PropertyStep.class, r.chain().get(0));
  }

  @Test
  void propertyStep_fields() {
    var s = new PropertyStep("name", "com.Foo", "getName", "java.lang.String", null);
    assertEquals("name", s.property());
    assertEquals("com.Foo", s.declaringClass());
    assertEquals("getName", s.getter());
    assertEquals("java.lang.String", s.returnType());
    assertNull(s.elementType());
  }

  @Test
  void indexStep_fields() {
    var s = new IndexStep("com.example.Item");
    assertEquals("com.example.Item", s.resolvedType());
  }

  @Test
  void conditionalStep_fields() {
    var t = List.<ChainStep>of(new PropertyStep("a", "C", "getA", "void", null));
    var f = List.<ChainStep>of(new PropertyStep("b", "C", "getB", "void", null));
    var s = new ConditionalStep(t, f);
    assertEquals(1, s.trueBranch().size());
    assertEquals(1, s.falseBranch().size());
  }

  @Test
  void scannedExpression_fields() {
    var e = new ScannedExpression("views/Order.xhtml", "#{orderBean.submit}");
    assertEquals("views/Order.xhtml", e.file());
    assertEquals("#{orderBean.submit}", e.expression());
  }
}
