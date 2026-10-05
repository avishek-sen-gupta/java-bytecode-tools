package org.mojo.tools.bytecode;

import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.Function;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.mojo.tools.bytecode.artifact.DdgEdge;
import org.mojo.tools.bytecode.artifact.DdgGraph;
import org.mojo.tools.bytecode.artifact.DdgNode;
import org.mojo.tools.bytecode.artifact.HeapEdge;
import sootup.core.jimple.basic.Local;
import sootup.core.model.SootMethod;

public class FieldDepEnricher {

  @FunctionalInterface
  public interface AliasCheck {
    boolean test(SootMethod methodA, Local localA, SootMethod methodB, Local localB);
  }

  private static final String INSTANCE_FIELD_REF = "instance_field_ref";
  private static final String STATIC_FIELD_REF = "static_field_ref";
  private static final Set<String> FIELD_REF_KINDS = Set.of(INSTANCE_FIELD_REF, STATIC_FIELD_REF);

  private final AliasCheck aliasCheck;
  private final Function<String, SootMethod> methodLookup;

  public FieldDepEnricher(AliasCheck aliasCheck, Function<String, SootMethod> methodLookup) {
    this.aliasCheck = aliasCheck;
    this.methodLookup = methodLookup;
  }

  public DdgGraph enrich(DdgGraph ddg, Set<String> inScopeMethodSigs) {
    Map<String, List<DdgNode>> writesByField = writesByField(ddg.nodes(), inScopeMethodSigs);
    List<DdgEdge> heapEdges =
        ddg.nodes().stream()
            .filter(readNode -> inScopeMethodSigs.contains(readNode.method()))
            .flatMap(readNode -> matchFieldRead(readNode, writesByField))
            .toList();

    List<DdgEdge> allEdges = Stream.concat(ddg.edges().stream(), heapEdges.stream()).toList();
    return new DdgGraph(ddg.nodes(), allEdges);
  }

  /**
   * In-scope field writes grouped by field signature, each group in node order. A field WRITE
   * carries the ref on the left: "recv.&lt;C: T f&gt; = $v".
   */
  private Map<String, List<DdgNode>> writesByField(
      List<DdgNode> nodes, Set<String> inScopeMethodSigs) {
    return nodes.stream()
        .filter(writeNode -> inScopeMethodSigs.contains(writeNode.method()))
        .filter(writeNode -> !fieldSignature(fieldRef(writeNode.leftOp())).isEmpty())
        .collect(Collectors.groupingBy(writeNode -> fieldSignature(fieldRef(writeNode.leftOp()))));
  }

  private Stream<DdgEdge> matchFieldRead(
      DdgNode readNode, Map<String, List<DdgNode>> writesByField) {
    // A field READ carries the ref on the right: "$v = recv.<C: T f>". Read off the operand the
    // producer derived from the AST, rather than matching the rendered statement, which also lets a
    // static field or an array-ref receiver be classified instead of silently failing a regex.
    Map<String, Object> read = fieldRef(readNode.rightOp());
    if (read.isEmpty()) return Stream.empty();

    String fieldSig = fieldSignature(read);
    if (fieldSig.isEmpty()) return Stream.empty();

    SootMethod readMethod = methodLookup.apply(readNode.method());
    Local readLocal = resolveLocal(readMethod, baseName(read));

    return writesByField.getOrDefault(fieldSig, List.of()).stream()
        .filter(
            writeNode -> mayAlias(writeNode, fieldRef(writeNode.leftOp()), readMethod, readLocal))
        .map(writeNode -> new DdgEdge(writeNode.id(), readNode.id(), new HeapEdge(fieldSig)));
  }

  /** A static field is one storage location, so only an instance field has a receiver to alias. */
  private boolean mayAlias(
      DdgNode writeNode, Map<String, Object> write, SootMethod readMethod, Local readLocal) {
    if (STATIC_FIELD_REF.equals(write.get("kind"))) return true;
    SootMethod writeMethod = methodLookup.apply(writeNode.method());
    Local writeLocal = resolveLocal(writeMethod, baseName(write));
    return aliasCheck.test(writeMethod, writeLocal, readMethod, readLocal);
  }

  private Map<String, Object> fieldRef(Map<String, Object> operand) {
    if (operand == null || !FIELD_REF_KINDS.contains(operand.get("kind"))) return Map.of();
    return operand;
  }

  private String fieldSignature(Map<String, Object> ref) {
    return ref.get("field") instanceof String field ? field : "";
  }

  /** The receiver local's name, or "" when the base is not a plain local. */
  @SuppressWarnings("unchecked")
  private String baseName(Map<String, Object> ref) {
    if (!(ref.get("base") instanceof Map<?, ?> base)) return "";
    Map<String, Object> baseOperand = (Map<String, Object>) base;
    if (!"local".equals(baseOperand.get("kind"))) return "";
    return baseOperand.get("name") instanceof String name ? name : "";
  }

  private static Local resolveLocal(SootMethod method, String name) {
    if (method == null || !method.hasBody()) return null;
    return method.getBody().getLocals().stream()
        .filter(l -> l.getName().equals(name))
        .findFirst()
        .orElse(null);
  }
}
