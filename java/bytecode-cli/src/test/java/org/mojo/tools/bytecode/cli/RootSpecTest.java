package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

/**
 * {@code --from} takes one self-contained argument so it can repeat. Three forms name a method
 * three different ways, and which one a string is has to be decided before any of them is resolved
 * against the view — so this parse is pure, and its failures are user-input errors.
 */
class RootSpecTest {

  private static final String SIGNATURE =
      "<com.example.app.OrderService: java.lang.String processOrder(int)>";

  @Test
  void anExactSignatureIsPassedThroughUntouched() {
    RootSpec spec = RootSpec.parse(SIGNATURE);

    assertEquals(RootSpec.Form.SIGNATURE, spec.form());
    assertEquals(SIGNATURE, spec.signature());
  }

  @Test
  void aHashSeparatesAClassFromAMethodName() {
    RootSpec spec = RootSpec.parse("com.example.app.OrderService#processOrder");

    assertEquals(RootSpec.Form.CLASS_AND_METHOD, spec.form());
    assertEquals("com.example.app.OrderService", spec.className());
    assertEquals("processOrder", spec.methodName());
  }

  @Test
  void aTrailingColonNumberIsALine() {
    RootSpec spec = RootSpec.parse("com.example.app.OrderService:42");

    assertEquals(RootSpec.Form.CLASS_AND_LINE, spec.form());
    assertEquals("com.example.app.OrderService", spec.className());
    assertEquals(42, spec.line());
  }

  @Test
  void aSignatureIsNotMistakenForALineDespiteItsColons() {
    // "<C: R m(int)>" has colons and could end in digits; the leading '<' decides first.
    assertEquals(RootSpec.Form.SIGNATURE, RootSpec.parse("<C: void m(int)>").form());
    assertEquals(RootSpec.Form.SIGNATURE, RootSpec.parse("<C: int m()>").form());
  }

  @Test
  void aBareClassNameIsRejectedBecauseThatIsWhatClassIsFor() {
    var e = assertThrows(IllegalArgumentException.class, () -> RootSpec.parse("com.example.Foo"));

    assertTrue(e.getMessage().contains("com.example.Foo"), e.getMessage());
    assertTrue(
        e.getMessage().contains("--class"), "it must point at the right option: " + e.getMessage());
  }

  @Test
  void aColonFollowedByNonDigitsIsNotALine() {
    var e =
        assertThrows(IllegalArgumentException.class, () -> RootSpec.parse("com.example.Foo:bar"));

    assertTrue(e.getMessage().contains("com.example.Foo:bar"), e.getMessage());
  }

  @Test
  void anEmptyMethodNameOrClassNameIsRejected() {
    assertThrows(IllegalArgumentException.class, () -> RootSpec.parse("#processOrder"));
    assertThrows(IllegalArgumentException.class, () -> RootSpec.parse("com.example.Foo#"));
    assertThrows(IllegalArgumentException.class, () -> RootSpec.parse(":42"));
  }
}
