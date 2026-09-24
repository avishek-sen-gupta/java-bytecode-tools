package org.mojo.tools.sourcecfg;

import com.sun.source.tree.ClassTree;
import com.sun.source.util.TreePathScanner;
import com.sun.source.util.Trees;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import javax.lang.model.element.ElementKind;
import javax.lang.model.element.Modifier;
import javax.lang.model.element.TypeElement;
import javax.lang.model.type.TypeKind;
import javax.lang.model.type.TypeMirror;
import javax.lang.model.util.Types;

/** For every type, the concrete classes declared in source that are its subtypes. */
public final class HierarchyIndex {
  private static final Set<ElementKind> CONCRETE_KINDS =
      Set.of(ElementKind.CLASS, ElementKind.ENUM, ElementKind.RECORD);

  private final Types types;
  private final SignatureNamer namer;
  private final Set<String> sourceTypes;
  private final Map<String, List<TypeElement>> concreteSubtypes;

  public HierarchyIndex(AttributedSources sources, SignatureNamer namer) {
    this.types = sources.types();
    this.namer = namer;
    List<TypeElement> declared = declaredTypes(sources.trees(), sources);
    this.sourceTypes =
        declared.stream().map(namer::binaryName).collect(Collectors.toUnmodifiableSet());
    this.concreteSubtypes =
        declared.stream()
            .filter(this::isConcrete)
            .flatMap(c -> supertypeNames(c.asType()).stream().map(s -> Map.entry(s, c)))
            .collect(
                Collectors.groupingBy(
                    Map.Entry::getKey,
                    Collectors.collectingAndThen(
                        Collectors.mapping(
                            Map.Entry::getValue, Collectors.toCollection(LinkedHashSet::new)),
                        List::copyOf)));
  }

  public List<TypeElement> concreteSubtypesOf(TypeMirror type) {
    return isDeclared(type)
        ? concreteSubtypes.getOrDefault(namer.typeName(type), List.of())
        : List.of();
  }

  public boolean declaredInSource(TypeMirror type) {
    return isDeclared(type) && sourceTypes.contains(namer.typeName(type));
  }

  private boolean isDeclared(TypeMirror type) {
    return types.erasure(type).getKind() == TypeKind.DECLARED;
  }

  private boolean isConcrete(TypeElement type) {
    return CONCRETE_KINDS.contains(type.getKind())
        && !type.getModifiers().contains(Modifier.ABSTRACT);
  }

  private Set<String> supertypeNames(TypeMirror type) {
    Set<String> seen = new LinkedHashSet<>();
    collectSupertypes(type, seen);
    return seen;
  }

  /** Visits each supertype once: interface diamonds make the path count exponential in depth. */
  private void collectSupertypes(TypeMirror type, Set<String> seen) {
    if (seen.add(namer.typeName(type))) {
      types.directSupertypes(type).forEach(s -> collectSupertypes(s, seen));
    }
  }

  private List<TypeElement> declaredTypes(Trees trees, AttributedSources sources) {
    List<TypeElement> found = new ArrayList<>();
    sources
        .units()
        .forEach(
            unit ->
                new TreePathScanner<Void, Void>() {
                  @Override
                  public Void visitClass(ClassTree tree, Void unused) {
                    if (sources.entered(getCurrentPath())) {
                      found.add((TypeElement) trees.getElement(getCurrentPath()));
                    }
                    return super.visitClass(tree, unused);
                  }
                }.scan(unit, null));
    return List.copyOf(found);
  }
}
