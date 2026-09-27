package org.mojo.tools.bytecode.el;

import com.sun.el.parser.*;
import java.beans.BeanInfo;
import java.beans.IntrospectionException;
import java.beans.Introspector;
import java.beans.PropertyDescriptor;
import java.io.StringReader;
import java.lang.reflect.Method;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.Map;

/**
 * Resolves JSF EL method binding expressions to their target class and method name using static
 * type analysis against loaded class files.
 *
 * <p>Given an expression like "#{orderBean.customer.name}" and a bean registry mapping "orderBean"
 * -> OrderBean.class, this resolver walks the property chain using Introspector to determine that
 * "name" is a method on Customer.class.
 */
public class ELMethodResolver {

  private final Map<String, Class<?>> beanRegistry;

  public ELMethodResolver(Map<String, Class<?>> beanRegistry) {
    this.beanRegistry = beanRegistry;
  }

  public ResolvedMethod resolve(String expression) {
    Node ast;
    try {
      ELParser parser = new ELParser(new StringReader(expression));
      ast = parser.CompositeExpression();
    } catch (ParseException e) {
      return null;
    }

    Node valueNode = extractAstValue(ast);
    if (valueNode == null) return null;

    int childCount = valueNode.jjtGetNumChildren();
    if (childCount < 2) return null;

    Node first = valueNode.jjtGetChild(0);
    if (!(first instanceof AstIdentifier)) return null;

    String beanName = first.getImage();
    Class<?> currentType = beanRegistry.get(beanName);
    if (currentType == null) return null;

    for (int i = 1; i < childCount - 1; i++) {
      currentType = resolveStep(currentType, valueNode.jjtGetChild(i));
      if (currentType == null) return null;
    }

    Node lastSuffix = valueNode.jjtGetChild(childCount - 1);
    if (!(lastSuffix instanceof AstDotSuffix)) return null;

    String methodName = lastSuffix.getImage();
    return new ResolvedMethod(currentType, methodName);
  }

  public ResolvedMethod resolveWithGenerics(String expression) {
    Node ast;
    try {
      ELParser parser = new ELParser(new StringReader(expression));
      ast = parser.CompositeExpression();
    } catch (ParseException e) {
      return null;
    }

    Node valueNode = extractAstValue(ast);
    if (valueNode == null) return null;

    int childCount = valueNode.jjtGetNumChildren();
    if (childCount < 2) return null;

    Node first = valueNode.jjtGetChild(0);
    if (!(first instanceof AstIdentifier)) return null;

    String beanName = first.getImage();
    Class<?> currentType = beanRegistry.get(beanName);
    if (currentType == null) return null;

    String lastPropertyName = null;
    Class<?> lastPropertyOwner = null;

    for (int i = 1; i < childCount - 1; i++) {
      Node suffix = valueNode.jjtGetChild(i);
      if (suffix instanceof AstDotSuffix) {
        lastPropertyOwner = currentType;
        lastPropertyName = suffix.getImage();
        currentType = resolveProperty(currentType, lastPropertyName);
      } else if (suffix instanceof AstBracketSuffix) {
        if (lastPropertyName != null && lastPropertyOwner != null) {
          currentType = resolvePropertyThenElement(lastPropertyOwner, lastPropertyName);
        } else {
          currentType = resolveCollectionElement(currentType);
        }
        lastPropertyName = null;
        lastPropertyOwner = null;
      }
      if (currentType == null) return null;
    }

    Node lastSuffix = valueNode.jjtGetChild(childCount - 1);
    if (!(lastSuffix instanceof AstDotSuffix)) return null;

    String methodName = lastSuffix.getImage();
    return new ResolvedMethod(currentType, methodName);
  }

