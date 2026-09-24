package org.mojo.tools.sourcecfg;

import com.sun.source.tree.ClassTree;
import com.sun.source.tree.ExpressionTree;
import com.sun.source.tree.IdentifierTree;
import com.sun.source.tree.LambdaExpressionTree;
import com.sun.source.tree.MemberReferenceTree;
import com.sun.source.tree.MemberSelectTree;
import com.sun.source.tree.MethodInvocationTree;
import com.sun.source.tree.NewClassTree;
import com.sun.source.tree.Tree;
import com.sun.source.util.TreePath;
import com.sun.source.util.TreePathScanner;
import com.sun.source.util.Trees;
import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.IdentityHashMap;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.stream.Stream;
import javax.lang.model.element.ElementKind;
import javax.lang.model.element.ExecutableElement;
import javax.lang.model.element.Modifier;
import javax.lang.model.element.TypeElement;
import javax.lang.model.type.DeclaredType;
import javax.lang.model.type.ExecutableType;
import javax.lang.model.type.IntersectionType;
import javax.lang.model.type.TypeKind;
import javax.lang.model.type.TypeMirror;
import javax.lang.model.type.TypeVariable;
import javax.lang.model.util.ElementFilter;
import javax.lang.model.util.Elements;
import javax.lang.model.util.Types;

/** javac's static binding for every call, widened to CHA targets over source classes. */
public final class CallResolver {
  private static final String SUPER = "super";
  private static final String ITERATOR = "iterator";
  private static final String HAS_NEXT = "hasNext";
  private static final String NEXT = "next";
  private static final String CLOSE = "close";

  private final Trees trees;
  private final Types types;
  private final Elements elements;
  private final SignatureNamer namer;
  private final HierarchyIndex hierarchy;

  public CallResolver(AttributedSources sources, SignatureNamer namer, HierarchyIndex hierarchy) {
    this.trees = sources.trees();
    this.types = sources.types();
    this.elements = sources.elements();
    this.namer = namer;
    this.hierarchy = hierarchy;
  }

  /**
   * Calls in evaluation order (receiver, arguments, then the call), not descending into lambda or
   * class bodies, nor into {@code excluded} subtrees.
   */
  public List<ResolvedCall> callsIn(TreePath scope, Set<Tree> excluded) {
    Set<Tree> skipped = Collections.newSetFromMap(new IdentityHashMap<>());
    skipped.addAll(excluded);
    List<ResolvedCall> calls = new ArrayList<>();
    new TreePathScanner<Void, Void>() {
      @Override
      public Void scan(Tree tree, Void unused) {
        return skipped.contains(tree) ? null : super.scan(tree, unused);
      }

      @Override
      public Void visitLambdaExpression(LambdaExpressionTree tree, Void unused) {
        return null;
      }

      @Override
      public Void visitClass(ClassTree tree, Void unused) {
        return null;
      }

      @Override
      public Void visitMethodInvocation(MethodInvocationTree tree, Void unused) {
        super.visitMethodInvocation(tree, unused);
        calls.add(invocation(getCurrentPath(), tree));
        return null;
      }

      @Override
      public Void visitNewClass(NewClassTree tree, Void unused) {
        scan(tree.getEnclosingExpression(), unused);
        scan(tree.getArguments(), unused);
        calls.add(creation(getCurrentPath(), tree));
        return null;
      }

      @Override
      public Void visitMemberReference(MemberReferenceTree tree, Void unused) {
        super.visitMemberReference(tree, unused);
        calls.add(reference(getCurrentPath(), tree));
        return null;
      }
    }.scan(scope, null);
    return List.copyOf(calls);
  }

  public List<ResolvedCall> iteratorCalls(TreePath iterable) {
    return memberOf(trees.getTypeMirror(iterable), ITERATOR).map(this::iteration).orElse(List.of());
  }

  /** Unresolved when javac could not type the resource (only possible with --allow-errors). */
  public ResolvedCall closeCall(TreePath resource) {
    return memberOf(trees.getTypeMirror(resource), CLOSE)
        .map(this::implicit)
        .orElseGet(() -> unresolved(resource.getLeaf()));
  }

  public TypeMirror typeOf(TreePath expression) {
    return trees.getTypeMirror(expression);
  }

  private ResolvedCall invocation(TreePath path, MethodInvocationTree tree) {
    ExpressionTree select = tree.getMethodSelect();
    return executable(path)
        .map(
            method ->
                new ResolvedCall(
                    CallKind.INVOKE,
                    namer.of(method),
                    targets(method, receiver(path, select, method), superQualified(select)),
                    List.copyOf(method.getThrownTypes()),
                    deferred(tree.getArguments())))
        .orElseGet(() -> unresolved(tree));
  }

  private ResolvedCall creation(TreePath path, NewClassTree tree) {
    return executable(path)
        .map(
            constructor ->
                new ResolvedCall(
                    CallKind.NEW,
                    namer.of(constructor),
                    List.of(namer.of(constructor)),
                    List.copyOf(constructor.getThrownTypes()),
                    deferred(tree.getArguments())))
        .orElseGet(() -> unresolved(tree));
  }

  private ResolvedCall reference(TreePath path, MemberReferenceTree tree) {
    return executable(path)
        .map(
            method ->
                new ResolvedCall(
                    CallKind.REFERENCE,
                    namer.of(method),
                    List.of(namer.of(method)),
                    List.of(),
                    false))
        .orElseGet(() -> unresolved(tree));
  }

  private record Member(ExecutableElement method, DeclaredType receiver) {}

