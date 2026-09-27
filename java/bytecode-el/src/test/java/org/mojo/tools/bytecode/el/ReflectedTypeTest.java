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
