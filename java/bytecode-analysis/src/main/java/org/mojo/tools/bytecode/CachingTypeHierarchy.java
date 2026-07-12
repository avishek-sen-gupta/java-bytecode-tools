package org.mojo.tools.bytecode;

import java.util.Collection;
import java.util.List;
import java.util.Optional;
import java.util.concurrent.ConcurrentHashMap;
import java.util.stream.Stream;
import sootup.core.typehierarchy.TypeHierarchy;
import sootup.core.types.ClassType;

/**
 * Wraps a {@link TypeHierarchy} and memoizes {@link #subtypesOf(ClassType)} results.
 *
 * <p>SootUp's {@code ViewTypeHierarchy.subtypesOf} re-walks its type graph on every call with no
 * result cache. CHA's {@code resolveCall} calls it once per call site, so an interface with many
 * call sites (common in DI-heavy codebases) pays the full subtype-walk cost repeatedly for the same
 * target. {@code subtypesOf} is a pure function of the wrapped hierarchy's graph and the given
 * {@link ClassType}, so caching by {@link ClassType} is safe. Every other method delegates
 * uncached.
 */
public class CachingTypeHierarchy implements TypeHierarchy {

  private final TypeHierarchy delegate;
  private final ConcurrentHashMap<ClassType, List<ClassType>> subtypesCache =
      new ConcurrentHashMap<>();

  public CachingTypeHierarchy(TypeHierarchy delegate) {
    this.delegate = delegate;
  }

  @Override
  public Stream<ClassType> subtypesOf(ClassType type) {
    return subtypesCache.computeIfAbsent(type, t -> delegate.subtypesOf(t).toList()).stream();
  }

  @Override
  public Stream<ClassType> implementersOf(ClassType interfaceType) {
    return delegate.implementersOf(interfaceType);
  }

  @Override
  public Stream<ClassType> subclassesOf(ClassType classType) {
    return delegate.subclassesOf(classType);
  }

  @Override
  public Stream<ClassType> implementedInterfacesOf(ClassType type) {
    return delegate.implementedInterfacesOf(type);
  }

  @Override
  public Stream<ClassType> directSubtypesOf(ClassType type) {
    return delegate.directSubtypesOf(type);
  }

  @Override
  public Optional<ClassType> superClassOf(ClassType classType) {
    return delegate.superClassOf(classType);
  }

  @Override
  public Stream<ClassType> directlyImplementedInterfacesOf(ClassType type) {
    return delegate.directlyImplementedInterfacesOf(type);
  }

  @Override
  public boolean isInterface(ClassType type) {
    return delegate.isInterface(type);
  }

  @Override
  public Stream<ClassType> directlyExtendedInterfacesOf(ClassType type) {
    return delegate.directlyExtendedInterfacesOf(type);
  }

  @Override
  public boolean contains(ClassType type) {
    return delegate.contains(type);
  }

  @Override
  public Collection<ClassType> getLowestCommonAncestors(ClassType a, ClassType b) {
    return delegate.getLowestCommonAncestors(a, b);
  }
}
