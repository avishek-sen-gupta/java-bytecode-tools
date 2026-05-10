package tools.bytecode.coverage;

import org.jacoco.agent.rt.RT;
import org.junit.rules.TestWatcher;
import org.junit.runner.Description;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.nio.file.Paths;

/**
 * JUnit 4 {@code @Rule} alternative to {@link PerTestCoverageListener}.
 *
 * <p>Prefer the listener for new projects (zero test-class changes). Use this
 * rule when you want opt-in per class, or when Surefire listener registration
 * is not available.
 *
 * <p><strong>Usage</strong>:
 * <pre>{@code
 * @Rule
 * public PerTestCoverageRule perTestCoverage = new PerTestCoverageRule();
 * }</pre>
 *
 * <p>Output directory defaults to /tmp/jacoco-per-test.
 * Override with -Dpertest.coverage.dir=... or pass a path to the constructor.
 *
 * <p>See {@link PerTestCoverageListener} for the aggregate coverage caveat.
 */
public class PerTestCoverageRule extends TestWatcher {

    private final Path outputDir;

    public PerTestCoverageRule() {
        this(Paths.get(System.getProperty("pertest.coverage.dir", "/tmp/jacoco-per-test")));
    }

    public PerTestCoverageRule(Path outputDir) {
        this.outputDir = outputDir;
    }

    @Override
    protected void starting(Description description) {
        try {
            RT.getAgent().reset();
        } catch (Exception e) {
            warn("reset failed (JaCoCo agent not running?): " + e.getMessage());
        }
    }

    @Override
    protected void finished(Description description) {
        byte[] data;
        try {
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
