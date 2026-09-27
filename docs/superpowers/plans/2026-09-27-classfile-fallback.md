# Class-File Fallback Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Resolve the EL-bindable members of a bean whose supertype is absent from `--classpath`, instead of losing every member of that bean.

**Architecture:** `ELMethodResolver` stops threading `java.lang.Class` through its walk and threads a `TypeModel` instead, which either wraps reflection (`ReflectedType`, today's behaviour) or an ASM read of the class file (`ClassFileType`). A `RescuingType` decorator tries reflection first and falls back on `LinkageError`, so the rescue is one small isolated object rather than logic spread through the resolver. `ClassFileIndex` — the only code that touches jars — maps a binary name to bytes and knows nothing about EL, beans or types.

**Tech Stack:** Java 21, Maven, JUnit 5, ASM 9.8 (`org.ow2.asm:asm`), `javax.el`.

**Spec:** `docs/superpowers/specs/2026-09-27-classfile-fallback-design.md`

## Global Constraints

- Java 21 (`maven.compiler.source/target` in `java/pom.xml`). The JDK's own `java.lang.classfile` is final only in JDK 24 and is **not** available.
- ASM version is declared once as `<asm.version>9.8</asm.version>` in `java/pom.xml` properties and managed in its `<dependencyManagement>`; `bytecode-el/pom.xml` declares the dependency **without** a version, matching every other dependency in that file.
- **Never** `git commit --no-verify`. Hooks run google-java-format, Black, pyright, pip-audit, Talisman, both terminology guards and the full suite.
- No `None`/null checks at call sites: every type here carries a null object — `ResolvedMember.NONE`, `OpaqueType`, `byte[0]` for absent bytes.
- Constants, not magic strings. Comment only for a subtlety a competent reader would miss.
- TDD: write the test, watch it fail, then implement. A test that passes immediately is a finding about the test.
- **Isolation is a requirement of this work, not a preference.** `ClassFileIndex` must not import anything from the EL or bean world; `ClassFileType` must not open a jar; `RescuingType` must contain the entire fallback decision.
- Reflection stays authoritative when it works: behaviour on a complete classpath is unchanged, and Task 2 is a pure refactor proving it.
- Talisman flags ordinary prose in javadoc as a low-severity secret. **Reword rather than edit `.talismanrc`** — that file needs the repo owner's say-so.

## Review Focus

Five input classes the spec implies. Each line's test is added to the task that owns the code.

1. **A jar entry that is a directory, or not a `.class` file.** A `WEB-INF/lib` jar holds `META-INF/`, properties and resources. Expected: skipped, never a crash. Test in Task 1.
2. **The same class in two classpath entries.** Legacy WARs ship a class in both a directory and a jar. Expected: classpath order decides, the same rule the JVM uses. Test in Task 1.
3. **A class file whose major version ASM does not know.** ASM throws `IllegalArgumentException` for a version newer than itself. Expected: that class becomes opaque and its expressions report `unresolvable_class` — never a thrown error, which is the failure shape this whole line of work exists to remove. Test in Task 3.
4. **A member declared on an interface.** JSF beans implement framework interfaces as often as they extend base classes. Expected: the supertype walk covers `interfaces`, not only `super_class`. Test in Task 3.
5. **A supertype the JDK provides rather than the application.** Every class extends `java.lang.Object`, which is never in an application classpath — and a bean may extend `java.util.AbstractList` too. Expected: a supertype the platform can load is **not** a missing one, or every class-file-backed type reports an incomplete hierarchy and `no_such_member` can never fire again. Test in Task 3.

---

### Task 1: `ClassFileIndex` — the only code that opens a jar

**Files:**
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ClassFileIndex.java`
- Create: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ClassFileIndexTest.java`
- Modify: `java/pom.xml` (properties + dependencyManagement), `java/bytecode-el/pom.xml`

**Interfaces:**
- Consumes: nothing.
- Produces:
  - `ClassFileIndex.over(String colonSeparatedClasspath)` → `ClassFileIndex`
  - `byte[] bytesFor(String binaryName)` — `com.example.Foo`, not `com/example/Foo`; returns a zero-length array when absent, never null
  - `boolean contains(String binaryName)`
  - `void close()` — releases the jars; `ClassFileIndex implements Closeable`

- [ ] **Step 1: Add the dependency**

In `java/pom.xml`, inside `<properties>`, after `<sootup.version>2.0.0</sootup.version>`:

```xml
        <asm.version>9.8</asm.version>
```

In `java/pom.xml`, inside `<dependencyManagement><dependencies>`, after the internal modules:

```xml
            <dependency>
                <groupId>org.ow2.asm</groupId>
                <artifactId>asm</artifactId>
                <version>${asm.version}</version>
            </dependency>
```

In `java/bytecode-el/pom.xml`, inside `<dependencies>`, after the `javax.el` entry:

```xml
        <dependency>
            <groupId>org.ow2.asm</groupId>
            <artifactId>asm</artifactId>
        </dependency>
```

- [ ] **Step 2: Write the failing test**

Create `ClassFileIndexTest.java`:

```java
package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.jar.JarEntry;
import java.util.jar.JarOutputStream;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ClassFileIndexTest {

  /** A class file only has to be distinguishable here, not loadable. */
  private static final byte[] FROM_DIRECTORY = {(byte) 0xCA, (byte) 0xFE, 1};
  private static final byte[] FROM_JAR = {(byte) 0xCA, (byte) 0xFE, 2};

  private Path classInDirectory(Path dir, String binaryName, byte[] bytes) throws IOException {
    Path file = dir.resolve(binaryName.replace('.', '/') + ".class");
    Files.createDirectories(file.getParent());
    Files.write(file, bytes);
    return dir;
  }

  private Path jarContaining(Path dir, String name, String binaryName, byte[] bytes)
      throws IOException {
    Path jar = dir.resolve(name);
    try (OutputStream out = Files.newOutputStream(jar);
        JarOutputStream jos = new JarOutputStream(out)) {
      jos.putNextEntry(new JarEntry("META-INF/"));
      jos.closeEntry();
      jos.putNextEntry(new JarEntry("config.properties"));
      jos.write("k=v".getBytes());
      jos.closeEntry();
      jos.putNextEntry(new JarEntry(binaryName.replace('.', '/') + ".class"));
      jos.write(bytes);
      jos.closeEntry();
    }
    return jar;
  }

  @Test
  void findsAClassInADirectory(@TempDir Path tmp) throws IOException {
    Path dir = classInDirectory(tmp.resolve("classes"), "com.example.Foo", FROM_DIRECTORY);
    try (ClassFileIndex index = ClassFileIndex.over(dir.toString())) {
      assertArrayEquals(FROM_DIRECTORY, index.bytesFor("com.example.Foo"));
      assertTrue(index.contains("com.example.Foo"));
    }
  }

  @Test
  void findsAClassInAJar(@TempDir Path tmp) throws IOException {
    Path jar = jarContaining(tmp, "lib.jar", "com.example.Bar", FROM_JAR);
    try (ClassFileIndex index = ClassFileIndex.over(jar.toString())) {
      assertArrayEquals(FROM_JAR, index.bytesFor("com.example.Bar"));
    }
  }

  @Test
  void anAbsentClassYieldsNoBytesRatherThanNull(@TempDir Path tmp) throws IOException {
    Path dir = classInDirectory(tmp.resolve("classes"), "com.example.Foo", FROM_DIRECTORY);
    try (ClassFileIndex index = ClassFileIndex.over(dir.toString())) {
      assertEquals(0, index.bytesFor("com.example.Absent").length);
      assertFalse(index.contains("com.example.Absent"));
    }
  }

  // Review Focus #2
  @Test
  void classpathOrderDecidesWhenTwoEntriesHoldTheSameClass(@TempDir Path tmp) throws IOException {
    Path dir = classInDirectory(tmp.resolve("classes"), "com.example.Dup", FROM_DIRECTORY);
    Path jar = jarContaining(tmp, "dup.jar", "com.example.Dup", FROM_JAR);
    try (ClassFileIndex first = ClassFileIndex.over(dir + ":" + jar)) {
      assertArrayEquals(FROM_DIRECTORY, first.bytesFor("com.example.Dup"));
    }
    try (ClassFileIndex first = ClassFileIndex.over(jar + ":" + dir)) {
      assertArrayEquals(FROM_JAR, first.bytesFor("com.example.Dup"));
    }
  }

  // Review Focus #1
  @Test
  void aJarsDirectoriesAndResourcesAreIgnored(@TempDir Path tmp) throws IOException {
    Path jar = jarContaining(tmp, "lib.jar", "com.example.Bar", FROM_JAR);
    try (ClassFileIndex index = ClassFileIndex.over(jar.toString())) {
      assertEquals(0, index.bytesFor("META-INF").length);
      assertEquals(0, index.bytesFor("config").length);
      assertArrayEquals(FROM_JAR, index.bytesFor("com.example.Bar"));
    }
  }

  @Test
  void aClasspathEntryThatDoesNotExistIsSkipped(@TempDir Path tmp) throws IOException {
    Path dir = classInDirectory(tmp.resolve("classes"), "com.example.Foo", FROM_DIRECTORY);
    try (ClassFileIndex index = ClassFileIndex.over("/no/such/place:" + dir + ":")) {
      assertArrayEquals(FROM_DIRECTORY, index.bytesFor("com.example.Foo"));
    }
  }

  @Test
  void anEmptyClasspathFindsNothingRatherThanFailing() throws IOException {
    try (ClassFileIndex index = ClassFileIndex.over("")) {
      assertEquals(0, index.bytesFor("com.example.Foo").length);
    }
  }
}
```

- [ ] **Step 3: Run it to verify it fails**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ClassFileIndexTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — compile error, `ClassFileIndex` does not exist.

- [ ] **Step 4: Implement it**

Create `ClassFileIndex.java`:

```java
package org.mojo.tools.bytecode.el;

import java.io.Closeable;
import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.jar.JarEntry;
import java.util.jar.JarFile;

/**
 * Maps a binary class name to the bytes of its class file, across the directories and jars of an
 * application classpath.
 *
 * <p>This is the only code here that opens a jar, and it knows nothing about EL, beans or types: it
 * answers one question, so that reading a class file can be tested without a bean in sight.
 */
public final class ClassFileIndex implements Closeable {

  private static final byte[] ABSENT = new byte[0];
  private static final String CLASS_SUFFIX = ".class";

  private final List<Path> directories;
  private final List<JarFile> jars;

  private ClassFileIndex(List<Path> directories, List<JarFile> jars) {
    this.directories = directories;
    this.jars = jars;
  }

  /** Entries are colon-separated, in the order the JVM would search them. */
  public static ClassFileIndex over(String classpath) throws IOException {
    List<Path> directories = new ArrayList<>();
    List<JarFile> jars = new ArrayList<>();
    for (String entry : classpath.split(":")) {
      if (entry.isBlank()) continue;
      Path path = Path.of(entry);
      if (Files.isDirectory(path)) {
        directories.add(path);
      } else if (Files.isRegularFile(path)) {
        jars.add(new JarFile(path.toFile()));
      }
    }
    return new ClassFileIndex(directories, jars);
  }

  /** The class file's bytes, or a zero-length array when this classpath does not hold it. */
  public byte[] bytesFor(String binaryName) {
    String resource = binaryName.replace('.', '/') + CLASS_SUFFIX;
    for (Path directory : directories) {
      Path candidate = directory.resolve(resource);
      if (Files.isRegularFile(candidate)) {
        try {
          return Files.readAllBytes(candidate);
        } catch (IOException e) {
          return ABSENT;
        }
      }
    }
    for (JarFile jar : jars) {
      JarEntry entry = jar.getJarEntry(resource);
      if (entry == null || entry.isDirectory()) continue;
      try (InputStream in = jar.getInputStream(entry)) {
        return in.readAllBytes();
      } catch (IOException e) {
        return ABSENT;
      }
    }
    return ABSENT;
  }

  public boolean contains(String binaryName) {
    return bytesFor(binaryName).length > 0;
  }

  @Override
  public void close() {
    for (JarFile jar : jars) {
      try {
        jar.close();
      } catch (IOException ignored) {
        // A jar that will not close cannot make the run's answers wrong.
      }
    }
  }

  List<Path> directories() {
    return Arrays.asList(directories.toArray(new Path[0]));
  }
}
```

- [ ] **Step 5: Run it to verify it passes**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ClassFileIndexTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: PASS, 7 tests. Confirm from the surefire report, not the exit code:
`grep -o 'tests="[0-9]*"\|failures="[0-9]*"' bytecode-el/target/surefire-reports/TEST-org.mojo.tools.bytecode.el.ClassFileIndexTest.xml`

- [ ] **Step 6: Commit**

```bash
cd java && mvn -q -pl bytecode-el -am test && cd ..
git add java/pom.xml java/bytecode-el/pom.xml \
        java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ClassFileIndex.java \
        java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ClassFileIndexTest.java
git commit -m "feat(bytecode-el): read class files from a classpath of directories and jars

The resolver has only ever reached classes through a URLClassLoader, so nothing
here could look at a class file the JVM refuses to link. ClassFileIndex answers
one question -- the bytes for a binary name -- and is the only code that opens a
jar, so reading a class file is testable without a bean in sight.

Adds org.ow2.asm:asm, used from the next commit onward."
```

---

### Task 2: `TypeModel` and `ReflectedType` — a pure refactor

`ELMethodResolver` stops threading `Class<?>`. **No behaviour changes in this task.** The ~45 existing module tests are the proof: if any of them needs editing, that is a finding to stop and report, not an expected cost.

**Files:**
- Create: `TypeModel.java`, `ResolvedMember.java`, `ReflectedType.java`, `OpaqueType.java` (all under `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/`)
- Modify: `ELMethodResolver.java`, `ElPrecompute.java`
- Test: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ReflectedTypeTest.java` (create)

**Interfaces:**
- Consumes: `GenericTypeResolver.resolveReturnType(Class, Method)` and `resolveElementType(Class, Method)`, unchanged.
- Produces:
  - `interface TypeModel { String name(); ResolvedMember member(String property); boolean complete(); }`
  - `record ResolvedMember(String declaringClass, String name, String returnTypeName, TypeModel returnType, String elementTypeName, TypeModel elementType)` with `ResolvedMember.NONE` and `boolean present()`
  - `final class ReflectedType implements TypeModel` — `ReflectedType.of(Class<?>)`
  - `final class OpaqueType implements TypeModel` — `OpaqueType.named(String)`, `OpaqueType.UNKNOWN`
  - `ELMethodResolver(Map<String, TypeModel> beanRegistry)` — constructor type changes

- [ ] **Step 1: Write the failing test**

Create `ReflectedTypeTest.java`:

```java
package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import org.junit.jupiter.api.Test;

class ReflectedTypeTest {

  public static class Row {
    public String getLabel() {
      return "";
    }
  }

  public static class Base {
    public String getInherited() {
      return "";
    }

    public void act() {}
  }

  public static class Bean extends Base {
    public List<Row> getRows() {
      return List.of();
    }
  }

  private final TypeModel bean = ReflectedType.of(Bean.class);

  @Test
  void aGetterIsFoundByItsPropertyName() {
    ResolvedMember m = bean.member("rows");
    assertTrue(m.present());
    assertEquals("getRows", m.name());
    assertEquals(Bean.class.getName(), m.declaringClass());
    assertEquals("java.util.List", m.returnTypeName());
  }

  @Test
  void anInheritedMemberReportsItsDeclarer() {
    assertEquals(Base.class.getName(), bean.member("inherited").declaringClass());
  }

  @Test
  void aVoidMemberReportsVoid() {
    assertEquals("void", bean.member("act").returnTypeName());
  }

  @Test
  void aGenericCollectionReportsItsElementType() {
    assertEquals(Row.class.getName(), bean.member("rows").elementTypeName());
  }

  @Test
  void anAbsentMemberIsTheNullObject() {
    assertFalse(bean.member("nope").present());
    assertSame(ResolvedMember.NONE, bean.member("nope"));
  }

  @Test
  void aReflectableTypeIsComplete() {
    assertTrue(bean.complete());
  }

  @Test
  void anOpaqueTypeHasNoMembersAndIsNotComplete() {
    TypeModel opaque = OpaqueType.named("com.example.Gone");
    assertEquals("com.example.Gone", opaque.name());
    assertFalse(opaque.member("anything").present());
    assertFalse(opaque.complete());
  }
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ReflectedTypeTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — compile error, none of these types exist.

- [ ] **Step 3: Create the value types**

`ResolvedMember.java`:

```java
package org.mojo.tools.bytecode.el;

/**
 * Everything one chain step needs about a member, resolved in a single lookup.
 *
 * <p>Resolved once and carried, rather than looked up again per field: the walk previously
 * re-derived the same method to ask a second question about it.
 */
public record ResolvedMember(
    String declaringClass,
    String name,
    String returnTypeName,
    TypeModel returnType,
    String elementTypeName,
    TypeModel elementType) {

  public static final ResolvedMember NONE =
      new ResolvedMember("", "", "", OpaqueType.UNKNOWN, "", OpaqueType.UNKNOWN);

  public boolean present() {
    return !name.isEmpty();
  }
}
```

`TypeModel.java`:

```java
package org.mojo.tools.bytecode.el;

/**
 * A type the EL walk can ask for members, however it was obtained: by reflection, or by reading a
 * class file the JVM would refuse to link.
 */
public interface TypeModel {

  String name();

  /** The member bound by an EL property name, or {@link ResolvedMember#NONE}. */
  ResolvedMember member(String property);

  /**
   * False when part of this type's hierarchy could not be read. An absent member on an incomplete
   * type is unknown rather than missing, and the caller must not claim it does not exist.
   */
  boolean complete();
}
```

`OpaqueType.java`:

```java
package org.mojo.tools.bytecode.el;

/**
 * A type nothing can be asked about: a bean with no readable class file, or a return type that
 * cannot be named. Never complete, so a chain continuing through it reports that the hierarchy was
 * not fully visible rather than that a member is missing.
 */
public final class OpaqueType implements TypeModel {

  public static final TypeModel UNKNOWN = new OpaqueType("");

  private final String name;

  private OpaqueType(String name) {
    this.name = name;
  }

  public static TypeModel named(String name) {
    return new OpaqueType(name);
  }

  @Override
  public String name() {
    return name;
  }

  @Override
  public ResolvedMember member(String property) {
    return ResolvedMember.NONE;
  }

  @Override
  public boolean complete() {
    return false;
  }
}
```

- [ ] **Step 4: Move the reflective lookup into `ReflectedType`**

Create `ReflectedType.java`, moving `findMethod`, `readMethodOf`, `noArgMethod` and the implicit-`class` exclusion out of `ELMethodResolver` **unchanged**:

```java
package org.mojo.tools.bytecode.el;

import java.beans.IntrospectionException;
import java.beans.Introspector;
import java.beans.PropertyDescriptor;
import java.lang.reflect.Method;

/** Today's behaviour, behind the interface. The fast path, and authoritative when it works. */
public final class ReflectedType implements TypeModel {

  private static final String IMPLICIT_CLASS_PROPERTY = "class";
  private static final String VOID_RETURN = "void";

  private final Class<?> type;

  private ReflectedType(Class<?> type) {
    this.type = type;
  }

  public static TypeModel of(Class<?> type) {
    return new ReflectedType(type);
  }

  @Override
  public String name() {
    return type.getName();
  }

  @Override
  public boolean complete() {
    return true;
  }

  @Override
  public ResolvedMember member(String property) {
    if (IMPLICIT_CLASS_PROPERTY.equals(property)) return ResolvedMember.NONE;
    Method found = readMethodOf(property);
    if (found == null) found = noArgMethod(property);
    if (found == null) return ResolvedMember.NONE;

    Class<?> returnType = GenericTypeResolver.resolveReturnType(type, found);
    Class<?> elementType = GenericTypeResolver.resolveElementType(type, found);
    return new ResolvedMember(
        found.getDeclaringClass().getName(),
        found.getName(),
        found.getReturnType() == void.class ? VOID_RETURN : returnType.getName(),
        ReflectedType.of(returnType),
        elementType == null ? "" : elementType.getName(),
        elementType == null ? OpaqueType.UNKNOWN : ReflectedType.of(elementType));
  }

  private Method readMethodOf(String name) {
    try {
      for (PropertyDescriptor pd : Introspector.getBeanInfo(type).getPropertyDescriptors()) {
        if (pd.getName().equals(name) && pd.getReadMethod() != null) {
          return pd.getReadMethod();
        }
      }
    } catch (IntrospectionException ignored) {
    }
    return null;
  }

  /**
   * getMethod resolves an override to its most derived declaration, which getMethods() does not
   * order, and returns the covariant method rather than the bridge its subclass also carries.
   */
  private Method noArgMethod(String name) {
    try {
      return type.getMethod(name);
    } catch (NoSuchMethodException e) {
      return null;
    }
  }
}
```

- [ ] **Step 5: Run the new test to verify it passes**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ReflectedTypeTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: PASS, 7 tests.

- [ ] **Step 6: Rewire `ELMethodResolver` onto `TypeModel`**

Change the field and constructor:

```java
  private final Map<String, TypeModel> beanRegistry;

  public ELMethodResolver(Map<String, TypeModel> beanRegistry) {
    this.beanRegistry = beanRegistry;
  }
```

In `walkResolvedChain`, replace the `Class<?> currentType` loop state and both branches:

```java
    String beanName = first.getImage();
    TypeModel currentType = beanRegistry.get(beanName);
    if (currentType == null) return ChainWalk.failed(UnresolvedReason.UNKNOWN_BEAN, beanName);

    List<ChainStep> steps = new ArrayList<>();
    ResolvedMember lastMember = ResolvedMember.NONE;

    for (int i = 1; i < childCount; i++) {
      Node suffix = valueNode.jjtGetChild(i);
      if (suffix instanceof AstDotSuffix) {
        String prop = suffix.getImage();
        if (suffix.jjtGetNumChildren() > 0) {
          return ChainWalk.failed(
              UnresolvedReason.METHOD_WITH_ARGUMENTS, prop + " on " + currentType.name());
        }
        if (IMPLICIT_CLASS_PROPERTY.equals(prop)) {
          return ChainWalk.failed(UnresolvedReason.IMPLICIT_PROPERTY, currentType.name());
        }
        ResolvedMember member = currentType.member(prop);
        if (!member.present()) {
          // An absent member on a type whose hierarchy was only partly readable is unknown, not
          // missing: NO_SUCH_MEMBER is the one fatal code and must mean the tool actually looked.
          return currentType.complete()
              ? ChainWalk.failed(
                  UnresolvedReason.NO_SUCH_MEMBER, prop + " on " + currentType.name())
              : ChainWalk.failed(UnresolvedReason.UNRESOLVABLE_CLASS, currentType.name());
        }
        steps.add(
            new PropertyStep(
                prop,
                member.declaringClass(),
                member.name(),
                member.returnTypeName(),
                member.elementTypeName().isEmpty() ? null : member.elementTypeName()));
        lastMember = member;
        currentType = member.returnType();
      } else if (suffix instanceof AstBracketSuffix) {
        if (!lastMember.present()) {
          return ChainWalk.failed(UnresolvedReason.NO_MEMBER_REFERENCED, beanName);
        }
        if (lastMember.elementTypeName().isEmpty()) {
          if (i == childCount - 1 && containsPropertyStep(steps)) {
            steps.add(new IndexStep(UNKNOWN_ELEMENT_TYPE));
            break;
          }
          return ChainWalk.failed(UnresolvedReason.UNRESOLVABLE_INDEX, currentType.name());
        }
        steps.add(new IndexStep(lastMember.elementTypeName()));
        currentType = lastMember.elementType();
        lastMember = ResolvedMember.NONE;
      }
    }
```

Delete `findMethod`, `readMethodOf` and `noArgMethod` from `ELMethodResolver` — they now live in `ReflectedType`. Keep `IMPLICIT_CLASS_PROPERTY` as a constant in `ELMethodResolver`, since the walk still reports it as its own reason code.

In `ElPrecompute`, wrap each loaded class:

```java
      Map<String, TypeModel> beanClasses = new LinkedHashMap<>();
      int loadFailures = 0;
      for (var e : beanFqcns.entrySet()) {
        try {
          beanClasses.put(
              e.getKey(), ReflectedType.of(Class.forName(e.getValue(), true, beanLoader)));
        } catch (ClassNotFoundException | LinkageError ex) {
          loadFailures++;
        }
      }
```

- [ ] **Step 7: Run the whole module — every existing test must still pass, unedited**

Run: `cd java && mvn -q -pl bytecode-el -am test`
Expected: PASS. Then confirm no test file changed:
`git status --porcelain java/bytecode-el/src/test` should list only the new `ReflectedTypeTest.java`.
**If any existing test needed editing, stop and report it** — this task is a pure refactor and an edited test means behaviour moved.

- [ ] **Step 8: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add java/bytecode-el/src
git commit -m "refactor(bytecode-el): walk a TypeModel rather than a Class

A type read from a class file has no Class object -- it may be unloadable by
definition -- so the walk cannot keep threading one. TypeModel is the question
the resolver actually asks: give me this property's member, and tell me whether
you could see your whole hierarchy.

ReflectedType is today's behaviour moved behind that interface, unchanged
including the Introspector-then-getMethod order, bridge skipping and declarer
identity. No behaviour changes here: every existing test passes unedited.

ResolvedMember carries what a step needs from one lookup, which also retires the
last place the walk re-derived a method to ask it a second question."
```

---

### Task 3: `ClassFileType` — members from the method table

**Files:**
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ClassFileType.java`
- Create: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/ClassFileTypeTest.java`

**Interfaces:**
- Consumes: `ClassFileIndex.bytesFor(String)` (Task 1); `TypeModel`, `ResolvedMember`, `OpaqueType` (Task 2).
- Produces: `ClassFileType.of(String binaryName, ClassFileIndex index)` → `TypeModel`.

- [ ] **Step 1: Write the failing test**

The fixtures are ordinary compiled test classes, read as files through an index pointed at `target/test-classes` — so no class is ever deleted and the test is deterministic.

```java
package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;

class ClassFileTypeTest {

  public interface Titled {
    String getTitle();
  }

  public static class Row {
    public String getLabel() {
      return "";
    }
  }

  public static class CfBase {
    public String getInherited() {
      return "";
    }

    public void act() {}
  }

  public static class CfBean extends CfBase implements Titled {
    public List<Row> getRows() {
      return List.of();
    }

    @Override
    public String getTitle() {
      return "";
    }

    public boolean isReady() {
      return true;
    }

    public String plain() {
      return "";
    }
  }

  /** The compiled test classes, read as files rather than loaded. */
  private ClassFileIndex testClasses() throws IOException {
    return ClassFileIndex.over(Path.of("target", "test-classes").toString());
  }

  private TypeModel bean() throws IOException {
    return ClassFileType.of(CfBean.class.getName(), testClasses());
  }

  @Test
  void aGetterIsFoundByItsPropertyName() throws IOException {
    ResolvedMember m = bean().member("rows");
    assertTrue(m.present());
    assertEquals("getRows", m.name());
    assertEquals(CfBean.class.getName(), m.declaringClass());
    assertEquals("java.util.List", m.returnTypeName());
  }

  @Test
  void anIsGetterAndABareNameAreBothFound() throws IOException {
    assertEquals("isReady", bean().member("ready").name());
    assertEquals("plain", bean().member("plain").name());
  }

  @Test
  void aVoidMemberReportsVoid() throws IOException {
    assertEquals("void", bean().member("act").returnTypeName());
  }

  @Test
  void anInheritedMemberReportsTheSupertypeAsItsDeclarer() throws IOException {
    assertEquals(CfBase.class.getName(), bean().member("inherited").declaringClass());
  }

  // Review Focus #4
  @Test
  void aMemberDeclaredOnAnInterfaceIsFound() throws IOException {
    // getTitle is overridden here, so ask for one the class does NOT declare.
    TypeModel base = ClassFileType.of(CfBase.class.getName(), testClasses());
    assertFalse(base.member("title").present());
    assertTrue(bean().member("title").present());
  }

  @Test
  void aGenericCollectionReportsItsElementTypeFromTheSignature() throws IOException {
    assertEquals(Row.class.getName(), bean().member("rows").elementTypeName());
  }

  @Test
  void anAbsentMemberIsTheNullObject() throws IOException {
    assertSame(ResolvedMember.NONE, bean().member("nope"));
  }

  @Test
  void aReadableHierarchyIsComplete() throws IOException {
    assertTrue(bean().complete());
  }

  @Test
  void aTypeWhoseOwnFileIsMissingIsNotComplete() throws IOException {
    TypeModel gone = ClassFileType.of("com.example.NotThere", testClasses());
    assertFalse(gone.complete());
    assertFalse(gone.member("anything").present());
  }

  // Review Focus #3
  @Test
  void aClassFileVersionAsmDoesNotKnowIsOpaqueRatherThanThrown(@TempDir Path tmp)
      throws IOException {
    byte[] real =
        Files.readAllBytes(
            Path.of("target", "test-classes", CfBean.class.getName().replace('.', '/') + ".class"));
    byte[] tooNew = real.clone();
    tooNew[6] = 0x00;
    tooNew[7] = 0x7F; // major version 127, far beyond any ASM release
    Path dir = tmp.resolve("classes");
    Path file = dir.resolve(CfBean.class.getName().replace('.', '/') + ".class");
    Files.createDirectories(file.getParent());
    Files.write(file, tooNew);
    try (ClassFileIndex index = ClassFileIndex.over(dir.toString())) {
      TypeModel type = ClassFileType.of(CfBean.class.getName(), index);
      assertFalse(type.complete(), "an unreadable class file must be opaque, not thrown");
      assertFalse(type.member("rows").present());
    }
  }

  // Review Focus #5
  @Test
  void aSupertypeTheJdkProvidesIsNotAMissingOne() throws IOException {
    // CfBase extends java.lang.Object, which no application classpath holds. If that counted as
    // an unreadable supertype, every type here would be incomplete and no_such_member -- the one
    // fatal code -- could never fire again.
    TypeModel base = ClassFileType.of(CfBase.class.getName(), testClasses());
    assertTrue(base.complete(), "java.lang.Object is provided by the platform, not the app");
    assertFalse(base.member("nope").present());
  }

  @Test
  void aSupertypeNeitherTheAppNorThePlatformHasMakesTheTypeIncomplete(@TempDir Path tmp)
      throws IOException {
    byte[] real =
        Files.readAllBytes(
            Path.of("target", "test-classes", CfBean.class.getName().replace('.', '/') + ".class"));
    Path dir = tmp.resolve("classes");
    Path file = dir.resolve(CfBean.class.getName().replace('.', '/') + ".class");
    Files.createDirectories(file.getParent());
    Files.write(file, real);
    try (ClassFileIndex index = ClassFileIndex.over(dir.toString())) {
      // CfBase is absent from this index and is not a platform class.
      TypeModel type = ClassFileType.of(CfBean.class.getName(), index);
      assertTrue(type.member("rows").present(), "its own members are still readable");
      assertFalse(type.complete(), "but its hierarchy was not fully visible");
    }
  }
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ClassFileTypeTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — compile error, `ClassFileType` does not exist.

- [ ] **Step 3: Implement it**

```java
package org.mojo.tools.bytecode.el;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.signature.SignatureReader;
import org.objectweb.asm.signature.SignatureVisitor;

/**
 * A type read from its class file rather than loaded.
 *
 * <p>A class file names its members as strings: a descriptor states a return type without anything
 * having to load it. That is what lets a bean whose supertype is absent still answer for the
 * members it declares itself.
 */
public final class ClassFileType implements TypeModel {

  private static final String VOID_RETURN = "void";
  private static final int ASM_API = Opcodes.ASM9;

  private final String binaryName;
  private final ClassFileIndex index;
  private final Map<String, MethodEntry> noArgMethods = new LinkedHashMap<>();
  private final List<String> supertypes = new ArrayList<>();
  private final boolean readable;

  private record MethodEntry(String descriptor, String signature) {}

  private ClassFileType(String binaryName, ClassFileIndex index) {
    this.binaryName = binaryName;
    this.index = index;
    this.readable = read();
  }

  public static TypeModel of(String binaryName, ClassFileIndex index) {
    return new ClassFileType(binaryName, index);
  }

  private boolean read() {
    byte[] bytes = index.bytesFor(binaryName);
    if (bytes.length == 0) return false;
    try {
      new ClassReader(bytes)
          .accept(
              new ClassVisitor(ASM_API) {
                @Override
                public void visit(
                    int version,
                    int access,
                    String name,
                    String signature,
                    String superName,
                    String[] interfaces) {
                  if (superName != null) supertypes.add(superName.replace('/', '.'));
                  for (String each : interfaces) supertypes.add(each.replace('/', '.'));
                }

                @Override
                public MethodVisitor visitMethod(
                    int access, String name, String descriptor, String signature,
                    String[] exceptions) {
                  if (descriptor.startsWith("()") && (access & Opcodes.ACC_PUBLIC) != 0) {
                    noArgMethods.putIfAbsent(name, new MethodEntry(descriptor, signature));
                  }
                  return null;
                }
              },
              ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
      return true;
    } catch (RuntimeException e) {
      // ASM refuses a major version it does not know. An unreadable class file is opaque, never
      // an error thrown out of the walk.
      return false;
    }
  }

  @Override
  public String name() {
    return binaryName;
  }

  @Override
  public boolean complete() {
    return readable && everySupertypeReadable(new LinkedHashSet<>());
  }

  @Override
  public ResolvedMember member(String property) {
    return memberIn(property, new LinkedHashSet<>());
  }

  private ResolvedMember memberIn(String property, Set<String> seen) {
    if (!readable || !seen.add(binaryName)) return ResolvedMember.NONE;
    for (String candidate : candidateNames(property)) {
      MethodEntry entry = noArgMethods.get(candidate);
      if (entry != null) return resolve(candidate, entry);
    }
    for (String supertype : supertypes) {
      if (providedByThePlatform(supertype)) continue;
      ClassFileType parent = new ClassFileType(supertype, index);
      ResolvedMember found = parent.memberIn(property, seen);
      if (found.present()) return found;
    }
    return ResolvedMember.NONE;
  }

  private boolean everySupertypeReadable(Set<String> seen) {
    if (!seen.add(binaryName)) return true;
    for (String supertype : supertypes) {
      if (providedByThePlatform(supertype)) continue;
      ClassFileType parent = new ClassFileType(supertype, index);
      if (!parent.readable || !parent.everySupertypeReadable(seen)) return false;
    }
    return true;
  }

  /**
   * Every class extends java.lang.Object, which no application classpath holds. A supertype the
   * platform can load is not a missing one -- treating it as missing would make every type
   * incomplete, and NO_SUCH_MEMBER could then never be claimed about anything.
   */
  private static boolean providedByThePlatform(String binaryName) {
    try {
      Class.forName(binaryName, false, ClassLoader.getPlatformClassLoader());
      return true;
    } catch (ClassNotFoundException | LinkageError e) {
      return false;
    }
  }

  /** The same get/is/bare-name rule the reflective path applies, so the two agree. */
  private List<String> candidateNames(String property) {
    String capitalised =
        property.isEmpty()
            ? property
            : Character.toUpperCase(property.charAt(0)) + property.substring(1);
    return List.of("get" + capitalised, "is" + capitalised, property);
  }

  private ResolvedMember resolve(String methodName, MethodEntry entry) {
    Type returnType = Type.getReturnType(entry.descriptor());
    boolean isVoid = returnType.getSort() == Type.VOID;
    String returnTypeName = isVoid ? VOID_RETURN : returnType.getClassName();
    String elementTypeName = elementTypeOf(entry.signature());
    return new ResolvedMember(
        binaryName,
        methodName,
        returnTypeName,
        isVoid ? OpaqueType.UNKNOWN : ClassFileType.of(returnTypeName, index),
        elementTypeName,
        elementTypeName.isEmpty()
            ? OpaqueType.UNKNOWN
            : ClassFileType.of(elementTypeName, index));
  }

  /** The last type argument of a generic return type: List&lt;T&gt;'s T, Map&lt;K,V&gt;'s V. */
  private String elementTypeOf(String signature) {
    if (signature == null) return "";
    List<String> arguments = new ArrayList<>();
    new SignatureReader(signature)
        .accept(
            new SignatureVisitor(ASM_API) {
              @Override
              public SignatureVisitor visitReturnType() {
                return new SignatureVisitor(ASM_API) {
                  @Override
                  public SignatureVisitor visitTypeArgument(char wildcard) {
                    return new SignatureVisitor(ASM_API) {
                      @Override
                      public void visitClassType(String name) {
                        arguments.add(name.replace('/', '.'));
                      }
                    };
                  }
                };
              }
            });
    return arguments.isEmpty() ? "" : arguments.get(arguments.size() - 1);
  }
}
```

- [ ] **Step 4: Run it to verify it passes**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=ClassFileTypeTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: PASS, 12 tests. Read the surefire report for the counts.

- [ ] **Step 5: Add the agreement test**

This is the mitigation for two paths answering one question — the shape that let a duplicated classifier drift before. Add to `ClassFileTypeTest`:

```java
  @Test
  void theTwoPathsAgreeOnTheSameBean() throws IOException {
    TypeModel reflected = ReflectedType.of(CfBean.class);
    TypeModel fromFile = bean();
    for (String property : List.of("rows", "inherited", "act", "ready", "plain", "title")) {
      ResolvedMember a = reflected.member(property);
      ResolvedMember b = fromFile.member(property);
      assertEquals(a.present(), b.present(), property);
      assertEquals(a.name(), b.name(), property);
      assertEquals(a.declaringClass(), b.declaringClass(), property);
      assertEquals(a.returnTypeName(), b.returnTypeName(), property);
      assertEquals(a.elementTypeName(), b.elementTypeName(), property);
    }
  }
```

- [ ] **Step 6: Run it, then the full suite, then commit**

Run: `cd java && mvn -q -pl bytecode-el -am test` then `bash run-all-tests.sh`
Expected: PASS both. If the agreement test fails, the two paths disagree — fix `ClassFileType` to match `ReflectedType`, which is authoritative.

```bash
git add java/bytecode-el/src
git commit -m "feat(bytecode-el): read a type's members from its class file

A class file states its members as strings, so a descriptor names a return type
without anything loading it. That is what lets a bean whose supertype is absent
answer for the members it declares itself.

Members come from the method table, the declarer is the file the member was
found in, element types come from the Signature attribute, and the supertype
walk covers interfaces as well as super_class. A class file ASM will not read --
a major version newer than it knows -- is opaque rather than thrown, and a
hierarchy naming itself terminates.

The agreement test is load-bearing: two paths answering one question is the
shape that let a duplicated classifier drift, so the reflective answer and the
class-file answer are asserted equal on the same bean."
```

---

### Task 4: `RescuingType` — the entire fallback decision, in one object

**Files:**
- Create: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/RescuingType.java`
- Create: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/RescuingTypeTest.java`

**Interfaces:**
- Consumes: `TypeModel`, `ResolvedMember` (Task 2).
- Produces: `RescuingType.of(TypeModel primary, TypeModel fallback)` → `TypeModel`.

- [ ] **Step 1: Write the failing test**

```java
package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class RescuingTypeTest {

  /** Stands in for reflection on a class the JVM will not hand over the members of. */
  private static final class Throwing implements TypeModel {
    private int calls = 0;

    @Override
    public String name() {
      return "com.example.Broken";
    }

    @Override
    public ResolvedMember member(String property) {
      calls++;
      throw new NoClassDefFoundError("com/example/Absent");
    }

    @Override
    public boolean complete() {
      return true;
    }
  }

  private static final class Answering implements TypeModel {
    @Override
    public String name() {
      return "com.example.Broken";
    }

    @Override
    public ResolvedMember member(String property) {
      return new ResolvedMember(
          "com.example.Broken",
          "getName",
          "java.lang.String",
          OpaqueType.UNKNOWN,
          "",
          OpaqueType.UNKNOWN);
    }

    @Override
    public boolean complete() {
      return true;
    }
  }

  @Test
  void aLinkageErrorFromThePrimaryIsAnsweredByTheFallback() {
    TypeModel rescuing = RescuingType.of(new Throwing(), new Answering());
    assertEquals("getName", rescuing.member("name").name());
  }

  @Test
  void theFallbackIsNotConsultedWhenThePrimaryAnswers() {
    TypeModel neverCalled =
        new TypeModel() {
          @Override
          public String name() {
            return "";
          }

          @Override
          public ResolvedMember member(String property) {
            throw new AssertionError("the fallback must not be consulted");
          }

          @Override
          public boolean complete() {
            return true;
          }
        };
    TypeModel rescuing = RescuingType.of(new Answering(), neverCalled);
    assertEquals("getName", rescuing.member("name").name());
  }

  @Test
  void completeIsFalseOnceTheFallbackIsInUse() {
    // The primary claims completeness; it could not actually look, so the pair must not.
    TypeModel rescuing = RescuingType.of(new Throwing(), new Answering());
    rescuing.member("name");
    assertFalse(rescuing.complete());
  }

  @Test
  void aPrimaryThatNeverFailedReportsItsOwnCompleteness() {
    assertTrue(RescuingType.of(new Answering(), new Answering()).complete());
  }

  @Test
  void theNameComesFromThePrimary() {
    assertEquals("com.example.Broken", RescuingType.of(new Throwing(), new Answering()).name());
  }
}
```

- [ ] **Step 2: Run it to verify it fails**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=RescuingTypeTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — compile error, `RescuingType` does not exist.

- [ ] **Step 3: Implement it**

```java
package org.mojo.tools.bytecode.el;

/**
 * Reflection first, the class file when reflection cannot answer.
 *
 * <p>The whole fallback decision lives here, so nothing else has to know that two ways of asking
 * exist. A LinkageError means the JVM refused the member list: an Error rather than an Exception,
 * so it passes through any catch that was written for exceptions.
 */
public final class RescuingType implements TypeModel {

  private final TypeModel primary;
  private final TypeModel fallback;
  private boolean rescued = false;

  private RescuingType(TypeModel primary, TypeModel fallback) {
    this.primary = primary;
    this.fallback = fallback;
  }

  public static TypeModel of(TypeModel primary, TypeModel fallback) {
    return new RescuingType(primary, fallback);
  }

  @Override
  public String name() {
    return primary.name();
  }

  @Override
  public ResolvedMember member(String property) {
    try {
      return primary.member(property);
    } catch (LinkageError e) {
      rescued = true;
      return fallback.member(property);
    }
  }

  /**
   * Once the fallback has been needed, this type is only as complete as the class files behind it.
   * The primary claims completeness because reflection normally sees everything -- but it could not
   * look, so the pair must not claim it did.
   */
  @Override
  public boolean complete() {
    return rescued ? fallback.complete() : primary.complete();
  }
}
```

- [ ] **Step 4: Run it to verify it passes**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=RescuingTypeTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: PASS, 5 tests.

- [ ] **Step 5: Commit**

```bash
cd java && mvn -q -pl bytecode-el -am test && cd ..
git add java/bytecode-el/src
git commit -m "feat(bytecode-el): isolate the fallback decision in RescuingType

Reflection first, the class file when reflection cannot answer, and nothing else
has to know two ways of asking exist. A LinkageError means the JVM refused the
member list -- an Error, so it passes through any catch written for exceptions,
which is how it used to end the run.

Once the fallback has been needed the pair stops claiming completeness: the
primary says it saw everything because reflection normally does, but it could
not look."
```

---

### Task 5: Wire it in, and count the three states

**Files:**
- Modify: `java/bytecode-el/src/main/java/org/mojo/tools/bytecode/el/ElPrecompute.java`
- Modify: `java/bytecode-el/src/test/java/org/mojo/tools/bytecode/el/MissingDependencyTest.java`
- Modify: `python/org/mojo/tools/j2ee/jspmap/jspmap.py`
- Modify: `python/j2ee/jspmap/tests/test_jspmap_el_engine.py`

**Interfaces:**
- Consumes: everything above.
- Produces: `metadata.beans_reflected`, `metadata.beans_read_from_class_file`, `metadata.beans_unreadable` replacing `metadata.bean_load_failures`; Python's abort moves onto `beans_unreadable`.

- [ ] **Step 1: Write the failing Java test**

Extend `MissingDependencyTest` — its `BlockingLoader` already builds the situation deterministically:

```java
  @Test
  void aCleanMemberIsRecoveredFromTheClassFile() throws Exception {
    try (ClassFileIndex index = ClassFileIndex.over(Path.of("target", "test-classes").toString())) {
      TypeModel rescuing =
          RescuingType.of(
              ReflectedType.of(
                  Class.forName(
                      NeedsAbsentType.class.getName(),
                      false,
                      new BlockingLoader(
                          AbsentType.class.getName(),
                          Set.of(NeedsAbsentType.class.getName())))),
              ClassFileType.of(NeedsAbsentType.class.getName(), index));
      ElResolution r =
          new ELMethodResolver(Map.of("broken", rescuing)).resolveChain("#{broken.name}");
      assertEquals(ElKind.VALUE, r.kind());
      assertEquals("getName", r.terminal().methodName());
    }
  }
```

Add `import java.nio.file.Path;` to that file.

- [ ] **Step 2: Run it to verify it fails**

Run: `cd java && mvn -q -pl bytecode-el -am test -Dtest=MissingDependencyTest -Dsurefire.failIfNoSpecifiedTests=false`
Expected: FAIL — the previous tests assert `UNRESOLVABLE_CLASS` for `#{broken.name}`; this one asserts it now resolves. Both cannot hold, which is the point: **update `evenACleanGetterOnThatBeanIsReported_notThrown` to assert the recovery instead**, since it encoded the loss this task removes. Keep `aMissingDependencyIsReported_notThrown` for `#{broken.thing}`, whose return type genuinely is absent.

- [ ] **Step 3: Build the registry with all three states**

In `ElPrecompute.run()`, replace the bean-loading block:

```java
      ClassFileIndex index = ClassFileIndex.over(appClasspath == null ? "" : appClasspath);
      ClassLoader beanLoader = buildBeanLoader();
      Map<String, TypeModel> beanClasses = new LinkedHashMap<>();
      int reflected = 0;
      int fromClassFile = 0;
      int unreadable = 0;
      for (var e : beanFqcns.entrySet()) {
        String fqcn = e.getValue();
        TypeModel fromFile = ClassFileType.of(fqcn, index);
        try {
          beanClasses.put(
              e.getKey(),
              RescuingType.of(ReflectedType.of(Class.forName(fqcn, true, beanLoader)), fromFile));
          reflected++;
        } catch (ClassNotFoundException | LinkageError ex) {
          // The load failed. Its own class file may still be readable -- a supertype absent from
          // the classpath is the common case, and the bean's own method table is intact.
          if (index.contains(fqcn)) {
            beanClasses.put(e.getKey(), fromFile);
            fromClassFile++;
          } else {
            beanClasses.put(e.getKey(), OpaqueType.named(fqcn));
            unreadable++;
          }
        }
      }
      System.err.printf(
          "Beans: %d reflected, %d read from class files, %d unreadable%n",
          reflected, fromClassFile, unreadable);
```

Every registered bean now has an entry, so an unreadable one reports `unresolvable_class` rather than `unknown_bean`.

In the metadata map, replace the `bean_load_failures` line with:

```java
      metadata.put("beans_reflected", reflected);
      metadata.put("beans_read_from_class_file", fromClassFile);
      metadata.put("beans_unreadable", unreadable);
```

- [ ] **Step 4: Run the module**

Run: `cd java && mvn -q -pl bytecode-el -am test`
Expected: PASS. `ElPrecomputeTest` asserts `bean_load_failures`; update those two assertions to `beans_reflected` and `beans_unreadable`.

- [ ] **Step 5: Write the failing Python test**

In `test_jspmap_el_engine.py`, replace `TestEveryBeanFailedToLoad`'s `_el` helper and assertions:

```python
    def _el(self, reflected, from_class_file, unreadable):
        return {
            "resolutions": {},
            "occurrences": [],
            "metadata": {
                "bean_count": reflected + from_class_file + unreadable,
                "beans_reflected": reflected,
                "beans_read_from_class_file": from_class_file,
                "beans_unreadable": unreadable,
            },
        }

    def test_error_mode_refuses_when_no_bean_is_readable(self, tmp_path):
        ws = _make_workspace(tmp_path)
        with pytest.raises(ValueError, match="bean class"):
            self._run(ws, self._el(0, 0, 40), "error")

    def test_a_bean_read_from_its_class_file_is_not_a_failure(self, tmp_path):
        ws = _make_workspace(tmp_path)
        result = self._run(ws, self._el(37, 3, 0), "error")
        assert result["metadata"]["beans_read_from_class_file"] == 3
        assert result["metadata"]["beans_unreadable"] == 0
```

- [ ] **Step 6: Run it to verify it fails**

Run: `cd python && uv run pytest j2ee/jspmap/tests/test_jspmap_el_engine.py::TestEveryBeanFailedToLoad -q`
Expected: FAIL — `jspmap` still reads `bean_load_failures`.

- [ ] **Step 7: Move the Python guard onto the new count**

In `jspmap.py`, replace the metadata propagation and the guard:

```python
    el_metadata = el_data.get("metadata", {})
    bean_count = el_metadata.get("bean_count", 0)
    beans_unreadable = el_metadata.get("beans_unreadable", 0)
    metadata["bean_count"] = bean_count
    metadata["beans_reflected"] = el_metadata.get("beans_reflected", 0)
    metadata["beans_read_from_class_file"] = el_metadata.get("beans_read_from_class_file", 0)
    metadata["beans_unreadable"] = beans_unreadable
    _assert_any_bean_is_readable(bean_count, beans_unreadable, classpath, on_unresolved)
```

and rename `_assert_any_bean_class_loaded` to `_assert_any_bean_is_readable`, taking `beans_unreadable` in place of `bean_load_failures`. Its docstring changes: a bean read from its class file is usable, so only `beans_unreadable` counts against the classpath.

- [ ] **Step 8: Run both suites**

Run: `cd python && uv run pytest j2ee/jspmap/tests -q` and `cd java && mvn -q -pl bytecode-el -am test`
Expected: PASS both.

- [ ] **Step 9: Verify the original crash end to end**

Rebuild the reproduction from the spec's Problem section: a bean whose getter returns a deleted type, and a second bean extending a deleted type.

```bash
# fixture: com.demo.DemoBean (getter returns MissingDep), com.demo.SubBean (extends MissingDep)
javac --release 21 -d classes src/com/demo/*.java && rm classes/com/demo/MissingDep.class
JBT_HOME=<repo> bash <repo>/scripts/bytecode.sh <repo>/test-fixtures/classes el-precompute \
  --bean-registry beans.json --jsps jsps --app-classpath ./classes --output out/el.json
jq -r '.resolutions | to_entries[] | "\(.key) -> \(.value.kind) \(.value.unresolved_reason)"' out/el.json
```

Expected: exit 0, and
```
#{demoBean.name}            -> value       none                  <- recovered
#{demoBean.things[0].label} -> value       none                  <- recovered via Signature
#{demoBean.thing.label}     -> unresolved  unresolvable_class    <- genuinely needs the absent type
#{subBean.own}              -> value       none                  <- rescued: superclass absent
```

- [ ] **Step 10: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add java/bytecode-el/src python/
git commit -m "feat(bytecode-el,jspmap): recover the members a missing supertype hid

Every registered bean now gets a registry entry: reflected when it loaded, read
from its class file when it did not but its own file is there, and opaque when
neither. A bean whose supertype is absent keeps all the members it declares
itself, and one that cannot be read at all stops reporting unknown_bean -- the
code for a dataTable var alias -- which was a wrong diagnostic rather than a
missing one.

bean_load_failures is replaced by three counts that add up, because once beans
are rescued the old number stops meaning 'beans we cannot use'. The abort in
--on-unresolved error moves onto beans_unreadable. Java and Python together,
since that metadata crosses the boundary."
```

---

### Task 6: Docs and end-to-end

**Files:**
- Modify: `docs/tools/jspmap.md`
- Create: `test-fixtures/src/com/example/app/ElDetachedBase.java`
- Modify: `test-fixtures/jsp/elkinds.jsp`, `test-fixtures/jsp/beans.json`, `test-fixtures/tests/test_jspmap_e2e.sh`

**Interfaces:**
- Consumes: everything above.
- Produces: nothing other tasks rely on.

- [ ] **Step 1: Build the e2e fixture**

`ElDetachedBase.java` is compiled into a jar which is then **withheld** from `--classpath`, so the e2e exercises a genuinely absent supertype rather than a simulated one.

```java
package com.example.app;

/** Compiled into a side jar that the e2e deliberately does not pass to --classpath. */
public class ElDetachedBase {

  public String getFromTheAbsentJar() {
    return "unreachable";
  }
}
```

Add to `ElFixture.java`:

```java
  /** Declared here; its SUPERCLASS lives in a jar the e2e withholds. */
  public String getStillReadable() {
    return "readable";
  }
```

and make `ElFixture` extend `ElDetachedBase` — its supertype is then absent at run time while `ElFixture.class` itself is present.

- [ ] **Step 2: Add the e2e assertions**

Append to `test_jspmap_e2e.sh`, before `report`:

```bash
# A bean whose SUPERCLASS is absent keeps the members it declares itself. Before the class-file
# fallback the whole bean was lost, and reported as unknown_bean -- the var-alias code.
assert_json_contains "$OUT/jspmap-default.json" \
    '[.calls[] | select(.to | contains("getStillReadable"))] | length > 0' \
    "a bean whose superclass is absent still grafts its own members"

assert_json_contains "$OUT/jspmap-default.json" \
    '.metadata.beans_read_from_class_file > 0' \
    "and it is counted as read from its class file, not as a failure"

assert_json_contains "$OUT/jspmap-default.json" \
    '[.metadata.unresolved_expressions[] | select(.reason_code == "unknown_bean")
      | select(.expression | contains("elFixture"))] | length == 0' \
    "a registered bean is never reported as an unregistered alias"
```

- [ ] **Step 3: Run the e2e**

Run: `bash test-fixtures/tests/test_jspmap_e2e.sh`
Expected: PASS, every assertion.

- [ ] **Step 4: Update the docs**

In `docs/tools/jspmap.md`, the `unresolvable_class` row becomes:

```markdown
| `unresolvable_class` | Neither reflection nor the class file could answer: the bean's own class file is absent from the classpath, or unreadable. A bean whose *supertype* is absent is not this — its own members resolve from its class file. | records | records |
```

Replace the `bean_load_failures` line in the metadata example with the three counts, and say which one means the classpath is wrong:

```json
"bean_count": 40,
"beans_reflected": 36,
"beans_read_from_class_file": 3,
"beans_unreadable": 1
```

- [ ] **Step 5: Run the full suite and commit**

Run: `bash run-all-tests.sh`

```bash
git add test-fixtures/ docs/tools/jspmap.md
git commit -m "test(e2e),docs: a bean whose superclass is absent keeps its own members

The e2e now compiles a base class into a side jar and withholds that jar from
--classpath, so the absent supertype is genuine rather than simulated, and
asserts the subclass still grafts the members it declares itself.

Documents what unresolvable_class now means -- neither reflection nor the class
file could answer -- and the three bean counts that replaced bean_load_failures."
```

---

## Self-Review

**Spec coverage.** Every section maps to a task: `ClassFileIndex` → 1; `TypeModel`/`ReflectedType` and the constructor change → 2; `ClassFileType`, supertype walk, `Signature` → 3; the fallback decision → 4; the three registry states, metadata and Python → 5; docs and e2e → 6. The spec's risk "a partial supertype walk must not misattribute a declarer" is covered by Task 3's `anInheritedMemberReportsTheSupertypeAsItsDeclarer` plus the agreement test; "ASM version versus class-file version" by Task 3's Review Focus #3 test; "two paths for one question" by the agreement test, called out as load-bearing in its own commit message.

**Deviation from the spec, deliberate.** The spec listed `UnreadableType`; this plan uses one `OpaqueType` for both that and `TypeModel.UNKNOWN`, since they differ only by name and both answer "no members, not complete". The spec's five units become six, splitting `RescuingType` out of the wiring — the repo owner asked for the rescue logic to be isolated and testable, and a decorator with its own test file is what that asks for.

**Type consistency.** `ResolvedMember(declaringClass, name, returnTypeName, returnType, elementTypeName, elementType)` is constructed in Tasks 2, 3 and 4 with those six fields in that order. `TypeModel` has exactly `name()`, `member(String)`, `complete()` in every task. `ClassFileIndex.bytesFor`/`contains`/`close` are used in Tasks 3 and 5 as Task 1 defines them. `RescuingType.of(primary, fallback)` is used in Task 5 as Task 4 defines it.

**Review Focus coverage.** #1 jar directories and resources → Task 1 `aJarsDirectoriesAndResourcesAreIgnored`; #2 classpath order → Task 1 `classpathOrderDecidesWhenTwoEntriesHoldTheSameClass`; #3 unknown major version → Task 3 `aClassFileVersionAsmDoesNotKnowIsOpaqueRatherThanThrown`; #4 interface-declared member → Task 3 `aMemberDeclaredOnAnInterfaceIsFound`; #5 platform-provided supertype → Task 3 `aSupertypeTheJdkProvidesIsNotAMissingOne`, with `aSupertypeNeitherTheAppNorThePlatformHasMakesTheTypeIncomplete` as its counterpart.

**A flaw this review caught, worth naming.** The first draft walked every supertype through the index, which would have marked *every* class-file-backed type incomplete, because `java.lang.Object` is never in an application classpath — and an always-incomplete type means `no_such_member` could never be claimed about anything again. That is the same shape as a gate that cannot fail, arrived at from the opposite direction. The platform check is the fix and both halves of it are tested.

**Known ordering constraint.** Task 5 changes assertions in `ElPrecomputeTest` and `MissingDependencyTest` that earlier tasks leave alone; Task 2 must not change any test, and an edited test there is a finding to report rather than absorb.
