package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.model.MethodModifier;
import sootup.core.model.SootMethod;
import sootup.core.signatures.MethodSignature;
import sootup.java.core.JavaSootClass;

/**
 * Turns the specs a user writes into the method signatures a build is anchored on. One
 * implementation serves both directions: {@link CallGraphBuilder} resolves the ROOTS a forward CHA
 * is seeded from, {@link BackwardCallGraphBuilder} resolves the TARGETS a backward slice is walked
 * to, and the matching semantics are identical.
 *
 * <p>A spec is a full method signature ({@code <C: R m(A)>}) or a class FQCN standing for the
 * body-bearing methods that class declares. The class form is what makes this usable on an
 * application whose entry points are a framework's business rather than a {@code main}: name the
 * classes you own, and let the analysis find the rest through the classes you merely depend on.
 *
 * <p>Specs are matched against the project methods, so a spec naming a class outside {@code
 * --prefix} resolves to nothing — deliberately, since neither direction can work from a method
 * whose body the view will not convert. A spec that matches nothing is a WARNING, not a failure:
 * spec lists are normally generated (every class in an application's own jars, say), and one
 * interface-only or fully abstract class in such a list must not sink the run. Only an entirely
 * empty resolution throws, because that build would answer nothing.
 */
public class MethodSpecResolver {

  private static final Logger log = LoggerFactory.getLogger(MethodSpecResolver.class);
  private static final String CLASS_INITIALISER = "<clinit>";
  private static final int UNMATCHED_SPECS_LOGGED = 5;

  /** What the specs name. This is all that differs in the messages the two directions emit. */
  public enum SpecKind {
    ROOT("[buildcg]", "root"),
    TARGET("[buildcg-to]", "target");

    private final String logTag;
    private final String noun;

    SpecKind(String logTag, String noun) {
      this.logTag = logTag;
      this.noun = noun;
    }

    String logTag() {
      return logTag;
    }

    String noun() {
      return noun;
    }
  }

  /** Which of a class's declared methods a class-FQCN spec stands for. */
  public enum ClassExpansion {
    /** All of them. A forward build can seed CHA from anything with a body. */
    EVERY_DECLARED_METHOD,

    /**
     * All but static initialisers and bridge methods, neither of which a backward search can answer
     * for. A {@code <clinit>}'s callers are field reads and object creations rather than invoke
     * expressions, so the call-site index never records them. A bridge's callers are rewritten by
     * bridge collapse to point at the method it forwards to, so nothing in the finished graph
     * points at the bridge itself. Expanding a class onto either would put a signature in {@code
     * seededTo} that the graph cannot corroborate.
     */
    ONLY_BACKWARD_REACHABLE
  }

  private final SpecKind kind;
  private final ClassExpansion expansion;

  public MethodSpecResolver(SpecKind kind, ClassExpansion expansion) {
    this.kind = kind;
    this.expansion = expansion;
  }

  /** Every method a spec could match: non-abstract and body-bearing, in class-scan order. */
  public List<MethodSignature> everyProjectMethod(List<JavaSootClass> projectClasses) {
    return matchableMethods(projectClasses).map(SootMethod::getSignature).toList();
  }

  public List<MethodSignature> resolve(List<JavaSootClass> projectClasses, List<String> specs) {
    List<SootMethod> methods = matchableMethods(projectClasses).toList();
    Map<String, SootMethod> bySignature =
        methods.stream()
            .collect(Collectors.toMap(m -> m.getSignature().toString(), m -> m, (a, b) -> a));
    Map<String, List<SootMethod>> byClass =
        methods.stream()
            .filter(this::expandsOnto)
            .collect(
                Collectors.groupingBy(
                    m -> m.getSignature().getDeclClassType().getFullyQualifiedName()));

    // LinkedHashSet: de-duplicates overlapping specs (a signature plus its own class) while keeping
    // the caller's order, so the seeded list and the log read the way the specs were written.
    Set<MethodSignature> resolved = new LinkedHashSet<>();
    List<String> unmatched = new ArrayList<>();
    for (String spec : specs) {
      SootMethod exact = bySignature.get(spec);
      if (exact != null) {
        warnIfUnanswerable(exact);
        resolved.add(exact.getSignature());
        continue;
      }
      List<SootMethod> ofClass = byClass.getOrDefault(spec, List.of());
      if (!ofClass.isEmpty()) {
        ofClass.forEach(m -> resolved.add(m.getSignature()));
        continue;
      }
      unmatched.add(spec);
    }

    if (!unmatched.isEmpty()) {
      log.warn(
          "{} {} of {} {} spec(s) matched no project method with a body (first few: {})",
          kind.logTag(),
          unmatched.size(),
          specs.size(),
          kind.noun(),
          unmatched.subList(0, Math.min(UNMATCHED_SPECS_LOGGED, unmatched.size())));
    }
    if (resolved.isEmpty()) {
      throw new IllegalArgumentException(
          "no "
              + kind.noun()
              + " matched a project method with a body; "
              + kind.noun()
              + "s given: "
              + specs.size());
    }
    return List.copyOf(resolved);
  }

  /**
   * Naming an unanswerable method outright is accepted, not rejected — the user may well know what
   * they are asking for. It is loud, because the alternative is an empty result that reads like
   * "nothing calls this".
   */
  private void warnIfUnanswerable(SootMethod method) {
    if (expandsOnto(method)) return;
    log.warn(
        "{} {} is {}, so a backward search cannot find its callers. This slice will be INCOMPLETE"
            + " and most likely empty. Aim at the methods it calls instead.",
        kind.logTag(),
        method.getSignature(),
        isClassInitialiser(method)
            ? "a static initialiser, whose callers are field reads and object creations rather"
                + " than invoke expressions"
            : "a bridge method, whose callers are rewritten by bridge collapse to point at the"
                + " method it forwards to");
  }

  private boolean expandsOnto(SootMethod method) {
    if (expansion == ClassExpansion.EVERY_DECLARED_METHOD) return true;
    return !isClassInitialiser(method) && !MethodModifier.isBridge(method.getModifiers());
  }

  private boolean isClassInitialiser(SootMethod method) {
    return CLASS_INITIALISER.equals(method.getName());
  }

  private Stream<SootMethod> matchableMethods(List<JavaSootClass> projectClasses) {
    return projectClasses.stream()
        .<SootMethod>flatMap(c -> c.getMethods().stream())
        .filter(m -> m.hasBody() && !m.isAbstract());
  }
}