  public ElResolution resolveChain(String expression) {
    Node ast;
    try {
      ELParser parser = new ELParser(new StringReader(expression));
      ast = parser.CompositeExpression();
    } catch (ParseException e) {
      return ElResolution.unresolved(UnresolvedReason.PARSE_ERROR, e.getMessage());
    }

    // A ternary is classified as a whole and its branches carry their own chains, so this must be
    // tested before the terminal derivation below, which assumes a plain property chain.
    if (ast.jjtGetNumChildren() > 0) {
      Node wrapped = ast.jjtGetChild(0);
      if (wrapped instanceof AstDeferredExpression || wrapped instanceof AstDynamicExpression) {
        if (wrapped.jjtGetNumChildren() > 0 && wrapped.jjtGetChild(0) instanceof AstChoice) {
          return resolveConditional(wrapped.jjtGetChild(0));
        }
      }
    }

    // #{bean} with no member: the parser yields a lone AstIdentifier, not a one-child AstValue,
    // so this never reaches the walker. Worth its own code because a bare alias is the commonest
    // EL in a dataTable and a consumer triages it differently from a malformed expression.
    Node bare = bareIdentifier(ast);
    if (bare != null) {
      String bareName = bare.getImage();
      return ElResolution.unresolved(
          beanRegistry.containsKey(bareName)
              ? UnresolvedReason.NO_MEMBER_REFERENCED
              : UnresolvedReason.UNKNOWN_BEAN,
          bareName);
    }

    Node valueNode = extractAstValue(ast);
    if (valueNode == null) {
      return ElResolution.unresolved(UnresolvedReason.NOT_A_VALUE_EXPRESSION, "");
    }

    ChainWalk walk = walkChain(valueNode);
    if (!walk.succeeded()) {
      return ElResolution.unresolved(walk.reason(), walk.detail());
    }

    PropertyStep last = lastPropertyStep(walk.steps());
    Terminal terminal = new Terminal(last.declaringClass(), last.getter());
    return new ElResolution(classify(last), walk.steps(), terminal, UnresolvedReason.NONE, "");
  }

  private static Node bareIdentifier(Node ast) {
    if (ast.jjtGetNumChildren() == 0) return null;
    Node wrapped = ast.jjtGetChild(0);
    if (!(wrapped instanceof AstDeferredExpression || wrapped instanceof AstDynamicExpression)) {
      return null;
    }
    if (wrapped.jjtGetNumChildren() == 0) return null;
    Node inner = wrapped.jjtGetChild(0);
    return inner instanceof AstIdentifier ? inner : null;
  }

  /** Walks one AstValue chain. The single walker: conditional branches use it too. */
  private ChainWalk walkChain(Node valueNode) {
    int childCount = valueNode.jjtGetNumChildren();
    if (childCount < 1) return ChainWalk.failed(UnresolvedReason.NOT_A_VALUE_EXPRESSION, "");

    Node first = valueNode.jjtGetChild(0);
    if (!(first instanceof AstIdentifier)) {
      return ChainWalk.failed(UnresolvedReason.NOT_A_VALUE_EXPRESSION, "");
    }

    String beanName = first.getImage();
    Class<?> currentType = beanRegistry.get(beanName);
    if (currentType == null) return ChainWalk.failed(UnresolvedReason.UNKNOWN_BEAN, beanName);

    List<ChainStep> steps = new ArrayList<>();
    String lastPropertyName = null;
    Class<?> lastPropertyOwner = null;

    for (int i = 1; i < childCount; i++) {
      Node suffix = valueNode.jjtGetChild(i);
      if (suffix instanceof AstDotSuffix) {
        String prop = suffix.getImage();
        Class<?> owner = currentType;
        Method readMethod = findMethod(owner, prop);
        if (readMethod == null) {
          return ChainWalk.failed(UnresolvedReason.NO_SUCH_MEMBER, prop + " on " + owner.getName());
        }
        Class<?> returnType = GenericTypeResolver.resolveReturnType(owner, readMethod);
        steps.add(
            new PropertyStep(
                prop,
                readMethod.getDeclaringClass().getName(),
                readMethod.getName(),
                readMethod.getReturnType() == void.class ? "void" : returnType.getName(),
                resolveElementTypeName(owner, readMethod)));
        lastPropertyName = prop;
        lastPropertyOwner = owner;
        currentType = returnType;
      } else if (suffix instanceof AstBracketSuffix) {
        Class<?> elementClass =
            lastPropertyName == null
                ? null
                : GenericTypeResolver.resolveElementType(
                    lastPropertyOwner, findMethod(lastPropertyOwner, lastPropertyName));
        if (elementClass == null) {
          return ChainWalk.failed(UnresolvedReason.UNRESOLVABLE_INDEX, currentType.getName());
        }
        steps.add(new IndexStep(elementClass.getName()));
        currentType = elementClass;
        lastPropertyName = null;
        lastPropertyOwner = null;
      }
    }

    return steps.isEmpty()
        ? ChainWalk.failed(UnresolvedReason.NO_MEMBER_REFERENCED, beanName)
        : ChainWalk.ok(steps);
  }

