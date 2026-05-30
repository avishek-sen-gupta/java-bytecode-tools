package org.mojo.tools.bytecode.index;

import java.util.List;
import java.util.Set;
import java.util.UUID;
import sootup.core.model.FieldModifier;
import sootup.core.model.SootField;

public class FieldRowExtractor {

  private final Set<String> appClassNames;

  public FieldRowExtractor(Set<String> appClassNames) {
    this.appClassNames = Set.copyOf(appClassNames);
  }

  /**
   * Columns: id, field_sig, class_name, field_name, field_type, is_static, visibility, scope
   * field_sig format: <ClassName: type fieldName>
   */
  public List<String> fieldRow(SootField field) {
    String className = field.getDeclaringClassType().getFullyQualifiedName();
    Set<FieldModifier> mods = field.getModifiers();
    String fieldSig = "<" + className + ": " + field.getType() + " " + field.getName() + ">";
    return List.of(
        UUID.randomUUID().toString(),
        fieldSig,
        className,
        field.getName(),
        field.getType().toString(),
        String.valueOf(FieldModifier.isStatic(mods)),
        visibility(mods),
        scope(className));
  }

  private String visibility(Set<FieldModifier> mods) {
    if (FieldModifier.isPublic(mods)) return "public";
    if (FieldModifier.isProtected(mods)) return "protected";
    if (FieldModifier.isPrivate(mods)) return "private";
    return "package";
  }

  private String scope(String className) {
    return appClassNames.contains(className) ? "app" : "dep";
  }
}
