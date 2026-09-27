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

  // --- shapes the binding walk has to handle, none of which were covered ---

  public interface Carrier<T> {
    T getCarried();
  }

  public interface StringCarrier extends Carrier<Payload> {}

  public static class ViaInterface implements StringCarrier {
    @Override
    public Payload getCarried() {
      return null;
    }
  }

  /** Forwards its parameter through an intermediate class: the env.getOrDefault line. */
  public static class Middle<X> extends Base<X> {}

  public static class Bottom extends Middle<Payload> {}

  public static class Wild {
    public List<? extends Payload> getBounded() {
      return List.of();
    }
  }

  public static class Arrays2<T> {
    public T[] getMany2() {
      return null;
    }
  }

  public static class ConcreteArray extends Arrays2<Payload> {}

  @SuppressWarnings("rawtypes")
  public static class RawSub extends Base {}

  @Test
  void typeVariable_boundThroughAnInterfaceChain() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveReturnType(
            ViaInterface.class, m(ViaInterface.class, "getCarried")),
        "T is bound by StringCarrier extends Carrier<Payload>");
  }

  @Test
  void typeVariable_forwardedThroughAnIntermediateClass() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveReturnType(Bottom.class, m(Bottom.class, "getPayload")),
        "Bottom -> Middle<Payload> -> Base<X>: X must follow through to Payload");
  }

  @Test
  void elementType_forwardedThroughAnIntermediateClass() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveElementType(Bottom.class, m(Bottom.class, "getMany")));
  }

  @Test
  void wildcardElementType_resolvesToItsUpperBound() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveElementType(Wild.class, m(Wild.class, "getBounded")));
  }

  @Test
  void genericArrayElementType_resolves() throws Exception {
    assertEquals(
        Payload.class,
        GenericTypeResolver.resolveElementType(
            ConcreteArray.class, m(ConcreteArray.class, "getMany2")),
        "T[] with T bound to Payload is indexable as Payload");
  }

  @Test
  void rawSubclass_fallsBackToTheErasedType() throws Exception {
    assertEquals(
        Object.class,
        GenericTypeResolver.resolveReturnType(RawSub.class, m(RawSub.class, "getPayload")),
        "no binding exists, so the erased return type stands rather than null");
  }
}
