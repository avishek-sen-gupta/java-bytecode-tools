package org.mojo.tools.sourcecfg.cfg;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class FlowCfgTest {
  private CfgFixture fixture;
  private final CfgRender render = new CfgRender();

  @BeforeAll
  void compile() {
    fixture = new CfgFixture("cfg");
  }

  private Set<String> edges(String method) {
    return render.edges(fixture.cfg("demo.Flow#" + method));
  }

  @Test
  void straightLine() {
    assertEquals(Set.of("ENTRY -> a();", "a(); -> b();", "b(); -> EXIT"), edges("straight"));
  }

  @Test
  void ifWithAndWithoutElse() {
    assertEquals(
        Set.of(
            "ENTRY -> if (x > 0)",
            "if (x > 0) -T-> a();",
            "if (x > 0) -F-> b();",
            "a(); -> c();",
            "b(); -> c();",
            "c(); -> EXIT"),
        edges("ifElse"));
    assertEquals(
        Set.of(
            "ENTRY -> if (x > 0 && x < 9)",
            "if (x > 0 && x < 9) -T-> a();",
            "if (x > 0 && x < 9) -F-> c();",
            "a(); -> c();",
            "c(); -> EXIT"),
        edges("ifNoElse"));
  }

  @Test
  void whileAndDoWhileLoops() {
    assertEquals(
        Set.of(
            "ENTRY -> while (x > 0)",
            "while (x > 0) -T-> x--;",
            "x--; -> while (x > 0)",
            "while (x > 0) -F-> c();",
            "c(); -> EXIT"),
        edges("whileLoop"));
    assertEquals(
        Set.of(
            "ENTRY -> x--;",
            "x--; -> while (x > 0)",
            "while (x > 0) -T-> x--;",
            "while (x > 0) -F-> c();",
            "c(); -> EXIT"),
        edges("doWhile"));
    assertEquals(
        Set.of(
            "ENTRY -> while (x-- > 0)",
            "while (x-- > 0) -T-> while (x-- > 0)",
            "while (x-- > 0) -F-> EXIT"),
        edges("emptyDo"));
  }

  @Test
  void forLoops() {
    assertEquals(
        Set.of(
            "ENTRY -> int i;",
            "int i; -> i = 0",
            "i = 0 -> for (i = 0; i < 3; i++)",
            "for (i = 0; i < 3; i++) -T-> a();",
            "a(); -> i++",
            "i++ -> for (i = 0; i < 3; i++)",
            "for (i = 0; i < 3; i++) -F-> c();",
            "c(); -> EXIT"),
        edges("forLoop"));
    assertEquals(
        Set.of("ENTRY -> for (;;)", "for (;;) -T-> a();", "a(); -> for (;;)"), edges("forEver"));
    assertEquals(
        Set.of(
            "ENTRY -> for (String s : xs)",
            "for (String s : xs) -next-> a();",
            "a(); -> for (String s : xs)",
            "for (String s : xs) -F-> c();",
            "c(); -> EXIT"),
        edges("forEach"));
  }

  @Test
  void labelledBreakAndContinue() {
    assertEquals(
        Set.of(
            "ENTRY -> for (int[] row : m)",
            "for (int[] row : m) -next-> for (int v : row)",
            "for (int v : row) -next-> if (v < 0)",
            "if (v < 0) -T-> continue outer;",
            "continue outer; -> for (int[] row : m)",
            "if (v < 0) -F-> if (v == 0)",
            "if (v == 0) -T-> break outer;",
            "break outer; -> c();",
            "if (v == 0) -F-> a();",
            "a(); -> for (int v : row)",
            "for (int v : row) -F-> for (int[] row : m)",
            "for (int[] row : m) -F-> c();",
            "c(); -> EXIT"),
        edges("labelled"));
    assertEquals(
        Set.of(
            "ENTRY -> if (x > 0)",
            "if (x > 0) -T-> break blk;",
            "break blk; -> c();",
            "if (x > 0) -F-> a();",
            "a(); -> c();",
            "c(); -> EXIT"),
        edges("labelledBlock"));
  }

  @Test
  void returnsSynchronizedAssertAndLocalClasses() {
    assertEquals(
        Set.of(
            "ENTRY -> if (x > 0)",
            "if (x > 0) -T-> return 1;",
            "return 1; -> EXIT",
            "if (x > 0) -F-> a();",
            "a(); -> return 2;",
            "return 2; -> EXIT"),
        edges("early"));
    assertEquals(
        Set.of("ENTRY -> synchronized (lock)", "synchronized (lock) -> a();", "a(); -> EXIT"),
        edges("sync"));
    assertEquals(
        Set.of(
            "ENTRY -> assert x > 0",
            "assert x > 0 -T-> a();",
            "assert x > 0 -F-> throw new AssertionError(\"neg\")",
            "throw new AssertionError(\"neg\") -throw-> EXIT",
            "a(); -> EXIT"),
        edges("asserts"));
    assertEquals(Set.of("ENTRY -> a();", "a(); -> EXIT"), edges("localClass"));
  }

  @Test
  void nodesCarrySpansCallsAndRaises() {
    MethodCfg cfg = fixture.cfg("demo.Flow#ifElse");
    CfgNode entry = cfg.nodes().get(0);
    CfgNode exit = cfg.nodes().get(1);
    CfgNode condition = cfg.nodes().get(2);
    CfgNode call = cfg.nodes().get(3);

    assertEquals(
        List.of(NodeKind.ENTRY, 17, "void ifElse(int x)"),
        List.of(entry.kind(), entry.span().startLine(), entry.text()));
    assertEquals(
        List.of(NodeKind.EXIT, 24, "}"),
        List.of(exit.kind(), exit.span().startLine(), exit.span().source()));
    assertEquals(
        List.of(NodeKind.COND, 18, "(x > 0)"),
        List.of(condition.kind(), condition.span().startLine(), condition.span().source()));
    assertEquals("Flow.java", call.span().sourcePath().getFileName().toString());
    assertEquals(
        List.of("<demo.Flow: void a()>"),
        call.calls().stream().map(c -> c.staticTarget().value()).toList());
    assertEquals(List.of("java.lang.RuntimeException", "java.lang.Error"), call.raises());
    assertEquals(List.of(false, Continuation.NONE), List.of(call.synthetic(), call.continuation()));
  }
}
