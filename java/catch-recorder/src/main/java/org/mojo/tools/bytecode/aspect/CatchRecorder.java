package org.mojo.tools.bytecode.aspect;

import org.aspectj.lang.JoinPoint;
import org.aspectj.lang.annotation.Aspect;
import org.aspectj.lang.annotation.Before;

/**
 * AspectJ LTW aspect that intercepts caught exceptions and dumps the full stack trace to stderr,
 * pinpointing the exact throw site.
 *
 * <p>Scope is controlled entirely by the consumer's {@code META-INF/aop.xml} weaver {@code <include
 * within="..."/>} — this aspect does not restrict the target class itself, so the same jar works
 * for any project.
 *
 * <h3>Consumer aop.xml snippet</h3>
 *
 * <pre>
 * &lt;aspectj&gt;
 *   &lt;weaver options="-verbose"&gt;
 *     &lt;include within="com.example.MyClass"/&gt;
 *     &lt;include within="org.mojo.tools.bytecode.aspect.*"/&gt;
 *   &lt;/weaver&gt;
 *   &lt;aspects&gt;
 *     &lt;aspect name="org.mojo.tools.bytecode.aspect.CatchRecorder"/&gt;
 *   &lt;/aspects&gt;
 * &lt;/aspectj&gt;
 * </pre>
 *
 * <h3>Output format</h3>
 *
 * <pre>
 * [CATCH] java.lang.NullPointerException: null
 *         at com.example.MyClass.myMethod(MyClass.java:42)
 *         at com.example.Caller.call(Caller.java:17)
 *         ...
 * </pre>
 */
@Aspect
public class CatchRecorder {

  @Before("handler(Exception+)")
  public void recordCaught(JoinPoint jp) {
    Exception e = (Exception) jp.getArgs()[0];
    System.err.printf("[CATCH] %s: %s%n", e.getClass().getName(), e.getMessage());
    StackTraceElement[] frames = e.getStackTrace();
    if (frames == null || frames.length == 0) {
      System.err.println("        (no stack trace available)");
    } else {
      for (StackTraceElement frame : frames) {
        System.err.printf("        at %s%n", frame);
      }
    }
  }
}
