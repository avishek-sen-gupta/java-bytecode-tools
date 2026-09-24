package org.mojo.tools.sourcecfg.cfg;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class SwitchCfgTest {
  private static final String DECLARATION =
      "int k = switch (x) { case 1 -> 10; default -> { a(); yield 20; } };";

  private CfgFixture fixture;
  private final CfgRender render = new CfgRender();

  @BeforeAll
  void compile() {
    fixture = new CfgFixture("cfg");
  }

  private Set<String> edges(String method) {
    return render.edges(fixture.cfg("demo.Switches#" + method));
  }

  @Test
  void colonCasesFallThroughAndBreak() {
    assertEquals(
        Set.of(
            "ENTRY -> switch (mode)",
            "switch (mode) -case \"a\"-> a();",
            "a(); -> break;",
            "break; -> EXIT",
            "switch (mode) -case \"b\"-> b();",
            "b(); -> c();",
            "switch (mode) -default-> c();",
            "c(); -> EXIT"),
        edges("colon"));
  }

  @Test
  void arrowCasesWithoutDefaultGetAnImplicitDefaultEdge() {
    assertEquals(
        Set.of(
            "ENTRY -> switch (x)",
            "switch (x) -case 1-> a();",
            "switch (x) -case 2, 3-> b();",
            "switch (x) -default-> c();",
            "a(); -> c();",
            "b(); -> c();",
            "c(); -> EXIT"),
        edges("arrowNoDefault"));
  }

  @Test
  void aFalseGuardFallsToTheNextCase() {
    assertEquals(
        Set.of(
            "ENTRY -> switch (o)",
            "switch (o) -case String s-> when s.isEmpty()",
            "when s.isEmpty() -T-> a();",
            "when s.isEmpty() -F-> b();",
            "switch (o) -case String s-> b();",
            "switch (o) -default-> c();",
            "a(); -> EXIT",
            "b(); -> EXIT",
            "c(); -> EXIT"),
        edges("guarded"));
  }

  @Test
  void switchExpressionsExpandAheadOfTheirStatement() {
    MethodCfg cfg = fixture.cfg("demo.Switches#expression");

    assertEquals(
        Set.of(
            "ENTRY -> switch (x)",
            "switch (x) -case 1-> 10",
            "switch (x) -default-> a();",
            "a(); -> yield 20;",
            "10 -> " + DECLARATION,
            "yield 20; -> " + DECLARATION,
            DECLARATION + " -> return k;",
            "return k; -> EXIT"),
        render.edges(cfg));
    CfgNode declaration =
        cfg.nodes().stream().filter(n -> n.text().equals(DECLARATION)).findFirst().orElseThrow();
    assertEquals(List.of(), declaration.calls());
    assertEquals(
        NodeKind.YIELD,
        cfg.nodes().stream()
            .filter(n -> n.text().equals("yield 20;"))
            .findFirst()
            .orElseThrow()
            .kind());
  }
}
