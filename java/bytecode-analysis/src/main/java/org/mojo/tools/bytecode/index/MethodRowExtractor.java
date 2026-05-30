package org.mojo.tools.bytecode.index;

import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;
import java.util.stream.StreamSupport;
import sootup.core.model.MethodModifier;
import sootup.core.model.SootMethod;
import sootup.java.core.JavaSootMethod;

public class MethodRowExtractor {

  private final Set<String> appClassNames;

  public MethodRowExtractor(Set<String> appClassNames) {
    this.appClassNames = Set.copyOf(appClassNames);
  }

  /**
   * Columns: id, method_sig, class_name, method_name, return_type, is_static, is_abstract,
   * is_native, visibility, scope
   */
  public List<String> methodRow(SootMethod method) {
    String sig = method.getSignature().toString();
    String className = method.getDeclaringClassType().getFullyQualifiedName();
    Set<MethodModifier> mods = method.getModifiers();
    return List.of(
        UUID.randomUUID().toString(),
        sig,
        className,
        method.getName(),
        method.getReturnType().toString(),
        String.valueOf(MethodModifier.isStatic(mods)),
        String.valueOf(MethodModifier.isAbstract(mods)),
        String.valueOf(MethodModifier.isNative(mods)),
        visibility(mods),
        scope(className));
  }

  /** Columns: id, method_sig, position, param_type */
  public List<List<String>> methodParamRows(SootMethod method) {
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();
    List<sootup.core.types.Type> params = method.getParameterTypes();
    for (int i = 0; i < params.size(); i++) {
      rows.add(
          List.of(UUID.randomUUID().toString(), sig, String.valueOf(i), params.get(i).toString()));
    }
    return rows;
  }

  /** Columns: id, method_sig, annotation_type */
  public List<List<String>> methodAnnotationRows(SootMethod method) {
    if (!(method instanceof JavaSootMethod javaMeth)) {
      return List.of();
    }
    String sig = method.getSignature().toString();
    return StreamSupport.stream(javaMeth.getAnnotations().spliterator(), false)
        .map(
            ann ->
                List.of(
                    UUID.randomUUID().toString(), sig, ann.getAnnotation().getFullyQualifiedName()))
        .collect(Collectors.toList());
  }

  private String visibility(Set<MethodModifier> mods) {
    if (MethodModifier.isPublic(mods)) return "public";
    if (MethodModifier.isProtected(mods)) return "protected";
    if (MethodModifier.isPrivate(mods)) return "private";
    return "package";
  }

  private String scope(String className) {
    return appClassNames.contains(className) ? "app" : "dep";
  }
}