  /**
   * An IndexStep is only ever appended after a PropertyStep, so a non-empty chain always contains
   * one and the terminal is never absent.
   */
  private static PropertyStep lastPropertyStep(List<ChainStep> steps) {
    return steps.stream()
        .filter(PropertyStep.class::isInstance)
        .map(PropertyStep.class::cast)
        .reduce((first, second) -> second)
        .orElseThrow(
            () -> new IllegalStateException("a non-empty chain always has a property step"));
  }

  private static final String VOID_RETURN = "void";

  /**
   * The kind is a property of the terminal method alone. How the chain reached it says nothing
   * about whether it is an action -- #{list[0].doSomething} is an ordinary action binding on a row
   * object -- so an index in the chain does not enter into this.
   */
  static ElKind classify(PropertyStep terminal) {
    if (VOID_RETURN.equals(terminal.returnType())) return ElKind.ACTION;
    if (isGetterName(terminal.getter())) return ElKind.VALUE;
    return ElKind.AMBIGUOUS;
  }

  private static boolean isGetterName(String name) {
    return name.startsWith("get") || name.startsWith("is");
  }

  private ElResolution resolveConditional(Node choiceNode) {
    // AstChoice has 3 children: condition, true-expr, false-expr
    if (choiceNode.jjtGetNumChildren() < 3) {
      return ElResolution.unresolved(UnresolvedReason.NOT_A_VALUE_EXPRESSION, "malformed ternary");
    }
    Branch trueBranch = resolveBranch(choiceNode.jjtGetChild(1));
    Branch falseBranch = resolveBranch(choiceNode.jjtGetChild(2));
    List<ChainStep> chain = List.of(new ConditionalStep(trueBranch, falseBranch));
    return new ElResolution(ElKind.CONDITIONAL, chain, null, UnresolvedReason.NONE, "");
  }

  private Branch resolveBranch(Node node) {
    Node value = node instanceof AstValue ? node : extractValueFromNode(node);
    if (value == null) {
      return new Branch(
          ElKind.UNRESOLVED, List.of(), null, UnresolvedReason.NOT_A_VALUE_EXPRESSION, "");
    }
    ChainWalk walk = walkChain(value);
    if (!walk.succeeded()) {
      return new Branch(ElKind.UNRESOLVED, List.of(), null, walk.reason(), walk.detail());
    }
    PropertyStep last = lastPropertyStep(walk.steps());
    return new Branch(
        classify(last),
        walk.steps(),
        new Terminal(last.declaringClass(), last.getter()),
        UnresolvedReason.NONE,
        "");
  }

  /**
   * Unwraps single-child wrappers only. Descending into a comparison or arithmetic node would
   * return whichever AstValue came first and silently drop every other operand in the branch.
   */
  private Node extractValueFromNode(Node node) {
    if (node instanceof AstValue) return node;
    return node.jjtGetNumChildren() == 1 ? extractValueFromNode(node.jjtGetChild(0)) : null;
  }

  private PropertyDescriptor findProperty(Class<?> clazz, String name) {
    try {
      for (PropertyDescriptor pd : Introspector.getBeanInfo(clazz).getPropertyDescriptors()) {
        if (pd.getName().equals(name)) return pd;
      }
    } catch (IntrospectionException ignored) {
    }
    return null;
  }

  private static final String IMPLICIT_CLASS_PROPERTY = "class";

  private Method findMethod(Class<?> clazz, String name) {
    // EL exposes an implicit 'class' property whose read method is java.lang.Object.getClass --
    // never an application method, so binding it would only ever produce an unresolvable target.
    if (IMPLICIT_CLASS_PROPERTY.equals(name)) return null;
    Method property = readMethodOf(clazz, name);
    return property != null ? property : noArgMethod(clazz, name);
  }

