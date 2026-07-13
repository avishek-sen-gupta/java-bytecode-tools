package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Nested;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.output.CfgChild;

class BuildRefChildTest {

  private static final String SIG = "<com.example.Foo: void bar(int)>";
  private final ForwardTracer tracer = new ForwardTracer();

  @Nested
  class NormalRefTest {

    @Test
    void normalClassificationProducesRefNode() {
      CfgChild node = tracer.buildChildNode(SIG, Classification.NORMAL, 42, "sig#s0");

      assertEquals("com.example.Foo", node.className());
      assertEquals("bar", node.method());
      assertEquals(SIG, node.methodSignature());
      assertEquals(Boolean.TRUE, node.ref());
      assertNull(node.cycle());
      assertNull(node.filtered());
      assertEquals(42, node.callSiteLine());
    }
  }

  @Nested
  class CycleTest {

    @Test
    void cycleClassificationProducesCycleNode() {
      CfgChild node = tracer.buildChildNode(SIG, Classification.CYCLE, 10, "sig#s0");

      assertEquals(Boolean.TRUE, node.cycle());
      assertNull(node.ref());
      assertNull(node.filtered());
    }
  }

  @Nested
  class FilteredTest {

    @Test
    void filteredClassificationProducesFilteredNode() {
      CfgChild node = tracer.buildChildNode(SIG, Classification.FILTERED, 5, "sig#s0");

      assertEquals(Boolean.TRUE, node.filtered());
      assertNull(node.ref());
      assertNull(node.cycle());
    }
  }

  @Nested
  class CallSiteLineTest {

    @Test
    void positiveCallSiteLineIncluded() {
      CfgChild node = tracer.buildChildNode(SIG, Classification.NORMAL, 42, "sig#s0");

      assertEquals(42, node.callSiteLine());
    }

    @Test
    void negativeCallSiteLineOmitted() {
      CfgChild node = tracer.buildChildNode(SIG, Classification.NORMAL, -1, "sig#s0");

      assertNull(node.callSiteLine());
    }

    @Test
    void zeroCallSiteLineOmitted() {
      CfgChild node = tracer.buildChildNode(SIG, Classification.NORMAL, 0, "sig#s0");

      assertNull(node.callSiteLine());
    }
  }

  @Nested
  class SignatureParsingTest {

    @Test
    void extractsClassAndMethodFromSignature() {
      CfgChild node =
          tracer.buildChildNode(
              "<com.example.app.OrderService: void processOrder(int)>",
              Classification.NORMAL,
              7,
              "sig#s0");

      assertEquals("com.example.app.OrderService", node.className());
      assertEquals("processOrder", node.method());
    }
  }
}
