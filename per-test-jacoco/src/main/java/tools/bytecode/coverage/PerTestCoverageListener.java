package tools.bytecode.coverage;

import org.jacoco.agent.rt.RT;
import org.junit.runner.Description;
import org.junit.runner.notification.Failure;
import org.junit.runner.notification.RunListener;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

/**
 * Surefire RunListener that writes one JaCoCo .exec file per test method.
 *
 * <p>Files land at:
 * <pre>
 *   ${pertest.coverage.dir}/<fully.qualified.ClassName>/<methodName>.exec
 * </pre>
 * Default output directory: /tmp/jacoco-per-test
 * Override with -Dpertest.coverage.dir=...
 *
 * <p><strong>Effect on aggregate coverage</strong>: this listener calls
 * {@code RT.getAgent().reset()} before each test, so the agent's counters
 * are zeroed between tests. The aggregate jacoco.exec written at JVM shutdown
 * will therefore contain only the last test's data. If you need aggregate
 * coverage, run without this listener.
 *
 * <p><strong>Wiring</strong> (target project pom.xml):
 * <pre>{@code
 * <dependency>
 *     <groupId>tools.bytecode</groupId>
 *     <artifactId>per-test-jacoco</artifactId>
 *     <version>1.0</version>
 *     <scope>test</scope>
 * </dependency>
 *
 * <plugin>
 *     <groupId>org.apache.maven.plugins</groupId>
 *     <artifactId>maven-surefire-plugin</artifactId>
 *     <configuration>
 *         <properties>
 *             <property>
 *                 <name>listener</name>
 *                 <value>tools.bytecode.coverage.PerTestCoverageListener</value>
 *             </property>
 *         </properties>
 *     </configuration>
 * </plugin>
 * }</pre>
 */
public class PerTestCoverageListener extends RunListener {

    private final Path outputDir;

    public PerTestCoverageListener() {
        this.outputDir = Paths.get(
                System.getProperty("pertest.coverage.dir", "/tmp/jacoco-per-test"));
    }

    @Override
    public void testStarted(Description description) {
        agentReset();
    }

    @Override
    public void testFinished(Description description) {
        dump(description);
    }

    @Override
    public void testFailure(Failure failure) {
        // dump even on failure — the covered lines are still informative
        dump(failure.getDescription());
    }

    // ── internals ────────────────────────────────────────────────────────────

    private void agentReset() {
        try {
            RT.getAgent().reset();
        } catch (Exception e) {
            warn("reset failed (JaCoCo agent not running?): " + e.getMessage());
        }
    }

    private void dump(Description description) {
        byte[] data;
        try {
            // false = do not reset after reading; let the agent keep accumulating
            // (the aggregate jacoco.exec at shutdown is already compromised by
            // the reset() calls above, but we avoid making it worse here)
            data = RT.getAgent().getExecutionData(false);
        } catch (Exception e) {
            warn("getExecutionData failed: " + e.getMessage());
            return;
        }

        String className  = description.getClassName();
        String methodName = description.getMethodName();
        if (methodName == null) methodName = "unknown";

        try {
            Path dir  = outputDir.resolve(className);
            Files.createDirectories(dir);
            Path file = dir.resolve(methodName + ".exec");
            Files.write(file, data);
        } catch (IOException e) {
            warn("could not write .exec for " + className + "#" + methodName + ": " + e.getMessage());
        }
    }

    private static void warn(String msg) {
        System.err.println("[per-test-jacoco] WARN: " + msg);
    }
}
