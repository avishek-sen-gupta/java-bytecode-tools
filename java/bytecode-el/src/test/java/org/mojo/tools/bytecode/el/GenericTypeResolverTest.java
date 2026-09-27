package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.lang.reflect.Method;
import java.util.List;
import java.util.Map;
import org.junit.jupiter.api.Test;

class GenericTypeResolverTest {

  public static class Payload {
    public int getSize() {
      return 0;
    }
  }

  public static class Base<T> {
    public T getPayload() {
      return null;
    }

    public List<T> getMany() {
      return List.of();
    }
  }

  public static class Sub extends Base<Payload> {}

  public static class Holder {
    public Map<String, Payload> getIndex() {
      return Map.of();
    }
  }

  private Method m(Class<?> c, String name) throws Exception {
    return c.getMethod(name);
  }

  @Test
  void returnType_substitutesATypeVariableFromTheConcreteSuperclass() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveReturnType(Sub.class, m(Sub.class, "getPayload")),
        "T is bound to Payload by 'Sub extends Base<Payload>'");
  }

  @Test
  void elementType_substitutesATypeVariableInsideACollection() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveElementType(Sub.class, m(Sub.class, "getMany")),
        "List<T> where T is bound to Payload");
  }

  @Test
  void elementType_ofAMapIsTheValueType() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveElementType(Holder.class, m(Holder.class, "getIndex")));
  }

  @Test
  void returnType_ofAnOrdinaryGetterIsUnchanged() throws Exception {
    assertEquals(
        int.class,
        GenericTypeResolver.resolveReturnType(Payload.class, m(Payload.class, "getSize")));
  }

  @Test
  void elementType_ofANonCollectionIsNull() throws Exception {
    assertNull(GenericTypeResolver.resolveElementType(Payload.class, m(Payload.class, "getSize")));
  }
}
