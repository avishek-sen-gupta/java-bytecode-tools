package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;

/** A reference comparison renders its operands without running application code. */
class RefComparisonRenderingTest {

  private PrintStream realErr;
  private ByteArrayOutputStream captured;

  static final class Noisy {
    static int toStringCalls = 0;

    @Override
    public String toString() {
      toStringCalls++;
      throw new IllegalStateException("application code ran");
    }
  }

  enum Colour {
    RED {
      @Override
      public String toString() {
        Noisy.toStringCalls++;
        return "overridden";
      }
    }
  }

  @BeforeEach
  void setUp() {
    LoggingAgent.DEPTH.set(0);
    LoggingAgent.ANNOUNCED.set(true);
    Noisy.toStringCalls = 0;
    realErr = System.err;
    captured = new ByteArrayOutputStream();
    System.setErr(new PrintStream(captured, true, StandardCharsets.UTF_8));
    System.setProperty("logging.agent.branch", "true");
  }

  @AfterEach
  void tearDown() {
    System.setErr(realErr);
    System.clearProperty("logging.agent.branch");
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void application_objects_render_by_identity_and_value_types_by_value() {
    Noisy noisy = new Noisy();
    String text = "abc";
    long tid = Thread.currentThread().threadId();

    LoggingAgent.logRefCmpBranch(noisy, text, "com.example.Foo::bar", 7, "IF_ACMPEQ", 9, 0);
    LoggingAgent.logRefCmpBranch(Colour.RED, 42, "com.example.Foo::bar", 8, "IF_ACMPNE", 9, 1);

    assertEquals(0, Noisy.toStringCalls);
    assertEquals(
        "[Branch] com.example.Foo::bar:7 IF_ACMPEQ lhs=Noisy@"
            + System.identityHashCode(noisy)
            + " rhs=String@"
            + System.identityHashCode(text)
            + "=abc → NOT TAKEN @D=0 T="
            + tid
            + "\n"
            + "[Branch] com.example.Foo::bar:8 IF_ACMPNE lhs="
            + Colour.RED.getClass().getSimpleName()
            + "@"
            + System.identityHashCode(Colour.RED)
            + "=RED rhs=Integer@"
            + System.identityHashCode(42)
            + "=42 → TAKEN @D=0 T="
            + tid
            + "\n",
        captured.toString(StandardCharsets.UTF_8));
  }
}
