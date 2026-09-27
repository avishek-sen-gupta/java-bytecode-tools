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

    /** Both forms exist, so which one wins is a real decision the two paths must share. */
    public String getMode() {
      return "getter";
    }

    public String mode() {
      return "bare";
    }
  }

  /** The compiled test classes, read as files rather than loaded. */
  private ClassFileIndex testClasses() throws IOException {
    return ClassFileIndex.over(Path.of("target", "test-classes").toString());
  }

  private TypeModel bean() throws IOException {
    return ClassFileType.of(CfBean.class.getName(), testClasses());
  }

  private Path classFileOf(Class<?> type) {
    return Path.of("target", "test-classes", type.getName().replace('.', '/') + ".class");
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
  void aGetterWinsOverABareMethodOfTheSameName() throws IOException {
    assertEquals("getMode", bean().member("mode").name());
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
    TypeModel base = ClassFileType.of(CfBase.class.getName(), testClasses());
    assertFalse(base.member("title").present(), "CfBase neither declares nor inherits it");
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
    byte[] tooNew = Files.readAllBytes(classFileOf(CfBean.class)).clone();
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
    // CfBase extends java.lang.Object, which no application classpath holds. If that counted as an
    // unreadable supertype, every type here would be incomplete and no_such_member -- the one fatal
    // code -- could never fire again.
    TypeModel base = ClassFileType.of(CfBase.class.getName(), testClasses());
    assertTrue(base.complete(), "java.lang.Object is provided by the platform, not the app");
    assertFalse(base.member("nope").present());
  }

  @Test
  void aSupertypeNeitherTheAppNorThePlatformHasMakesTheTypeIncomplete(@TempDir Path tmp)
      throws IOException {
    Path dir = tmp.resolve("classes");
    Path file = dir.resolve(CfBean.class.getName().replace('.', '/') + ".class");
    Files.createDirectories(file.getParent());
    Files.write(file, Files.readAllBytes(classFileOf(CfBean.class)));
    try (ClassFileIndex index = ClassFileIndex.over(dir.toString())) {
      // CfBase is absent from this index and is not a platform class.
      TypeModel type = ClassFileType.of(CfBean.class.getName(), index);
      assertTrue(type.member("rows").present(), "its own members are still readable");
      assertFalse(type.complete(), "but its hierarchy was not fully visible");
    }
  }

  @Test
  void theTwoPathsAgreeOnTheSameBean() throws IOException {
    TypeModel reflected = ReflectedType.of(CfBean.class);
    TypeModel fromFile = bean();
    for (String property : List.of("rows", "inherited", "act", "ready", "plain", "title", "mode")) {
      ResolvedMember a = reflected.member(property);
      ResolvedMember b = fromFile.member(property);
      assertEquals(a.present(), b.present(), property);
      assertEquals(a.name(), b.name(), property);
      assertEquals(a.declaringClass(), b.declaringClass(), property);
      assertEquals(a.returnTypeName(), b.returnTypeName(), property);
      assertEquals(a.elementTypeName(), b.elementTypeName(), property);
    }
  }
}
