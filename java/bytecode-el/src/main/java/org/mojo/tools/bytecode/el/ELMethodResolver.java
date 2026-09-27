package org.mojo.tools.bytecode.el;

import com.sun.el.parser.*;
import java.beans.BeanInfo;
import java.beans.IntrospectionException;
import java.beans.Introspector;
import java.beans.PropertyDescriptor;
import java.io.StringReader;
import java.lang.reflect.Method;
import java.util.ArrayList;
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
      return ElResolution.unresolved("parse error: " + e.getMessage());
    }

    // Handle AstChoice (ternary) at the top level
    if (ast.jjtGetNumChildren() > 0) {
      Node wrapped = ast.jjtGetChild(0);
      if (wrapped instanceof AstDeferredExpression || wrapped instanceof AstDynamicExpression) {
        if (wrapped.jjtGetNumChildren() > 0 && wrapped.jjtGetChild(0) instanceof AstChoice) {
          return resolveConditional(wrapped.jjtGetChild(0));
        }
      }
    }

    // Walk the AstValue chain
    Node valueNode = extractAstValue(ast);
    if (valueNode == null) return ElResolution.unresolved("not a value expression");

    int childCount = valueNode.jjtGetNumChildren();
    if (childCount < 1) return ElResolution.unresolved("empty expression");

    Node first = valueNode.jjtGetChild(0);
    if (!(first instanceof AstIdentifier))
      return ElResolution.unresolved("does not start with identifier");

    String beanName = first.getImage();
    Class<?> currentType = beanRegistry.get(beanName);
    if (currentType == null) return ElResolution.unresolved("unknown bean: " + beanName);

    List<ChainStep> steps = new ArrayList<>();
    boolean hasBracket = false;
    String lastPropertyName = null;
    Class<?> lastPropertyOwner = null;

    for (int i = 1; i < childCount; i++) {
      Node suffix = valueNode.jjtGetChild(i);
      if (suffix instanceof AstDotSuffix) {
        String prop = suffix.getImage();
        Class<?> owner = currentType;
        Method readMethod = findMethod(currentType, prop);
        if (readMethod == null) {
          return ElResolution.unresolved(
              "no getter or method for '" + prop + "' on " + currentType.getName());
        }
        Class<?> returnType = GenericTypeResolver.resolveReturnType(owner, readMethod);
        String elementType = resolveElementTypeName(owner, readMethod);
        steps.add(
            new PropertyStep(
                prop,
                owner.getName(),
                readMethod.getName(),
                returnType == void.class ? "void" : returnType.getName(),
                elementType));
        lastPropertyName = prop;
        lastPropertyOwner = owner;
        currentType = returnType;
      } else if (suffix instanceof AstBracketSuffix) {
        hasBracket = true;
        Class<?> elementClass = null;
        if (lastPropertyName != null && lastPropertyOwner != null) {
          Method m = findMethod(lastPropertyOwner, lastPropertyName);
          if (m != null) {
            elementClass = GenericTypeResolver.resolveElementType(lastPropertyOwner, m);
          }
        }
        if (elementClass == null) {
          return ElResolution.unresolved(
              "cannot resolve element type after [i] on " + currentType.getName());
        }
        steps.add(new IndexStep(elementClass.getName()));
        currentType = elementClass;
        lastPropertyName = null;
        lastPropertyOwner = null;
      }
    }

    if (steps.isEmpty()) return ElResolution.unresolved("no chain steps resolved");

    // Determine terminal and kind
    PropertyStep last = null;
    for (int i = steps.size() - 1; i >= 0; i--) {
      if (steps.get(i) instanceof PropertyStep ps) {
        last = ps;
        break;
      }
    }
    if (last == null) return ElResolution.unresolved("chain ends in non-property step");

    ResolvedMethod terminal = new ResolvedMethod(lastPropertyOwner, last.getter());
    ElKind kind;
    if (hasBracket) {
      kind = ElKind.VALUE;
    } else if ("void".equals(last.returnType())) {
      kind = ElKind.ACTION;
    } else if (last.getter().startsWith("get") || last.getter().startsWith("is")) {
      kind = ElKind.VALUE;
    } else {
      kind = ElKind.AMBIGUOUS;
    }

    return new ElResolution(kind, steps, terminal, null);
  }

  private ElResolution resolveConditional(Node choiceNode) {
    // AstChoice has 3 children: condition, true-expr, false-expr
    if (choiceNode.jjtGetNumChildren() < 3) {
      return ElResolution.unresolved("malformed ternary");
    }
    List<ChainStep> trueSteps = resolveBranch(choiceNode.jjtGetChild(1));
    List<ChainStep> falseSteps = resolveBranch(choiceNode.jjtGetChild(2));
    List<ChainStep> chain = List.of(new ConditionalStep(trueSteps, falseSteps));
    return new ElResolution(ElKind.CONDITIONAL, chain, null, null);
  }

  private List<ChainStep> resolveBranch(Node node) {
    Node value = node instanceof AstValue ? node : extractValueFromNode(node);
    if (value == null) return List.of();
    return walkValue(value);
  }

  private Node extractValueFromNode(Node node) {
    for (int i = 0; i < node.jjtGetNumChildren(); i++) {
      Node child = node.jjtGetChild(i);
      if (child instanceof AstValue) return child;
      Node found = extractValueFromNode(child);
      if (found != null) return found;
    }
    return null;
  }

  private List<ChainStep> walkValue(Node valueNode) {
    int childCount = valueNode.jjtGetNumChildren();
    if (childCount < 1) return List.of();
    Node first = valueNode.jjtGetChild(0);
    if (!(first instanceof AstIdentifier)) return List.of();
    String beanName = first.getImage();
    Class<?> currentType = beanRegistry.get(beanName);
    if (currentType == null) return List.of();
    List<ChainStep> steps = new ArrayList<>();
    Class<?> lastOwner = null;
    String lastProp = null;
    for (int i = 1; i < childCount; i++) {
      Node suffix = valueNode.jjtGetChild(i);
      if (suffix instanceof AstDotSuffix) {
        String prop = suffix.getImage();
        Method m = findMethod(currentType, prop);
        if (m == null) return steps;
        Class<?> ret = GenericTypeResolver.resolveReturnType(currentType, m);
        String elType = resolveElementTypeName(currentType, m);
        steps.add(
            new PropertyStep(
                prop,
                currentType.getName(),
                m.getName(),
                ret == void.class ? "void" : ret.getName(),
                elType));
        lastOwner = currentType;
        lastProp = prop;
        currentType = ret;
      } else if (suffix instanceof AstBracketSuffix) {
        if (lastProp != null && lastOwner != null) {
          Method mth = findMethod(lastOwner, lastProp);
          if (mth != null) {
            Class<?> el = GenericTypeResolver.resolveElementType(lastOwner, mth);
            if (el != null) {
              steps.add(new IndexStep(el.getName()));
              currentType = el;
            }
          }
        }
        lastOwner = null;
        lastProp = null;
      }
    }
    return steps;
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

  private Method findMethod(Class<?> clazz, String name) {
    // First check via Introspector (covers get*/is* properties)
    try {
      for (PropertyDescriptor pd : Introspector.getBeanInfo(clazz).getPropertyDescriptors()) {
        if (pd.getName().equals(name) && pd.getReadMethod() != null) {
          return pd.getReadMethod();
        }
      }
    } catch (IntrospectionException ignored) {
    }
    // Fallback: direct method lookup by name (handles void and non-getter methods)
    for (Method m : clazz.getMethods()) {
      if (m.getName().equals(name) && m.getParameterCount() == 0) {
        return m;
      }
    }
    return null;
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
