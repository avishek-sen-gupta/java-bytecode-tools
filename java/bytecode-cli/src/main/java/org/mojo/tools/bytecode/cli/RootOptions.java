package org.mojo.tools.bytecode.cli;

import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import org.mojo.tools.bytecode.BytecodeTracer;
import org.mojo.tools.bytecode.MethodSpecResolver;
import picocli.CommandLine.Option;
import sootup.core.model.SootMethod;

/**
 * The {@code --from}/{@code --class} root options, shared by {@code buildcg} and {@code cfg-root}.
 *
 * <p>Both name roots, so they UNION rather than conflict: more of either is simply more to start
 * from. That is why neither is exclusive with the other, unlike the {@code --from}/{@code --seeds}
 * pair they replace — {@code --seeds} existed only because {@code --from} was split across three
 * options and could not repeat, and a file of roots was the workaround.
 */
public class RootOptions {

  @Option(
      names = "--from",
      description =
          "A root method, named one of three ways: a full signature '<C: R m(A)>', a class and"
              + " method name 'C#methodName', or a class and any line inside it 'C:lineNumber'."
              + " Repeatable, and additive with --class.")
  List<String> from = List.of();

  @Option(
      names = "--class",
      description =
          "A root class (FQCN), standing for every non-abstract method it declares with a body."
              + " Repeatable, and additive with --from.")
  List<String> classes = List.of();

  public boolean isRooted() {
    return !from.isEmpty() || !classes.isEmpty();
  }

  /**
   * The specs to hand the resolver, de-duplicated in the order they were written.
   *
   * <p>{@code C#m} and {@code C:42} are resolved to signatures HERE, because only the view can
   * answer them; the other two forms pass through untouched for {@code MethodSpecResolver}, which
   * already matches a signature exactly and expands a class FQCN.
   */
  public List<String> resolveSpecs(BytecodeTracer tracer) {
    Set<String> specs = new LinkedHashSet<>();
    from.stream().map(RootSpec::parse).forEach(spec -> specs.add(toSignatureSpec(spec, tracer)));
    specs.addAll(classes);
    return List.copyOf(specs);
  }

  /**
   * The single root a command that takes exactly one needs. Resolves the specs the same way a
   * multi-root build would, then insists on one — so {@code --class} naming a class with several
   * methods fails with the count rather than silently picking the first.
   */
  public SootMethod resolveSingle(BytecodeTracer tracer) {
    List<String> resolved =
        new MethodSpecResolver(MethodSpecResolver.SpecKind.ROOT)
            .resolve(tracer.getProjectClasses(), resolveSpecs(tracer)).stream()
                .map(Object::toString)
                .toList();
    if (resolved.size() != 1) {
      throw new IllegalArgumentException(
          "exactly one root is required here, but --from/--class named "
              + resolved.size()
              + ". Name a single method with --from '<C: R m(A)>', 'C#methodName' or"
              + " 'C:lineNumber'.");
    }
    return tracer.resolveMethod(resolved.get(0));
  }

  private String toSignatureSpec(RootSpec spec, BytecodeTracer tracer) {
    return switch (spec.form()) {
      case SIGNATURE -> spec.signature();
      case CLASS_AND_METHOD ->
          tracer.resolveMethodByName(spec.className(), spec.methodName()).getSignature().toString();
      case CLASS_AND_LINE ->
          tracer.resolveMethod(spec.className(), spec.line()).getSignature().toString();
    };
  }
}
