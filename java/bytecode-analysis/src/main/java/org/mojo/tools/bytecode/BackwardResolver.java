package org.mojo.tools.bytecode;

import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Stream;
import sootup.callgraph.AbstractCallGraphAlgorithm;
import sootup.core.model.MethodModifier;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSignature;
import sootup.core.signatures.MethodSubSignature;
import sootup.core.typehierarchy.TypeHierarchy;
import sootup.core.types.ClassType;
import sootup.java.core.views.JavaView;

/**
 * The exact inverse of {@code ClassHierarchyAnalysisAlgorithm.resolveCall}: given a target method,
 * which indexed call sites does CHA resolve to it?
 *
 * <p>Every hierarchy query below is rooted at the TARGET'S OWN CLASS -- never at a call site's
 * declared type. That is the whole cost argument: CHA pays {@code subtypesOf(declaredType)} once
 * per call site, over library-rooted subtype sets, and this pays nothing of the kind.
 *
 * <p>{@code resolveCall} has exactly two exits, and every rule here inverts one branch of one of
 * them.
 *
 * <ul>
 *   <li>The VERBATIM exit -- {@code targetMethod == null || isStatic(targetMethod) || invokeExpr
 *       instanceof JSpecialInvokeExpr} -- returns the call site's own signature, so it is reachable
 *       only from the exact key. See {@link #verbatimBranch}.
 *   <li>The DISPATCHING exit builds four disjoint contributions: {@code resolveAllCallTargets} adds
 *       subtypes that DECLARE a non-abstract method ({@link #declaredBySubtypeBranch}) and the
 *       default methods of each subtype's DIRECT interfaces ({@link #defaultMethodBranch}); {@code
 *       resolveCall} itself adds {@code targetMethod} when it is not abstract ({@link
 *       #concreteDispatchBranch}); and, for {@code JInterfaceInvokeExpr} only, a second dispatch
 *       from every subtype that declared nothing ({@link #noImplementationBranch}).
 * </ul>
 *
 * <p>A missing rule does not fail -- it silently returns fewer callers, which is why the
 * equivalence gate against SootUp's own forward graph exists.
 *
 * <p>CLASS INITIALISERS take a different path entirely and are inverted by {@link #initialisersOf}.
 * {@code AbstractCallGraphAlgorithm.resolveAllStaticInitializerCalls} draws those edges without
 * ever reaching {@code resolveCall}: it fires on a {@code JStaticFieldRef}, a {@code
 * JStaticInvokeExpr} or a {@code new}, none of which is an invoke expression, and fans out to the
 * referenced class AND every superclass. Since the JVM forbids invoking a {@code <clinit>}, no rule
 * above can contribute to such a target and the initialisation rule is its whole answer.
 */
public class BackwardResolver {

  /**
   * A {@code JSpecialInvokeExpr} always takes the verbatim exit, whatever its target resolves to;
   * every other kind takes the dispatching exit once {@link #reachesDispatchingExit} holds.
   */
  private static final Set<EdgeKind> DISPATCHING_KINDS =
      Set.of(EdgeKind.STATIC, EdgeKind.VIRTUAL, EdgeKind.INTERFACE);

  private static final String CLASS_INITIALISER = "<clinit>";

  /**
   * A class initialiser is never invoked -- the JVM forbids it -- so no invoke rule can reach one,
   * and the three initialisation kinds are the whole answer for such a target.
   */
  private static final Set<EdgeKind> INITIALISING_KINDS =
      Set.of(EdgeKind.STATIC_FIELD_REF, EdgeKind.STATIC_INVOKE_INIT, EdgeKind.INSTANTIATION);

  private static final Set<EdgeKind> INTERFACE_ONLY = Set.of(EdgeKind.INTERFACE);
  private static final Set<EdgeKind> SPECIAL_ONLY = Set.of(EdgeKind.SPECIAL);
  private static final Set<EdgeKind> ALL_KINDS =
      Set.of(EdgeKind.STATIC, EdgeKind.SPECIAL, EdgeKind.VIRTUAL, EdgeKind.INTERFACE);

  private final JavaView view;
  private final TypeHierarchy hierarchy;
  private final Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index;

