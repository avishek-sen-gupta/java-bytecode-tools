package org.mojo.tools.sourcecfg.cfg;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class TryCfgTest {
  private static final String RESOURCE = "StringReader r = new StringReader(\"x\")";
  private static final String MULTI_CATCH =
      "catch (IllegalStateException | IllegalArgumentException e)";

  private CfgFixture fixture;
  private final CfgRender render = new CfgRender();

  @BeforeAll
  void compile() {
    fixture = new CfgFixture("cfg");
  }

  private Set<String> edges(String method) {
    return render.edges(fixture.cfg("demo.Tries#" + method));
  }

  @Test
  void catchEdgesAreTypedAndImplicitExceptionsDoNotEscape() {
    assertEquals(
        Set.of(
            "ENTRY -> io();",
            "io(); -exc:java.io.IOException-> catch (IOException e)",
            "io(); -exc:java.lang.IllegalStateException-> catch (IllegalStateException e)",
            "io(); -> EXIT",
            "catch (IOException e) -> b();",
            "b(); -> EXIT",
            "catch (IllegalStateException e) -> c();",
            "c(); -> EXIT"),
        edges("typed"));
  }

  @Test
  void finallyRunsOnReturnExceptionAndNormalCompletion() {
    assertEquals(
        Set.of(
            "ENTRY -> if (x > 0)",
            "if (x > 0) -T-> return 1;",
            "return 1; -> finally[return]",
            "finally[return] -> c();",
            "c(); -> EXIT",
            "if (x > 0) -F-> a();",
            "a(); -exc:java.lang.RuntimeException-> finally[exception]",
            "a(); -exc:java.lang.Error-> finally[exception]",
            "finally[exception] -> c();#2",
            "c();#2 -throw-> EXIT",
            "a(); -> finally[normal]",
            "finally[normal] -> c();#3",
            "c();#3 -> return 2;",
            "return 2; -> EXIT"),
        edges("finallyPaths"));
  }

  @Test
  void breakRunsFinallyBeforeLeavingTheLoop() {
    assertEquals(
        Set.of(
            "ENTRY -> while (x > 0)",
            "while (x > 0) -T-> if (x == 5)",
            "if (x == 5) -T-> break;",
            "break; -> finally[break]",
            "finally[break] -> c();",
            "c(); -> EXIT",
            "if (x == 5) -F-> x--;",
            "x--; -> finally[normal]",
            "finally[normal] -> c();#2",
            "c();#2 -> while (x > 0)",
            "while (x > 0) -F-> EXIT"),
        edges("loopFinally"));
  }

  @Test
  void noCleanupCopyIsBuiltForAPathThatCannotHappen() {
    assertEquals(
        Set.of(
            "ENTRY -> return 1;",
            "return 1; -> finally[return]",
            "finally[return] -> c();",
            "c(); -> EXIT"),
        edges("alwaysReturns"));
    assertEquals(
        Set.of(
            "ENTRY -> throw new IllegalStateException();",
            "throw new IllegalStateException(); -exc:java.lang.IllegalStateException->"
                + " finally[exception]",
            "throw new IllegalStateException(); -exc:java.lang.RuntimeException->"
                + " finally[exception]",
            "throw new IllegalStateException(); -exc:java.lang.Error-> finally[exception]",
            "finally[exception] -> return 1;",
            "return 1; -> finally[return]",
            "finally[return] -> c();",
            "c(); -> EXIT"),
        edges("swallowed"));
  }

  @Test
  void resourcesCloseOnEveryPathBeforeCatchesRun() {
    assertEquals(
        Set.of(
            "ENTRY -> " + RESOURCE,
            RESOURCE + " -exc:java.lang.IllegalStateException-> " + MULTI_CATCH,
            RESOURCE + " -exc:java.lang.IllegalArgumentException-> " + MULTI_CATCH,
            RESOURCE + " -> a();",
            "a(); -exc:java.lang.RuntimeException-> r.close()",
            "a(); -exc:java.lang.Error-> r.close()",
            "r.close() -exc:java.lang.IllegalStateException-> " + MULTI_CATCH,
            "r.close() -exc:java.lang.IllegalArgumentException-> " + MULTI_CATCH,
            "r.close() -throw-> EXIT",
            "a(); -> r.close()#2",
            "r.close()#2 -exc:java.lang.IllegalStateException-> " + MULTI_CATCH,
            "r.close()#2 -exc:java.lang.IllegalArgumentException-> " + MULTI_CATCH,
            "r.close()#2 -> EXIT",
            MULTI_CATCH + " -> b();",
            "b(); -> EXIT"),
        edges("resources"));
  }
}
