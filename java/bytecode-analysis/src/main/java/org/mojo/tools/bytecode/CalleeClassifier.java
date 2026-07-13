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
   * <p>An empty prefix list means no filter: whole-program cfg-index with no {@code --prefix}
   * indexes every class on the classpath, so the classifier must agree.
   */
  boolean inProject(String sig) {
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
    return resolve(sig).isPresent() ? Classification.NORMAL : Classification.FILTERED;
  }
}
