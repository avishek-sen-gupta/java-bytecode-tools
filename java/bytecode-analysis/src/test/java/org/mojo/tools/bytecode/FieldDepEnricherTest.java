package org.mojo.tools.bytecode;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;
import org.mojo.tools.bytecode.artifact.*;

class FieldDepEnricherTest {

  private static final String METHOD_A = "<com.example.A: void set(int)>";
  private static final String METHOD_B = "<com.example.B: int get()>";
  private static final String FIELD = "<com.example.A: int count>";

  private static DdgNode node(String methodSig, String localId, String stmt) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        stmt,
        -1,
        StmtKind.ASSIGN,
        Map.of(),
        null,
        null,
        null,
        null,
        "",
        List.of());
  }

  private static Map<String, Object> local(String name) {
    return Map.of("kind", "local", "name", name, "type", "int");
  }

  /** An instance_field_ref operand, exactly as ValueToMap emits one from the AST. */
  private static Map<String, Object> fieldRef(String field, String baseLocal) {
    return Map.of("kind", "instance_field_ref", "field", field, "base", local(baseLocal));
  }

  /** "base.&lt;field&gt; = value" -- the ref is the LEFT operand of a field write. */
  private static DdgNode fieldWriteNode(
      String methodSig, String localId, String field, String baseLocal, String valueLocal) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        baseLocal + "." + field + " = " + valueLocal,
        -1,
        StmtKind.ASSIGN,
        Map.of(),
        fieldRef(field, baseLocal),
        local(valueLocal),
        null,
        null,
        "",
        List.of());
  }

  /** "lhs = base.&lt;field&gt;" -- the ref is the RIGHT operand of a field read. */
  private static DdgNode fieldReadNode(
      String methodSig, String localId, String field, String baseLocal, String lhsLocal) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        lhsLocal + " = " + baseLocal + "." + field,
        -1,
        StmtKind.ASSIGN,
        Map.of(),
        local(lhsLocal),
        fieldRef(field, baseLocal),
        null,
        null,
        lhsLocal,
        List.of());
  }

  /** A static_field_ref operand, exactly as ValueToMap emits one: no base. */
  private static Map<String, Object> staticFieldRef(String field) {
    return Map.of("kind", "static_field_ref", "field", field);
  }

  private static DdgNode staticFieldWriteNode(
      String methodSig, String localId, String field, String valueLocal) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        field + " = " + valueLocal,
        -1,
        StmtKind.ASSIGN,
        Map.of(),
        staticFieldRef(field),
        local(valueLocal),
        null,
        null,
        "",
        List.of());
  }

  private static DdgNode staticFieldReadNode(
      String methodSig, String localId, String field, String lhsLocal) {
    return new DdgNode(
        methodSig + "#" + localId,
        methodSig,
        localId,
        lhsLocal + " = " + field,
        -1,
        StmtKind.ASSIGN,
        Map.of(),
        local(lhsLocal),
        staticFieldRef(field),
        null,
        null,
        lhsLocal,
        List.of());
  }

  @Test
  void emitsHeapEdgeForAliasingFieldReadWritePair() {
    DdgNode writeNode2 =
        fieldWriteNode(METHOD_A, "w0", "<com.example.A: int count>", "r0", "delta");
    DdgNode readNode2 = fieldReadNode(METHOD_B, "r0", "<com.example.A: int count>", "r1", "$count");

    DdgGraph ddg = new DdgGraph(List.of(writeNode2, readNode2), List.of());
    // AliasCheck that always returns true (may-alias)
    FieldDepEnricher enricher = new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A, METHOD_B));

    assertEquals(1, enriched.edges().size());
    DdgEdge edge = enriched.edges().get(0);
    assertEquals(METHOD_A + "#w0", edge.from());
    assertEquals(METHOD_B + "#r0", edge.to());
    assertInstanceOf(HeapEdge.class, edge.edgeInfo());
    assertEquals("<com.example.A: int count>", ((HeapEdge) edge.edgeInfo()).field());
  }

  @Test
  void noEdgeWhenAliasCheckReturnsFalse() {
    DdgNode writeNode = fieldWriteNode(METHOD_A, "w0", "<com.example.A: int count>", "r0", "delta");
    DdgNode readNode = fieldReadNode(METHOD_B, "r0", "<com.example.A: int count>", "r1", "$count");

    DdgGraph ddg = new DdgGraph(List.of(writeNode, readNode), List.of());
    // AliasCheck that always returns false (no alias)
    FieldDepEnricher enricher = new FieldDepEnricher((mA, lA, mB, lB) -> false, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A, METHOD_B));

    assertTrue(enriched.edges().isEmpty(), "no heap edge expected when alias check returns false");
  }

  @Test
  void outOfScopeWriteExcludedInBoundedMode() {
    DdgNode writeNode = fieldWriteNode(METHOD_A, "w0", "<com.example.A: int count>", "r0", "delta");
    DdgNode readNode = fieldReadNode(METHOD_B, "r0", "<com.example.A: int count>", "r1", "$count");

    DdgGraph ddg = new DdgGraph(List.of(writeNode, readNode), List.of());
    FieldDepEnricher enricher = new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    // METHOD_A not in scope — write node excluded
    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_B));

    assertTrue(enriched.edges().isEmpty(), "write node out of scope must be excluded");
  }

  @Test
  void inScopeWriteIncludedWhenBothInScope() {
    DdgNode writeNode = fieldWriteNode(METHOD_A, "w0", "<com.example.A: int count>", "r0", "delta");
    DdgNode readNode = fieldReadNode(METHOD_B, "r0", "<com.example.A: int count>", "r1", "$count");

    DdgGraph ddg = new DdgGraph(List.of(writeNode, readNode), List.of());
    FieldDepEnricher enricher = new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A, METHOD_B));

    assertEquals(1, enriched.edges().size());
  }

  @Test
  void existingEdgesArePreserved() {
    DdgNode writeNode = fieldWriteNode(METHOD_A, "w0", "<com.example.A: int count>", "r0", "delta");
    DdgNode readNode = fieldReadNode(METHOD_B, "r0", "<com.example.A: int count>", "r1", "$count");
    DdgEdge existing = new DdgEdge(METHOD_A + "#w0", METHOD_A + "#w1", new LocalEdge());

    DdgGraph ddg = new DdgGraph(List.of(writeNode, readNode), List.of(existing));
    FieldDepEnricher enricher = new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A, METHOD_B));

    assertEquals(2, enriched.edges().size());
    assertTrue(enriched.edges().contains(existing), "existing edge must be preserved");
  }

  @Test
  void doesNotMutateInputGraph() {
    DdgNode writeNode = fieldWriteNode(METHOD_A, "w0", "<com.example.A: int count>", "r0", "delta");
    DdgNode readNode = fieldReadNode(METHOD_B, "r0", "<com.example.A: int count>", "r1", "$count");

    DdgGraph ddg = new DdgGraph(List.of(writeNode, readNode), List.of());
    FieldDepEnricher enricher = new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    enricher.enrich(ddg, Set.of(METHOD_A, METHOD_B));

    assertTrue(ddg.edges().isEmpty(), "input graph must not be mutated");
  }

  @Test
  void staticFieldReadIsLinkedToItsWriteWithoutConsultingAliasCheck() {
    String clinit = "<com.example.A: void <clinit>()>";
    String staticField = "<com.example.A: java.lang.String CODE>";
    DdgNode writeNode = staticFieldWriteNode(clinit, "s1", staticField, "$stack0");
    DdgNode readNode = staticFieldReadNode(METHOD_B, "s0", staticField, "$stack1");

    DdgGraph ddg = new DdgGraph(List.of(writeNode, readNode), List.of());
    // A static field is one storage location, so there is no receiver for an alias check to judge.
    FieldDepEnricher enricher = new FieldDepEnricher((mA, lA, mB, lB) -> false, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(clinit, METHOD_B));

    assertEquals(
        List.of(new DdgEdge(clinit + "#s1", METHOD_B + "#s0", new HeapEdge(staticField))),
        enriched.edges());
  }

  @Test
  void staticFieldReadIsNotLinkedToAWriteOfAnotherStaticField() {
    String clinit = "<com.example.A: void <clinit>()>";
    DdgNode writeNode =
        staticFieldWriteNode(clinit, "s1", "<com.example.A: java.lang.String OTHER>", "$stack0");
    DdgNode readNode =
        staticFieldReadNode(METHOD_B, "s0", "<com.example.A: java.lang.String CODE>", "$stack1");

    DdgGraph ddg = new DdgGraph(List.of(writeNode, readNode), List.of());
    FieldDepEnricher enricher = new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(clinit, METHOD_B));

    assertTrue(enriched.edges().isEmpty(), "a different static field must not be linked");
  }

  /** Counts every walk over the node list, so a test can see how often the enricher scans it. */
  private static final class TraversalCountingList extends java.util.AbstractList<DdgNode> {
    private final List<DdgNode> backing;
    int traversals = 0;

    TraversalCountingList(List<DdgNode> backing) {
      this.backing = backing;
    }

    @Override
    public DdgNode get(int index) {
      return backing.get(index);
    }

    @Override
    public int size() {
      return backing.size();
    }

    @Override
    public java.util.Iterator<DdgNode> iterator() {
      traversals++;
      return backing.iterator();
    }
  }

  private static int traversalsToEnrich(int fieldReads) {
    DdgNode write = fieldWriteNode(METHOD_A, "w0", FIELD, "r0", "delta");
    List<DdgNode> reads =
        java.util.stream.IntStream.range(0, fieldReads)
            .mapToObj(i -> fieldReadNode(METHOD_B, "r" + i, FIELD, "r1", "$count" + i))
            .toList();
    TraversalCountingList nodes =
        new TraversalCountingList(
            java.util.stream.Stream.concat(java.util.stream.Stream.of(write), reads.stream())
                .toList());
    new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null)
        .enrich(new DdgGraph(nodes, List.of()), Set.of(METHOD_A, METHOD_B));
    return nodes.traversals;
  }

  @Test
  void theNodeListIsNotRescannedForEachFieldRead() {
    assertEquals(
        traversalsToEnrich(1),
        traversalsToEnrich(5),
        "writes are looked up by field; scanning every node per read is quadratic in the DDG");
  }

  @Test
  void eachReadIsLinkedToItsFieldsWritesInNodeOrder() {
    String otherField = "<com.example.A: int other>";
    DdgNode firstWrite = fieldWriteNode(METHOD_A, "w0", FIELD, "r0", "delta");
    DdgNode otherWrite = fieldWriteNode(METHOD_A, "w1", otherField, "r0", "delta");
    DdgNode secondWrite = fieldWriteNode(METHOD_A, "w2", FIELD, "r0", "delta");
    DdgNode read = fieldReadNode(METHOD_B, "r0", FIELD, "r1", "$count");
    DdgNode otherRead = fieldReadNode(METHOD_B, "r1", otherField, "r1", "$other");

    DdgGraph enriched =
        new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null)
            .enrich(
                new DdgGraph(
                    List.of(firstWrite, read, otherWrite, otherRead, secondWrite), List.of()),
                Set.of(METHOD_A, METHOD_B));

    assertEquals(
        List.of(
            new DdgEdge(firstWrite.id(), read.id(), new HeapEdge(FIELD)),
            new DdgEdge(secondWrite.id(), read.id(), new HeapEdge(FIELD)),
            new DdgEdge(otherWrite.id(), otherRead.id(), new HeapEdge(otherField))),
        enriched.edges());
  }

  @Test
  void emptyDdgReturnsEmptyDdg() {
    DdgGraph ddg = new DdgGraph(List.of(), List.of());
    FieldDepEnricher enricher = new FieldDepEnricher((mA, lA, mB, lB) -> true, sig -> null);

    DdgGraph enriched = enricher.enrich(ddg, Set.of(METHOD_A));

    assertTrue(enriched.nodes().isEmpty());
    assertTrue(enriched.edges().isEmpty());
  }
}