  public BackwardResolver(
      JavaView view, Map<CallSiteIndex.IndexKey, List<CallSiteIndex.CallSiteEntry>> index) {
    this.view = view;
    this.hierarchy = view.getTypeHierarchy();
    this.index = index;
  }

  /**
   * Every indexed call site CHA resolves to {@code target}, each reported once.
   *
   * @param target a method whose declaring type is present in the view. Every rule queries the
   *     hierarchy eagerly and {@code subtypesOf}, {@code directSubtypesOf} and {@code isInterface}
   *     all throw for a type the view does not contain, so a target outside the view fails loudly
   *     rather than returning an empty list that reads like "no callers".
   * @throws IllegalArgumentException if the target's declaring type is absent from the view
   */
  public List<CallSiteIndex.CallSiteEntry> callersOf(MethodSignature target) {
    if (CLASS_INITIALISER.equals(target.getName())) return initialisersOf(target).toList();

    Set<CallSiteIndex.CallSiteEntry> found = new LinkedHashSet<>();
    Stream.of(
            verbatimBranch(target),
            concreteDispatchBranch(target),
            declaredBySubtypeBranch(target),
            defaultMethodBranch(target),
            noImplementationBranch(target))
        .flatMap(Function.identity())
        .forEach(found::add);
    return List.copyOf(found);
  }

  /**
   * Inverts {@code AbstractCallGraphAlgorithm.addStaticInitializerCalls}, which draws an edge from
   * a triggering statement to the {@code <clinit>} of the class it names AND of every superclass.
   *
   * <p>Touching any subclass of {@code C} therefore runs {@code C}'s initialiser, so the keys are
   * {@code C} itself plus {@code subclassesOf(C)} -- SUBCLASSES, not subtypes: the forward fan-out
   * walks {@code superClassesOf}, which never crosses into interfaces.
   *
   * <p>The sub-signature of every key is the target's own, since a {@code <clinit>} target IS the
   * sub-signature the index recorded its trigger rows under.
   */
  private Stream<CallSiteIndex.CallSiteEntry> initialisersOf(MethodSignature target) {
    ClassType initialised = target.getDeclClassType();
    return Stream.concat(Stream.of(initialised), hierarchy.subclassesOf(initialised))
        .distinct()
        .flatMap(c -> lookup(c, target.getSubSignature(), INITIALISING_KINDS))
        .distinct();
  }

  /**
   * The verbatim exit emits the call site's signature unchanged, so the key must be the target
   * itself. When that key would reach the dispatching exit, only a {@code JSpecialInvokeExpr} still
   * leaves this way.
   */
  private Stream<CallSiteIndex.CallSiteEntry> verbatimBranch(MethodSignature target) {
    Set<EdgeKind> kinds =
        reachesDispatchingExit(target.getDeclClassType(), target.getSubSignature())
            ? SPECIAL_ONLY
            : ALL_KINDS;
    return lookup(target.getDeclClassType(), target.getSubSignature(), kinds);
  }

  /**
   * {@code targets.add(targetMethod.getSignature())}: any declared type whose dispatch walks up and
   * lands on the target, which by construction is the target's class or one of its subtypes.
   */
  private Stream<CallSiteIndex.CallSiteEntry> concreteDispatchBranch(MethodSignature target) {
    if (!declaresConcrete(target) || isStatic(target)) return Stream.empty();
    return Stream.concat(
            Stream.of(target.getDeclClassType()), hierarchy.subtypesOf(target.getDeclClassType()))
        .filter(declaredType -> dispatchesTo(declaredType, target))
        .flatMap(declaredType -> lookup(declaredType, target.getSubSignature(), DISPATCHING_KINDS));
  }

  /**
   * {@code resolveAllCallTargets} adds every subtype of the declared type that DECLARES a
   * non-abstract method, so the target's own supertypes are the keys that find it.
   */
  private Stream<CallSiteIndex.CallSiteEntry> declaredBySubtypeBranch(MethodSignature target) {
    if (!declaresConcrete(target)) return Stream.empty();
    return dispatchingKeys(supertypesOf(target.getDeclClassType()), target, DISPATCHING_KINDS);
  }