  private static Method readMethodOf(Class<?> clazz, String name) {
    try {
      for (PropertyDescriptor pd : Introspector.getBeanInfo(clazz).getPropertyDescriptors()) {
        if (pd.getName().equals(name) && pd.getReadMethod() != null) {
          return pd.getReadMethod();
        }
      }
    } catch (IntrospectionException ignored) {
    }
    return null;
  }

  /**
   * getMethod resolves an override to its most derived declaration; getMethods() does not order its
   * result, so scanning it can name a superclass as the declarer of a method the subclass
   * overrides. A covariant override also leaves a bridge behind, and the bridge reports Object as
   * its return type -- both fields this lookup exists to get right.
   */
  private static Method noArgMethod(Class<?> clazz, String name) {
    try {
      Method exact = clazz.getMethod(name);
      if (!exact.isBridge() && !exact.isSynthetic()) return exact;
    } catch (NoSuchMethodException ignored) {
    }
    return Arrays.stream(clazz.getMethods())
        .filter(m -> m.getName().equals(name) && m.getParameterCount() == 0)
        .filter(m -> !m.isBridge() && !m.isSynthetic())
        .findFirst()
        .orElse(null);
  }

  private String resolveElementTypeName(Class<?> receiver, Method m) {
    Class<?> el = GenericTypeResolver.resolveElementType(receiver, m);
    return el != null ? el.getName() : null;
  }

  private Node extractAstValue(Node root) {
    if (root == null || root.jjtGetNumChildren() == 0) return null;

    Node child = root.jjtGetChild(0);
    if (child instanceof AstDeferredExpression || child instanceof AstDynamicExpression) {
      if (child.jjtGetNumChildren() == 0) return null;
      child = child.jjtGetChild(0);
    }

    if (child instanceof AstValue) return child;
    return null;
  }

  private Class<?> resolveStep(Class<?> currentType, Node suffix) {
    if (suffix instanceof AstDotSuffix) {
      return resolveProperty(currentType, suffix.getImage());
    } else if (suffix instanceof AstBracketSuffix) {
      return resolveCollectionElement(currentType);
    }
    return null;
  }

  private Class<?> resolveProperty(Class<?> clazz, String propertyName) {
    try {
      BeanInfo beanInfo = Introspector.getBeanInfo(clazz);
      for (PropertyDescriptor pd : beanInfo.getPropertyDescriptors()) {
        if (pd.getName().equals(propertyName)) {
          Method readMethod = pd.getReadMethod();
          if (readMethod == null) return null;
          Class<?> returnType = readMethod.getReturnType();
          if (returnType == Object.class) return null;
          return returnType;
        }
      }
    } catch (IntrospectionException e) {
      // Cannot introspect
    }
    return null;
  }

  private Class<?> resolveCollectionElement(Class<?> collectionType) {
    if (collectionType.isArray()) {
      Class<?> component = collectionType.getComponentType();
      return component == Object.class ? null : component;
    }
    return null;
  }

  private Class<?> resolvePropertyThenElement(Class<?> clazz, String propertyName) {
    try {
      BeanInfo beanInfo = Introspector.getBeanInfo(clazz);
      for (PropertyDescriptor pd : beanInfo.getPropertyDescriptors()) {
        if (pd.getName().equals(propertyName)) {
          Method readMethod = pd.getReadMethod();
          if (readMethod == null) return null;
          return GenericTypeResolver.resolveElementType(readMethod);
        }
      }
    } catch (IntrospectionException e) {
      // Cannot introspect
    }
    return null;
  }

  public static class ResolvedMethod {
    private final Class<?> declaringClass;
    private final String methodName;

    public ResolvedMethod(Class<?> declaringClass, String methodName) {
      this.declaringClass = declaringClass;
      this.methodName = methodName;
    }

    public Class<?> getDeclaringClass() {
      return declaringClass;
    }

    public String getMethodName() {
      return methodName;
    }

    @Override
    public String toString() {
      return declaringClass.getName() + "." + methodName;
    }
  }
}
