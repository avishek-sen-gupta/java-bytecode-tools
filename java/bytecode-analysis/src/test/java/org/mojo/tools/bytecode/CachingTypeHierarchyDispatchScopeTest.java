package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Optional;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.stream.Stream;
import org.junit.jupiter.api.Test;
import sootup.core.typehierarchy.TypeHierarchy;
import sootup.core.types.ClassType;
import sootup.java.core.JavaIdentifierFactory;

/**
 * Dispatch scoping: with prefixes given, {@code subtypesOf} answers EMPTY for a receiver type
 * outside them, WITHOUT walking the delegate's graph at all.
 *
 * <p>Not walking is the whole point. CHA's cost is the sum of subtype-set sizes over call sites and
 * the enormous sets are library-rooted ({@code java.io.Serializable} resolves five figures on a
 * classpath with an application server on it), so the saving has to happen before the traversal — a
 * cache in front of it cannot help the first call, and the first call is what costs.
 */
class CachingTypeHierarchyDispatchScopeTest {

  private static final String PROJECT = "com.example.app";
  private static final String OTHER_PROJECT = "com.example.other";

  private static ClassType classType(String fqn) {
    return JavaIdentifierFactory.getInstance().getClassType(fqn);
  }

  private final ClassType projectIface = classType(PROJECT + ".Dao");
  private final ClassType projectImpl = classType(PROJECT + ".DaoImpl");
  private final ClassType otherProjectIface = classType(OTHER_PROJECT + ".Service");
  private final ClassType librarySerializable = classType("java.io.Serializable");

  /**
   * Answers one subtype for anything but that subtype itself, and counts the graph edges walked.
   * {@link CachingTypeHierarchy} builds its own traversal out of {@code directSubtypesOf}, so that
   * is where the delegate's cost shows up.
   */
  private class RecordingTypeHierarchy implements TypeHierarchy {
    final AtomicInteger edgesWalked = new AtomicInteger();

    @Override
    public Stream<ClassType> directSubtypesOf(ClassType type) {
      edgesWalked.incrementAndGet();
      return type.equals(projectImpl) ? Stream.empty() : Stream.of(projectImpl);
    }

    @Override
    public Stream<ClassType> subtypesOf(ClassType type) {
      throw new UnsupportedOperationException("the wrapper must not delegate this");
    }

    @Override
    public Stream<ClassType> implementersOf(ClassType interfaceType) {
      return Stream.empty();
    }

    @Override
    public Stream<ClassType> subclassesOf(ClassType classType) {
      return Stream.empty();
    }

    @Override
    public Stream<ClassType> implementedInterfacesOf(ClassType type) {
      return Stream.empty();
    }

    @Override
    public Optional<ClassType> superClassOf(ClassType classType) {
      return Optional.empty();
    }

    @Override
    public Stream<ClassType> directlyImplementedInterfacesOf(ClassType type) {
      return Stream.empty();
    }

    @Override
    public boolean isInterface(ClassType type) {
      return true;
    }

    @Override
    public Stream<ClassType> directlyExtendedInterfacesOf(ClassType type) {
      return Stream.empty();
    }

    @Override
    public boolean contains(ClassType type) {
      return true;
    }

    @Override
    public java.util.Collection<ClassType> getLowestCommonAncestors(ClassType a, ClassType b) {
      return java.util.List.of();
    }
  }

  @Test
  void anOutOfScopeTypeExpandsToNothingAndTheGraphIsNeverWalked() {
    RecordingTypeHierarchy delegate = new RecordingTypeHierarchy();
    var hierarchy = new CachingTypeHierarchy(delegate, List.of(PROJECT));

    assertEquals(List.of(), hierarchy.subtypesOf(librarySerializable).toList());
    assertEquals(
        0,
        delegate.edgesWalked.get(),
        "the saving is in not walking: a cache cannot help the first call, and that is the costly"
            + " one");
  }

  @Test
  void anInScopeTypeIsExpandedAsBefore() {
    RecordingTypeHierarchy delegate = new RecordingTypeHierarchy();
    var hierarchy = new CachingTypeHierarchy(delegate, List.of(PROJECT));

    assertEquals(List.of(projectImpl), hierarchy.subtypesOf(projectIface).toList());
    assertTrue(delegate.edgesWalked.get() > 0);
  }

  @Test
  void anInScopeTypeIsStillCached() {
    RecordingTypeHierarchy delegate = new RecordingTypeHierarchy();
    var hierarchy = new CachingTypeHierarchy(delegate, List.of(PROJECT));

    hierarchy.subtypesOf(projectIface).toList();
    int afterFirst = delegate.edgesWalked.get();
    hierarchy.subtypesOf(projectIface).toList();

    assertEquals(afterFirst, delegate.edgesWalked.get(), "second ask must come from the cache");
  }

  @Test
  void everyGivenPrefixIsInScope() {
    RecordingTypeHierarchy delegate = new RecordingTypeHierarchy();
    var hierarchy = new CachingTypeHierarchy(delegate, List.of(PROJECT, OTHER_PROJECT));

    assertEquals(List.of(projectImpl), hierarchy.subtypesOf(projectIface).toList());
    assertEquals(List.of(projectImpl), hierarchy.subtypesOf(otherProjectIface).toList());
  }

  @Test
  void noPrefixesMeansUnrestricted() {
    RecordingTypeHierarchy delegate = new RecordingTypeHierarchy();
    var hierarchy = new CachingTypeHierarchy(delegate);

    assertEquals(
        List.of(projectImpl),
        hierarchy.subtypesOf(librarySerializable).toList(),
        "without prefixes the caller has declared the whole classpath to be the project");
  }

  @Test
  void scopingIsByPrefixNotByPackageEquality() {
    RecordingTypeHierarchy delegate = new RecordingTypeHierarchy();
    var hierarchy = new CachingTypeHierarchy(delegate, List.of(PROJECT));

    assertEquals(
        List.of(projectImpl),
        hierarchy.subtypesOf(classType(PROJECT + ".dao.nested.Deep")).toList(),
        "a subpackage of a project prefix is project code");
  }

  @Test
  void anOutOfScopeCallIsCountedButIsNeitherAHitNorAMiss() {
    RecordingTypeHierarchy delegate = new RecordingTypeHierarchy();
    var hierarchy = new CachingTypeHierarchy(delegate, List.of(PROJECT));

    hierarchy.subtypesOf(librarySerializable).toList();
    hierarchy.subtypesOf(librarySerializable).toList();

    assertEquals(2, hierarchy.totalCalls(), "the call happened and the progress log must see it");
    assertEquals(
        0,
        hierarchy.cacheHits(),
        "but it was answered by the scope check, so counting it as a hit would overstate the"
            + " cache");
  }
}
