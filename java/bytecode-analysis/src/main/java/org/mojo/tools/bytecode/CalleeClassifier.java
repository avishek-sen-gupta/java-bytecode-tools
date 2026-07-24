package org.mojo.tools.bytecode;

import java.util.List;
import java.util.Optional;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

/**
 * Decides whether a callee should have a CFG built, without enumerating the project.
 *
 * <p>The whole-program path builds a {@code knownSignatures} set by walking every project class and
 * method just to answer this question. A rooted walk does not need the set: it can answer per
 * callee, so nothing whole-program remains in the hot path.
 */
public class CalleeClassifier {

  private final JavaView view;
  private final List<String> projectPrefixes;

  public CalleeClassifier(JavaView view, List<String> projectPrefixes) {
    this.view = view;
    this.projectPrefixes = List.copyOf(projectPrefixes);
  }

  /**
   * Declaring FQCN of a signature like {@code <com.example.Foo: void bar(int)>}; "" if malformed.
   */
  String declaringClass(String sig) {
    if (sig == null || !sig.startsWith("<")) return "";
    int colon = sig.indexOf(':');
    if (colon < 2) return "";
    return sig.substring(1, colon);
  }

  /**
   * Whether the signature's class is in the project.
   *
   * <p>An empty prefix list means no filter: cfg-root's rooted discovery with no {@code --prefix}
   * indexes every class reachable from the root, so the classifier must agree.
   */
  public boolean inProject(String sig) {
    String cls = declaringClass(sig);
    if (cls.isEmpty()) return false;
    if (projectPrefixes.isEmpty()) return true;
    return projectPrefixes.stream().anyMatch(cls::startsWith);
  }

  /** The method for this signature, or empty when out-of-prefix, unresolvable, or bodiless. */
  public Optional<SootMethod> resolve(String sig) {
    if (!inProject(sig)) return Optional.empty();
    ClassType type;
    try {
      type = view.getIdentifierFactory().getClassType(declaringClass(sig));
    } catch (RuntimeException e) {
      return Optional.empty();
    }
    Optional<JavaSootClass> cls = view.getClass(type);
    if (cls.isEmpty()) return Optional.empty();
    return cls.get().getMethods().stream()
        .filter(m -> m.getSignature().toString().equals(sig))
        .filter(SootMethod::hasBody)
        .findFirst()
        .map(m -> (SootMethod) m);
  }

  /** NORMAL iff the callee is an in-project method with a body; FILTERED otherwise. */
  public Classification classify(String sig) {
    return classify(resolve(sig));
  }

  /**
   * Derive a {@link Classification} from an already-{@link #resolve(String)}d callee, without
   * re-resolving. Callers that already hold the {@code Optional<SootMethod>} (e.g. {@link
   * RootedDiscovery}, which needs the resolved method too) should use this overload instead of
   * {@link #classify(String)} to avoid paying for the resolution twice.
   */
  public Classification classify(Optional<SootMethod> resolved) {
    return resolved.isPresent() ? Classification.NORMAL : Classification.FILTERED;
  }
}
