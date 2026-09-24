package org.mojo.tools.sourcecfg;

import com.sun.source.tree.BlockTree;
import com.sun.source.tree.ClassTree;
import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.tree.ExpressionStatementTree;
import com.sun.source.tree.IdentifierTree;
import com.sun.source.tree.MethodInvocationTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.tree.StatementTree;
import com.sun.source.tree.VariableTree;
import com.sun.source.util.TreePath;
import com.sun.source.util.TreePathScanner;
import com.sun.source.util.Trees;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import javax.lang.model.element.ElementKind;
import javax.lang.model.element.ExecutableElement;
import javax.lang.model.element.Modifier;
import javax.lang.model.element.TypeElement;
import javax.lang.model.element.VariableElement;

/** Every body-bearing declaration in the attributed sources, keyed by JVM signature. */
public final class DeclarationIndex {
  private static final String CLASS_INITIALIZER = "<clinit>";
  private static final String THIS = "this";
  private static final String SIGNATURE_PREFIX = "<";
  private static final char METHOD_SEPARATOR = '#';

  private final Trees trees;
  private final SignatureNamer namer;
  private final Map<String, Declaration> bySignature;
  private final List<String> unenteredClasses;
  private final AttributedSources sources;

  public DeclarationIndex(AttributedSources sources, SignatureNamer namer) {
    this.trees = sources.trees();
    this.namer = namer;
    this.sources = sources;
    List<TreePath> classes = sources.units().stream().flatMap(this::classesIn).toList();
    this.unenteredClasses = classes.stream().filter(c -> !entered(c)).map(this::describe).toList();
    this.bySignature =
        classes.stream()
            .filter(this::entered)
            .flatMap(c -> declarationsOf(c.getCompilationUnit(), c))
            .collect(
                Collectors.collectingAndThen(
                    Collectors.toMap(
                        d -> d.signature().value(),
                        Function.identity(),
                        (first, second) -> first,
                        LinkedHashMap::new),
                    Collections::unmodifiableMap));
  }

  public Map<String, Declaration> bySignature() {
    return bySignature;
  }

  /**
   * Classes javac never gave symbols to — e.g. the second copy of a duplicate class — as "fqcn
   * (path)". Only possible with compile errors; they are left out of the index.
   */
  public List<String> unenteredClasses() {
    return unenteredClasses;
  }

  public Declaration root(String spec) {
    List<Declaration> matches =
        spec.startsWith(SIGNATURE_PREFIX)
            ? Optional.ofNullable(bySignature.get(spec)).stream().toList()
            : byOwnerAndName(spec);
    if (matches.isEmpty()) {
      throw new RootSpecException("no method with source matches --root " + spec);
    }
    if (matches.size() > 1) {
      throw new RootSpecException(
          "--root "
              + spec
              + " is overloaded; pass one of these signatures:\n"
              + matches.stream()
                  .map(d -> "  " + d.signature().value())
                  .sorted()
                  .collect(Collectors.joining("\n")));
    }
    return matches.get(0);
  }

  private List<Declaration> byOwnerAndName(String spec) {
    int split = spec.lastIndexOf(METHOD_SEPARATOR);
    String owner = spec.substring(0, Math.max(split, 0));
    String name = spec.substring(split + 1);
    return bySignature.values().stream()
        .filter(d -> d.owner().equals(owner) && d.name().equals(name))
        .toList();
  }

  private Stream<TreePath> classesIn(CompilationUnitTree unit) {
    List<TreePath> classes = new ArrayList<>();
    new TreePathScanner<Void, Void>() {
      @Override
      public Void visitClass(ClassTree tree, Void unused) {
        classes.add(getCurrentPath());
        return super.visitClass(tree, unused);
      }
    }.scan(unit, null);
    return classes.stream();
  }

  private boolean entered(TreePath classPath) {
    return sources.entered(classPath);
  }

  private String describe(TreePath classPath) {
    String pkg =
        Optional.ofNullable(classPath.getCompilationUnit().getPackageName())
            .map(p -> p + ".")
            .orElse("");
    return pkg
        + ((ClassTree) classPath.getLeaf()).getSimpleName()
        + " ("
        + Path.of(classPath.getCompilationUnit().getSourceFile().toUri())
        + ")";
  }

  private Stream<Declaration> declarationsOf(CompilationUnitTree unit, TreePath classPath) {
    ClassTree type = (ClassTree) classPath.getLeaf();
    Stream<Declaration> methods =
        type.getMembers().stream()
            .filter(MethodTree.class::isInstance)
            .filter(m -> Optional.ofNullable(((MethodTree) m).getBody()).isPresent())
            .map(m -> method(unit, new TreePath(classPath, m), classPath));
    List<TreePath> statics = initializers(classPath, true);
    TypeElement element = (TypeElement) trees.getElement(classPath);
    Stream<Declaration> classInitializer =
        statics.isEmpty()
            ? Stream.empty()
            : Stream.of(
                new Declaration(
                    namer.classInitializer(element),
                    DeclarationKind.CLASS_INITIALIZER,
                    namer.binaryName(element),
                    CLASS_INITIALIZER,
                    unit,
                    classPath,
                    statics));
    return Stream.concat(methods, classInitializer);
  }

  private Declaration method(CompilationUnitTree unit, TreePath methodPath, TreePath classPath) {
    ExecutableElement element = (ExecutableElement) trees.getElement(methodPath);
    boolean constructor = element.getKind() == ElementKind.CONSTRUCTOR;
    List<TreePath> prelude =
        constructor && !delegatesToThis((MethodTree) methodPath.getLeaf())
            ? initializers(classPath, false)
            : List.of();
    return new Declaration(
        namer.of(element),
        constructor ? DeclarationKind.CONSTRUCTOR : DeclarationKind.METHOD,
        namer.binaryName((TypeElement) element.getEnclosingElement()),
        element.getSimpleName().toString(),
        unit,
        methodPath,
        prelude);
  }

  private List<TreePath> initializers(TreePath classPath, boolean statics) {
    return ((ClassTree) classPath.getLeaf())
        .getMembers().stream()
            .map(m -> new TreePath(classPath, m))
            .filter(m -> isInitializer(m, statics))
            .toList();
  }

  private boolean isInitializer(TreePath member, boolean statics) {
    return switch (member.getLeaf()) {
      case BlockTree block -> block.isStatic() == statics;
      case VariableTree field ->
          Optional.ofNullable(field.getInitializer()).isPresent()
              && isStatic(member) == statics
              && !(statics && isConstant(member));
      default -> false;
    };
  }

  private boolean isStatic(TreePath member) {
    return trees.getElement(member).getModifiers().contains(Modifier.STATIC);
  }

  private boolean isConstant(TreePath field) {
    return Optional.ofNullable(((VariableElement) trees.getElement(field)).getConstantValue())
        .isPresent();
  }

  private boolean delegatesToThis(MethodTree constructor) {
    List<? extends StatementTree> statements = constructor.getBody().getStatements();
    return !statements.isEmpty()
        && statements.get(0) instanceof ExpressionStatementTree statement
        && statement.getExpression() instanceof MethodInvocationTree call
        && call.getMethodSelect() instanceof IdentifierTree name
        && name.getName().contentEquals(THIS);
  }
}
