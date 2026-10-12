# per-test-jacoco — Coverage per test method

Which lines did *this one test* execute? `per-test-jacoco` is a JUnit 4 library that writes one
JaCoCo `.exec` file per test method, so you look the answer up instead of inferring it from
`verify()` calls or aggregate coverage.

## Quick use

Install it into your local Maven repository, from this repository's root (`./build.sh` alone does
not — it never writes to `~/.m2`):

<!-- corpus-only -->
```bash
(cd java && mvn install -q -DskipTests -pl per-test-jacoco -am)
```

Then, in the project under test, add the dependency and register the Surefire listener
([Wiring into a project](#wiring-into-a-project)), run the tests, and read one test's lines:

<!-- corpus-only -->
```bash
mvn test
java -jar "$JACOCO_CLI" report /tmp/jacoco-per-test/com.example.OrderServiceTest/submitOrder_happyPath.exec \
  --classfiles target/classes --sourcefiles src/main/java --xml happyPath.xml
xmllint --xpath "//sourcefile[@name='OrderService.java']/line[@ci>0]/@nr" happyPath.xml
```

The project must already run JaCoCo's `prepare-agent` goal — see
[Minimum JaCoCo setup](#minimum-jacoco-setup).

## Options

| Setting | Meaning |
|---|---|
| `-Dpertest.coverage.dir=<dir>` | Where the `.exec` files go. Default `/tmp/jacoco-per-test`. Set in the shell or Surefire's `<argLine>`. |

## Output

One file per test method:

```text
/tmp/jacoco-per-test/<fully.qualified.TestClassName>/<methodName>.exec
```

Read them with the JaCoCo CLI or Maven report goal — see [Reading the results](#reading-the-results).

## Known limitations

- **With the Surefire listener, the aggregate `jacoco.exec` holds only the last test's data** —
  counters reset before every test. Per-test files are correct. For valid aggregate coverage too,
  use the `@Rule` on selected classes instead; see
  [Effect on aggregate coverage](#effect-on-aggregate-coverage).
- **JUnit 4 only.**

## Related tools

- [`logging-agent`](logging-agent.md) — line-level execution of a running program rather than a
  test.

## Details

### Why it exists

Standard JaCoCo gives you aggregate coverage across all tests in a run. When a
test returns an unexpected value — say `null` — and you want to know which exit
point it hit, you have two options:

- **Infer**: add `verify()` assertions, re-run, see which ones fail.
- **Observe**: look at the per-test `.exec` file and see which lines show `ci=0`
  vs `ci>0` directly.

Per-test coverage turns hypothesis-proving into a lookup.

### Wiring into a project

Two additions to the target project's `pom.xml` — nothing else.

#### 1. Dependency

```xml
<dependency>
    <groupId>org.mojo.tools.bytecode</groupId>
    <artifactId>per-test-jacoco</artifactId>
    <version>1.0-SNAPSHOT</version>
    <scope>test</scope>
</dependency>
```

This also brings in `org.jacoco:org.jacoco.agent:runtime` transitively, which is
the JAR that allows test code to call back into the running JaCoCo agent.

#### 2. Surefire listener registration

```xml
<plugin>
    <groupId>org.apache.maven.plugins</groupId>
    <artifactId>maven-surefire-plugin</artifactId>
    <configuration>
        <!-- keep any existing <argLine> or other config here -->
        <properties>
            <property>
                <name>listener</name>
                <value>org.mojo.tools.bytecode.coverage.PerTestCoverageListener</value>
            </property>
        </properties>
    </configuration>
</plugin>
```

That's it. No changes to test source files.

### Reading the results

#### Option A — JaCoCo Maven report goal (HTML)

<!-- corpus-only -->

```bash
mvn jacoco:report \
  -Djacoco.dataFile=/tmp/jacoco-per-test/com.example.OrderServiceTest/submitOrder_happyPath.exec \
  -Djacoco.outputDirectory=/tmp/reports/submitOrder_happyPath
```

Opens the HTML report at `/tmp/reports/submitOrder_happyPath/index.html`.
Navigate to the class under test; covered lines are green, missed lines are red.

#### Option B — JaCoCo CLI (XML, scriptable)

Locate the `org.jacoco.cli` nodeps jar in your local Maven repo:

<!-- corpus-only -->

```bash
JACOCO_CLI=~/.m2/repository/org/jacoco/org.jacoco.cli/0.8.14/org.jacoco.cli-0.8.14-nodeps.jar
```

Generate XML:

<!-- corpus-only -->

```bash
java -jar "$JACOCO_CLI" report \
  /tmp/jacoco-per-test/com.example.OrderServiceTest/submitOrder_happyPath.exec \
  --classfiles path/to/target/classes \
  --sourcefiles path/to/src/main/java \
  --xml /tmp/reports/submitOrder_happyPath.xml
```

Query covered lines for a specific source file:

<!-- corpus-only -->

```bash
xmllint --xpath \
  "//sourcefile[@name='OrderService.java']/line[@ci>0]/@nr" \
  /tmp/reports/submitOrder_happyPath.xml
```

Each `nr` value is a source line number executed by that test. Lines with
`mi>0` and `ci=0` were missed.

#### Option C — diff two tests

To see what lines test A covers that test B misses:

<!-- corpus-only -->

```bash
# generate XML for each
java -jar "$JACOCO_CLI" report test-a.exec --classfiles ... --xml /tmp/a.xml
java -jar "$JACOCO_CLI" report test-b.exec --classfiles ... --xml /tmp/b.xml

# extract covered line sets
xmllint --xpath "//sourcefile[@name='OrderService.java']/line[@ci>0]/@nr" /tmp/a.xml \
  | tr ' ' '\n' | sort > /tmp/lines-a.txt
xmllint --xpath "//sourcefile[@name='OrderService.java']/line[@ci>0]/@nr" /tmp/b.xml \
  | tr ' ' '\n' | sort > /tmp/lines-b.txt

# lines only in A (not in B)
comm -23 /tmp/lines-a.txt /tmp/lines-b.txt
```

### Alternative: opt-in per test class (`@Rule`)

If you prefer explicit opt-in rather than a global listener, skip the Surefire
`<properties>` block and add a `@Rule` to individual test classes instead:

```java
import org.mojo.tools.bytecode.coverage.PerTestCoverageRule;
import org.junit.Rule;

public class OrderServiceTest {

    @Rule
    public PerTestCoverageRule perTestCoverage = new PerTestCoverageRule();

    // ... tests ...
}
```

Custom output directory:

```java
@Rule
public PerTestCoverageRule perTestCoverage =
    new PerTestCoverageRule(Paths.get("/var/tmp/my-coverage"));
```

The `@Rule` and the listener are functionally identical; they share the same
`reset()` / `getExecutionData()` mechanics.

#### Choosing between listener and `@Rule`

| Situation | Recommended approach |
|---|---|
| Per-test coverage on the whole suite, aggregate not needed | Surefire listener |
| Per-test coverage on selected classes, aggregate still needed | `@Rule` on those classes |
| CI pipeline that needs both aggregate and per-test in one run | `@Rule` on selected classes |

If you use the Surefire listener and also run `jacoco:report` in the same Maven
invocation, the report will reflect only the last test's data (see below). Use
`@Rule` when you need aggregate coverage to remain valid.

### Effect on aggregate coverage

`PerTestCoverageListener` calls `RT.getAgent().reset()` before each test to zero
the in-memory counters, ensuring each test's `.exec` reflects only that test's
execution. As a side effect, the aggregate `jacoco.exec` written at JVM shutdown
contains only the **last** test's data.

The same reset happens with `@Rule`, but only within the test classes that
declare it — all other tests in the run contribute normally to the aggregate
`jacoco.exec`.

Consequences:

| Scenario | Behaviour |
|---|---|
| Single test run (`-Dtest=...#method`) | No issue — only one test runs anyway |
| Full suite + listener, per-test analysis | Aggregate `jacoco.exec` is invalid; per-test files are all correct |
| Full suite + listener, aggregate coverage | **Do not use the listener** — use `@Rule` on selected classes instead |
| Full suite + `@Rule` on selected classes | Aggregate `jacoco.exec` is valid; per-test files generated for `@Rule` classes |

If you have already wired the Surefire listener and need to restore valid
aggregate coverage, remove the `<properties>` block from the Surefire plugin
configuration and add `@Rule` to the test classes where per-test `.exec` files
are wanted.

### Minimum JaCoCo setup

If the target project does not already have JaCoCo, add to `pom.xml`:

```xml
<plugin>
    <groupId>org.jacoco</groupId>
    <artifactId>jacoco-maven-plugin</artifactId>
    <version>0.8.14</version>
    <executions>
        <execution>
            <id>prepare-agent</id>
            <goals><goal>prepare-agent</goal></goals>
        </execution>
    </executions>
</plugin>
```

If Surefire already has an `<argLine>`, change it to use the `@{argLine}`
placeholder so JaCoCo's agent flag is appended rather than replaced:

```xml
<!-- before -->
<argLine>-Xmx512m</argLine>

<!-- after -->
<argLine>@{argLine} -Xmx512m</argLine>
```

### Troubleshooting

**`[per-test-jacoco] WARN: reset failed (JaCoCo agent not running?)`**
— The JaCoCo `prepare-agent` goal did not run, so no agent is attached.
Check that `jacoco-maven-plugin` is configured and that `prepare-agent` binds to
a phase before `test`. The `argLine` must use `@{argLine}` (not `${argLine}`) if
Surefire has an explicit `<argLine>`.

**`.exec` files are written but are all the same size**
— `reset()` is not being called, meaning all tests accumulate on top of each
other. This happens if the listener registration is not being picked up. Verify
the Surefire `<properties>` block is inside the correct `<configuration>` for
the `maven-surefire-plugin`, not inside an `<execution>`.

**`IllegalStateException: JaCoCo agent not started`**
— Same root cause as the first warning; see above.

**Report shows 0% coverage for the class under test**
— The `--classfiles` path does not contain the compiled class. If the project
copies classes from other modules into `target/classes` at build time, point
`--classfiles` at that directory rather than the original module's output.
