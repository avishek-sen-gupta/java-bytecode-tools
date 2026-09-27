package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import org.junit.jupiter.api.Test;

class RescuingTypeTest {

  /** Stands in for reflection on a class the JVM will not hand over the members of. */
  private static final class Throwing implements TypeModel {
    @Override
    public String name() {
      return "com.example.Broken";
    }

    @Override
    public ResolvedMember member(String property) {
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

  /**
   * A generic signature naming an absent type throws this rather than a LinkageError, because
   * erasure means the method itself links fine. List&lt;SomeDto&gt; with the DTO jar missing is the
   * commonest incomplete-classpath shape there is.
   */
  private static final class TypeNotPresent implements TypeModel {
    @Override
    public String name() {
      return "com.example.Broken";
    }

    @Override
    public ResolvedMember member(String property) {
      throw new TypeNotPresentException("com.example.Absent", null);
    }

    @Override
    public boolean complete() {
      return true;
    }
  }

  @Test
  void aTypeNotPresentExceptionIsAnsweredByTheFallbackToo() {
    TypeModel rescuing = RescuingType.of(new TypeNotPresent(), new Answering());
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
    TypeModel fallbackThatCannotSeeEverything =
        new TypeModel() {
          @Override
          public String name() {
            return "com.example.Broken";
          }

          @Override
          public ResolvedMember member(String property) {
            return ResolvedMember.NONE;
          }

          @Override
          public boolean complete() {
            return false;
          }
        };
    TypeModel rescuing = RescuingType.of(new Throwing(), fallbackThatCannotSeeEverything);
    rescuing.member("name");
    assertFalse(rescuing.complete(), "the primary claims completeness but could not look");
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