  private List<ResolvedCall> iteration(Member iterator) {
    TypeMirror iteratorType =
        ((ExecutableType) types.asMemberOf(iterator.receiver(), iterator.method())).getReturnType();
    return Stream.of(
            Optional.of(iterator), memberOf(iteratorType, HAS_NEXT), memberOf(iteratorType, NEXT))
        .flatMap(Optional::stream)
        .map(this::implicit)
        .toList();
  }

  private ResolvedCall implicit(Member member) {
    return implicit(member.method(), member.receiver());
  }

  private ResolvedCall implicit(ExecutableElement method, TypeMirror receiver) {
    return new ResolvedCall(
        CallKind.IMPLICIT,
        namer.of(method),
        targets(method, receiver, false),
        List.copyOf(method.getThrownTypes()),
        false);
  }

  private ResolvedCall unresolved(Tree tree) {
    return new ResolvedCall(
        CallKind.UNRESOLVED,
        new MethodSignature(tree.toString(), false),
        List.of(),
        List.of(),
        false);
  }

  private Optional<ExecutableElement> executable(TreePath path) {
    return Optional.ofNullable(trees.getElement(path))
        .filter(ExecutableElement.class::isInstance)
        .map(ExecutableElement.class::cast)
        .filter(m -> m.getEnclosingElement().asType().getKind() != TypeKind.ERROR);
  }

  private TypeMirror receiver(TreePath path, ExpressionTree select, ExecutableElement method) {
    return select instanceof MemberSelectTree member
        ? trees.getTypeMirror(new TreePath(new TreePath(path, select), member.getExpression()))
        : implicitReceiver(path, method);
  }

  private TypeMirror implicitReceiver(TreePath path, ExecutableElement method) {
    TypeMirror owner = types.erasure(method.getEnclosingElement().asType());
    return Stream.iterate(path, Objects::nonNull, TreePath::getParentPath)
        .filter(p -> p.getLeaf() instanceof ClassTree)
        .map(p -> trees.getElement(p).asType())
        .filter(t -> types.isSubtype(types.erasure(t), owner))
        .findFirst()
        .orElse(owner);
  }

  private List<MethodSignature> targets(
      ExecutableElement method, TypeMirror receiver, boolean superCall) {
    MethodSignature declared = namer.of(method);
    if (superCall || monomorphic(method)) {
      return List.of(declared);
    }
    List<MethodSignature> implementations =
        hierarchy.concreteSubtypesOf(receiver).stream()
            .map(type -> implementationIn(type, method))
            .flatMap(Optional::stream)
            .map(namer::of)
            .distinct()
            .sorted(Comparator.comparing(MethodSignature::value))
            .toList();
    boolean includeDeclared = implementations.isEmpty() || !hierarchy.declaredInSource(receiver);
    return Stream.concat(
            includeDeclared ? Stream.of(declared) : Stream.<MethodSignature>empty(),
            implementations.stream())
        .distinct()
        .toList();
  }

  private boolean monomorphic(ExecutableElement method) {
    Set<Modifier> modifiers = method.getModifiers();
    return method.getKind() == ElementKind.CONSTRUCTOR
        || modifiers.contains(Modifier.STATIC)
        || modifiers.contains(Modifier.PRIVATE)
        || modifiers.contains(Modifier.FINAL)
        || method.getEnclosingElement().getModifiers().contains(Modifier.FINAL);
  }

  private Optional<ExecutableElement> implementationIn(TypeElement type, ExecutableElement method) {
    return ElementFilter.methodsIn(elements.getAllMembers(type)).stream()
        .filter(candidate -> candidate.getSimpleName().equals(method.getSimpleName()))
        .filter(
            candidate -> candidate.equals(method) || elements.overrides(candidate, method, type))
        .filter(candidate -> !candidate.getModifiers().contains(Modifier.ABSTRACT))
        .findFirst();
  }

  /**
   * The no-argument member named {@code name}, looked up through type-variable bounds and
   * intersection components (the erasure of {@code T extends Object & Iterable<X>} is Object).
   */
  private Optional<Member> memberOf(TypeMirror type, String name) {
    return declaredCandidates(type).stream()
        .flatMap(t -> mostSpecific(t, name).map(m -> new Member(m, t)).stream())
        .findFirst();
  }

  private List<DeclaredType> declaredCandidates(TypeMirror type) {
    return switch (type.getKind()) {
      case DECLARED -> List.of((DeclaredType) types.erasure(type));
      case TYPEVAR -> declaredCandidates(((TypeVariable) type).getUpperBound());
      case INTERSECTION ->
          ((IntersectionType) type)
              .getBounds().stream().flatMap(b -> declaredCandidates(b).stream()).toList();
      default -> List.of();
    };
  }

  /** Among same-named members, the one no other visible member overrides. */
  private Optional<ExecutableElement> mostSpecific(DeclaredType type, String name) {
    TypeElement element = (TypeElement) type.asElement();
    List<ExecutableElement> candidates =
        ElementFilter.methodsIn(elements.getAllMembers(element)).stream()
            .filter(m -> m.getSimpleName().contentEquals(name) && m.getParameters().isEmpty())
            .toList();
    return candidates.stream()
        .filter(
            m -> candidates.stream().noneMatch(o -> o != m && elements.overrides(o, m, element)))
        .findFirst();
  }

  private boolean superQualified(ExpressionTree select) {
    return select instanceof MemberSelectTree member
        && switch (member.getExpression()) {
          case IdentifierTree id -> id.getName().contentEquals(SUPER);
          case MemberSelectTree qualified -> qualified.getIdentifier().contentEquals(SUPER);
          default -> false;
        };
  }

  private boolean deferred(List<? extends ExpressionTree> arguments) {
    return arguments.stream()
        .anyMatch(a -> a instanceof LambdaExpressionTree || a instanceof MemberReferenceTree);
  }
}