  /**
   * The default-method loop reads {@code clazz.getInterfaces()} -- the DIRECT list -- for every
   * subtype of the declared type. So the target must be a non-abstract interface method, and the
   * keys are the supertypes of the types that name it directly. Those types themselves are NOT
   * keys: {@code subtypesOf} excludes the type it is rooted at.
   */
  private Stream<CallSiteIndex.CallSiteEntry> defaultMethodBranch(MethodSignature target) {
    if (!hierarchy.isInterface(target.getDeclClassType()) || !declaresConcrete(target)) {
      return Stream.empty();
    }
    return dispatchingKeys(
        hierarchy.directSubtypesOf(target.getDeclClassType()).flatMap(this::supertypesOf),
        target,
        DISPATCHING_KINDS);
  }

  /**
   * A subtype that is not an interface and declares no such method is remembered in {@code
   * noImplementedMethod} and dispatched a second time -- a step {@code resolveCall} takes for
   * {@code JInterfaceInvokeExpr} alone.
   */
  private Stream<CallSiteIndex.CallSiteEntry> noImplementationBranch(MethodSignature target) {
    if (!declaresConcrete(target)) return Stream.empty();
    return dispatchingKeys(
        hierarchy
            .subtypesOf(target.getDeclClassType())
            .filter(subtype -> !hierarchy.isInterface(subtype))
            .filter(subtype -> !declares(subtype, target.getSubSignature()))
            .filter(subtype -> dispatchesTo(subtype, target))
            .flatMap(this::supertypesOf),
        target,
        INTERFACE_ONLY);
  }

  private Stream<CallSiteIndex.CallSiteEntry> dispatchingKeys(
      Stream<ClassType> candidates, MethodSignature target, Set<EdgeKind> kinds) {
    return candidates
        .distinct()
        .filter(declaredType -> reachesDispatchingExit(declaredType, target.getSubSignature()))
        .flatMap(declaredType -> lookup(declaredType, target.getSubSignature(), kinds));
  }

  private Stream<CallSiteIndex.CallSiteEntry> lookup(
      ClassType declaredType, MethodSubSignature subSignature, Set<EdgeKind> kinds) {
    return index
        .getOrDefault(new CallSiteIndex.IndexKey(declaredType, subSignature), List.of())
        .stream()
        .filter(entry -> kinds.contains(entry.kind()));
  }

  /** {@code targetMethod != null && !isStatic(targetMethod)}, the guard on the dispatching exit. */
  private boolean reachesDispatchingExit(ClassType declaredType, MethodSubSignature subSignature) {
    return concreteMethodFrom(declaredType, subSignature)
        .filter(method -> !MethodModifier.isStatic(method.getModifiers()))
        .isPresent();
  }

  private boolean dispatchesTo(ClassType declaredType, MethodSignature target) {
    return concreteMethodFrom(declaredType, target.getSubSignature())
        .filter(method -> method.getSignature().equals(target))
        .isPresent();
  }

  private Optional<SootMethod> concreteMethodFrom(
      ClassType declaredType, MethodSubSignature subSignature) {
    return AbstractCallGraphAlgorithm.findConcreteMethod(
        view, view.getIdentifierFactory().getMethodSignature(declaredType, subSignature));
  }

  /**
   * For an interface argument this yields {@code java.lang.Object}, which is not a supertype in
   * {@code subtypesOf}'s sense: that walk follows {@code ClassDirectlyExtends} edges and never
   * reaches an interface. The spurious key survives only if {@code Object} declares the
   * sub-signature concretely, which cannot coincide with a concrete interface method because the
   * JLS forbids a default method from overriding one of {@code Object}'s -- correct by a language
   * rule rather than by construction.
   */
  private Stream<ClassType> supertypesOf(ClassType type) {
    return Stream.concat(hierarchy.superClassesOf(type), hierarchy.implementedInterfacesOf(type));
  }

  private boolean declares(ClassType type, MethodSubSignature subSignature) {
    return view.getMethod(view.getIdentifierFactory().getMethodSignature(type, subSignature))
        .isPresent();
  }

  private boolean declaresConcrete(MethodSignature target) {
    return view.getMethod(target).filter(method -> !method.isAbstract()).isPresent();
  }

  private boolean isStatic(MethodSignature target) {
    return view.getMethod(target)
        .map(method -> MethodModifier.isStatic(method.getModifiers()))
        .orElse(false);
  }
}
