package org.mojo.tools.sourcecfg;

import com.sun.source.tree.BlockTree;
import com.sun.source.tree.ClassTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.tree.Tree;
import com.sun.source.tree.VariableTree;
import com.sun.source.util.TreePath;
import com.sun.source.util.Trees;
import java.util.List;
import java.util.stream.Stream;
import javax.lang.model.element.ElementKind;
import javax.lang.model.element.ExecutableElement;
import javax.lang.model.element.Modifier;
import javax.lang.model.element.NestingKind;
import javax.lang.model.element.TypeElement;
import javax.lang.model.type.ArrayType;
import javax.lang.model.type.DeclaredType;
import javax.lang.model.type.TypeMirror;
import javax.lang.model.util.Elements;
import javax.lang.model.util.Types;

/** JVM-exact method signatures in SootUp format, derived from javac elements. */
public final class SignatureNamer {
  private static final String VOID = "void";
  private static final String CLASS_INITIALIZER = "<clinit>";
  private static final List<String> ENUM_PARAMETERS = List.of("java.lang.String", "int");

  private final Trees trees;
  private final Elements elements;
  private final Types types;

  public SignatureNamer(AttributedSources sources) {
    this.trees = sources.trees();
    this.elements = sources.elements();
    this.types = sources.types();
  }

  public MethodSignature of(ExecutableElement method) {
    TypeElement owner = (TypeElement) method.getEnclosingElement();
    boolean constructor = method.getKind() == ElementKind.CONSTRUCTOR;
    List<String> parameters =
        Stream.concat(
                syntheticParameters(owner, constructor).stream(),
                method.getParameters().stream().map(p -> typeName(p.asType())))
            .toList();
    String returnType = constructor ? VOID : typeName(method.getReturnType());
    return new MethodSignature(
        format(owner, returnType, method.getSimpleName().toString(), parameters),
        constructor && capturesVariables(owner));
  }

  public MethodSignature classInitializer(TypeElement owner) {
    return new MethodSignature(format(owner, VOID, CLASS_INITIALIZER, List.of()), false);
  }

  public String binaryName(TypeElement type) {
    return elements.getBinaryName(type).toString();
  }

  public String typeName(TypeMirror type) {
    TypeMirror erased = types.erasure(type);
    return switch (erased.getKind()) {
      case ARRAY -> typeName(((ArrayType) erased).getComponentType()) + "[]";
      case DECLARED -> binaryName((TypeElement) ((DeclaredType) erased).asElement());
      default -> erased.toString();
    };
  }

  private String format(
      TypeElement owner, String returnType, String name, List<String> parameters) {
    return "<"
        + binaryName(owner)
        + ": "
        + returnType
        + " "
        + name
        + "("
        + String.join(",", parameters)
        + ")>";
  }

  private boolean capturesVariables(TypeElement owner) {
    return owner.getNestingKind() == NestingKind.ANONYMOUS
        || owner.getNestingKind() == NestingKind.LOCAL;
  }

  private List<String> syntheticParameters(TypeElement owner, boolean constructor) {
    if (!constructor) {
      return List.of();
    }
    if (owner.getKind() == ElementKind.ENUM) {
      return ENUM_PARAMETERS;
    }
    return hasEnclosingInstance(owner) ? List.of(binaryName(enclosingType(owner))) : List.of();
  }

  private boolean hasEnclosingInstance(TypeElement owner) {
    return switch (owner.getNestingKind()) {
      case MEMBER ->
          owner.getKind() == ElementKind.CLASS
              && !owner.getModifiers().contains(Modifier.STATIC)
              && !owner.getEnclosingElement().getKind().isInterface();
      case LOCAL, ANONYMOUS -> !inStaticContext(trees.getPath(owner).getParentPath());
      default -> false;
    };
  }

  /** A member class may come from a classpath jar, with no tree; local and anonymous never do. */
  private TypeElement enclosingType(TypeElement owner) {
    return owner.getNestingKind() == NestingKind.MEMBER
        ? (TypeElement) owner.getEnclosingElement()
        : enclosingClass(trees.getPath(owner));
  }

  private TypeElement enclosingClass(TreePath classPath) {
    TreePath parent = classPath.getParentPath();
    return parent.getLeaf() instanceof ClassTree
        ? (TypeElement) trees.getElement(parent)
        : enclosingClass(parent);
  }

  private boolean inStaticContext(TreePath path) {
    Tree leaf = path.getLeaf();
    Tree parent = path.getParentPath().getLeaf();
    return switch (leaf) {
      case MethodTree m -> m.getModifiers().getFlags().contains(Modifier.STATIC);
      case VariableTree v when parent instanceof ClassTree ->
          v.getModifiers().getFlags().contains(Modifier.STATIC);
      case BlockTree b when parent instanceof ClassTree -> b.isStatic();
      case ClassTree c -> false;
      default -> inStaticContext(path.getParentPath());
    };
  }
}
