package tools.bytecode.index;

import java.util.List;
import java.util.Set;
import java.util.UUID;
import java.util.stream.Collectors;
import java.util.stream.StreamSupport;
import sootup.core.model.SootClass;
import sootup.core.types.ClassType;
import sootup.java.core.JavaSootClass;

public class ClassRowExtractor {

  private final Set<String> appClassNames;

  public ClassRowExtractor(Set<String> appClassNames) {
    this.appClassNames = Set.copyOf(appClassNames);
  }

  /** Columns: id, class_name, superclass, is_interface, is_abstract, is_enum, scope */
  public List<String> clazzRow(SootClass cls) {
    String className = cls.getType().getFullyQualifiedName();
    String superclass = cls.getSuperclass().map(ClassType::getFullyQualifiedName).orElse("");
    return List.of(
        UUID.randomUUID().toString(),
        className,
        superclass,
        String.valueOf(cls.isInterface()),
        String.valueOf(cls.isAbstract()),
        String.valueOf(cls.isEnum()),
        scope(className));
  }

  /** Columns: id, class_name, interface_name */
  public List<List<String>> classInterfaceRows(SootClass cls) {
    String className = cls.getType().getFullyQualifiedName();
    return cls.getInterfaces().stream()
        .map(
            iface ->
                List.of(UUID.randomUUID().toString(), className, iface.getFullyQualifiedName()))
        .collect(Collectors.toList());
  }

  /** Columns: id, class_name, annotation_type */
  public List<List<String>> classAnnotationRows(SootClass cls) {
    if (!(cls instanceof JavaSootClass)) {
      return List.of();
    }
    String className = cls.getType().getFullyQualifiedName();
    JavaSootClass javaCls = (JavaSootClass) cls;
    return StreamSupport.stream(javaCls.getAnnotations().spliterator(), false)
        .map(
            ann ->
                List.of(
                    UUID.randomUUID().toString(),
                    className,
                    ann.getAnnotation().getFullyQualifiedName()))
        .collect(Collectors.toList());
  }

  private String scope(String className) {
    return appClassNames.contains(className) ? "app" : "dep";
  }
}
