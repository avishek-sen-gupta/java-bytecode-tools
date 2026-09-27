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

  /** Extends a JDK type: its members are reachable only through the platform loader. */
  public static class PlatformHeir extends java.util.Date {
    public String getOwn() {
      return "";
    }
  }

  public static class Shapes {
    public List<java.util.Map<String, Row>> getListOfMaps() {
      return List.of();
    }

    public java.util.Map<String, List<Row>> getMapOfLists() {
      return java.util.Map.of();
    }

    public Row[] getArray() {
      return null;
    }

    /** Introspector prefers isFlag for a boolean even though getFlag exists. */
    public boolean isFlag() {
      return true;
    }

    public boolean getFlag() {
      return true;
    }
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

  // C1: a member inherited from a JDK supertype is reachable, and a hierarchy that was not fully
  // searched must never let NO_SUCH_MEMBER -- the one fatal code -- be claimed.
  @Test
  void aMemberInheritedFromAPlatformSupertypeIsFound() throws IOException {
    TypeModel heir = ClassFileType.of(PlatformHeir.class.getName(), testClasses());
    assertTrue(heir.member("own").present());
    assertEquals(
        "getTime",
        heir.member("time").name(),
        "getTime is declared on java.util.Date, which only the platform loader has");
  }

  @Test
  void aTypeWithAPlatformSupertypeIsStillComplete() throws IOException {
    assertTrue(ClassFileType.of(PlatformHeir.class.getName(), testClasses()).complete());
  }

  // C2: only TOP-LEVEL type arguments count, and which one depends on the raw type.
  @Test
  void aNestedGenericReportsTheOuterElementType() throws IOException {
    TypeModel shapes = ClassFileType.of(Shapes.class.getName(), testClasses());
    assertEquals("java.util.Map", shapes.member("listOfMaps").elementTypeName());
    assertEquals("java.util.List", shapes.member("mapOfLists").elementTypeName());
  }

  // I6: an array's element type is its component, and the type name matches what reflection emits.
  @Test
  void anArrayReportsItsComponentAndTheSameTypeNameAsReflection() throws IOException {
    ResolvedMember fromFile =
        ClassFileType.of(Shapes.class.getName(), testClasses()).member("array");
    ResolvedMember reflected = ReflectedType.of(Shapes.class).member("array");
    assertEquals(Row.class.getName(), fromFile.elementTypeName());
    assertEquals(reflected.returnTypeName(), fromFile.returnTypeName());
  }

  // I5: Introspector prefers isX for a boolean; the two paths must bind the same method.
  @Test
  void aBooleanPrefersItsIsGetter() throws IOException {
    assertEquals(
        "isFlag", ClassFileType.of(Shapes.class.getName(), testClasses()).member("flag").name());
  }

  // The one fatal code was only ever asserted against a reflective registry. A class-file-backed
  // bean must still be able to reach it, or nothing can ever be called a typo again.
  @Test
  void aClassFileBackedBeanStillReachesTheOneFatalCode() throws IOException {
    ElResolution r =
        new ELMethodResolver(
                java.util.Map.of("bean", ClassFileType.of(CfBean.class.getName(), testClasses())))
            .resolveChain("#{bean.definitelyNotThere}");
    assertEquals(ElKind.UNRESOLVED, r.kind());
    assertEquals(
        UnresolvedReason.NO_SUCH_MEMBER,
        r.reason(),
        "the whole hierarchy was readable, so absence is a real absence");
  }

  @Test
  void theTwoPathsAgreeOnTheShapesThatDiffer() throws IOException {
    TypeModel reflected = ReflectedType.of(Shapes.class);
    TypeModel fromFile = ClassFileType.of(Shapes.class.getName(), testClasses());
    for (String property : List.of("listOfMaps", "mapOfLists", "array", "flag")) {
      ResolvedMember a = reflected.member(property);
      ResolvedMember b = fromFile.member(property);
      assertEquals(a.name(), b.name(), property);
      assertEquals(a.returnTypeName(), b.returnTypeName(), property);
      assertEquals(a.elementTypeName(), b.elementTypeName(), property);
      assertEquals(a.declaringClass(), b.declaringClass(), property);
    }
  }
}
