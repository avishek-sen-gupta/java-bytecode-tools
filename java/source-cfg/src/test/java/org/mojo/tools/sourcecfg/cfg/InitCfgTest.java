package org.mojo.tools.sourcecfg.cfg;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class InitCfgTest {
  private CfgFixture fixture;
  private final CfgRender render = new CfgRender();

  @BeforeAll
  void compile() {
    fixture = new CfgFixture("cfg");
  }

  @Test
  void constructorRunsSuperThenInitializersThenBody() {
    assertEquals(
        Set.of(
            "ENTRY -> super();",
            "super(); -> int field = next();",
            "int field = next(); -> field++;",
            "field++; -> field = 1;",
            "field = 1; -> EXIT"),
        render.edges(fixture.cfg("<demo.Init: void <init>()>")));
  }

  @Test
  void delegatingConstructorSkipsInitializers() {
    assertEquals(
        Set.of("ENTRY -> this();", "this(); -> field = x;", "field = x; -> EXIT"),
        render.edges(fixture.cfg("<demo.Init: void <init>(int)>")));
  }

  @Test
  void classInitializerRunsStaticInitializersSkippingConstants() {
    assertEquals(
        Set.of(
            "ENTRY -> static int counter = next();",
            "static int counter = next(); -> counter++;",
            "counter++; -> EXIT"),
        render.edges(fixture.cfg("demo.Init#<clinit>")));
  }

  @Test
  void javacInsertedSuperIsSyntheticAndPlacedAtTheConstructorHeader() {
    MethodCfg cfg = fixture.cfg("demo.Implicit#<init>");
    CfgNode superCall =
        cfg.nodes().stream().filter(n -> n.text().equals("super();")).findFirst().orElseThrow();

    assertEquals(
        Set.of(
            "ENTRY -> super();",
            "super(); -> int y = 2;",
            "int y = 2; -> y = v;",
            "y = v; -> EXIT"),
        render.edges(cfg));
    assertEquals(List.of(true, 34), List.of(superCall.synthetic(), superCall.span().startLine()));
  }
}
