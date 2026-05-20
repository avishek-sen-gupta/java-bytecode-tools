package tools.bytecode.index;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.graph.BasicBlock;
import sootup.core.graph.StmtGraph;
import sootup.core.jimple.basic.Local;
import sootup.core.jimple.common.stmt.*;
import sootup.core.model.Body;
import sootup.core.model.SootMethod;
import sootup.core.types.ClassType;
import tools.bytecode.JimpleStmtJsonSerializer;
import tools.bytecode.StatementIdIndex;
import tools.bytecode.StmtAnalyzer;

public class StatementRowExtractor {

  private static final Logger log = LoggerFactory.getLogger(StatementRowExtractor.class);
  private static final ObjectMapper MAPPER = new ObjectMapper();
  private static final JimpleStmtJsonSerializer SERIALIZER = new JimpleStmtJsonSerializer();

  /** Columns: id, stmt_id, method_sig, ordinal, line, stmt_kind, jimple, ast, block_id */
  public List<List<String>> statementRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    return statementRows(method, StatementIdIndex.create(method));
  }

  private List<List<String>> statementRows(SootMethod method, StatementIdIndex idIndex) {
    Body body = method.getBody();
    StmtGraph<?> graph = body.getStmtGraph();
    StmtAnalyzer stmtAnalyzer = new StmtAnalyzer();
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();
    int ordinal = 0;

    for (BasicBlock<?> block : graph.getBlocksSorted()) {
      String blockLeaderId = null;
      for (Stmt stmt : block.getStmts()) {
        String stmtId = idIndex.globalId(stmt);
        if (blockLeaderId == null) blockLeaderId = stmtId;
        int line = stmtAnalyzer.stmtLine(stmt);
        String kind = stmt.getClass().getSimpleName();
        String jimple = stmt.toString();
        String ast = serializeAst(SERIALIZER, stmt);
        rows.add(
            List.of(
                UUID.randomUUID().toString(),
                stmtId,
                sig,
                String.valueOf(ordinal++),
                String.valueOf(line),
                kind,
                jimple,
                ast,
                blockLeaderId));
      }
    }
    return rows;
  }

  /** Columns: id, method_sig, from_stmt_id, to_stmt_id, edge_kind */
  public List<List<String>> cfgEdgeRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    return cfgEdgeRows(method, StatementIdIndex.create(method));
  }

  private List<List<String>> cfgEdgeRows(SootMethod method, StatementIdIndex idIndex) {
    Body body = method.getBody();
    StmtGraph<?> graph = body.getStmtGraph();
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();

    for (BasicBlock<?> block : graph.getBlocksSorted()) {
      Stmt tail = block.getTail();
      List<? extends BasicBlock<?>> succs = block.getSuccessors();
      boolean isBranch = tail instanceof JIfStmt && succs.size() == 2;

      String tailId = idIndex.globalId(tail);
      for (int i = 0; i < succs.size(); i++) {
        BasicBlock<?> succ = succs.get(i);
        String succHeadId = idIndex.globalId(succ.getHead());
        if (tailId == null || succHeadId == null) {
          log.warn("[cfg_edge] skipping edge with unmapped stmt in {}", sig);
          continue;
        }
        String kind = isBranch ? (i == 0 ? "true_branch" : "false_branch") : "normal";
        rows.add(List.of(UUID.randomUUID().toString(), sig, tailId, succHeadId, kind));
      }

      // Exception edges from block's exceptional successors
      exceptionalSuccessors(block)
          .forEach(
              (ClassType exType, BasicBlock<?> handlerBlock) -> {
                String handlerHeadId = idIndex.globalId(handlerBlock.getHead());
                if (tailId == null || handlerHeadId == null) {
                  log.warn("[cfg_edge] skipping exception edge with unmapped stmt in {}", sig);
                  return;
                }
                rows.add(
                    List.of(UUID.randomUUID().toString(), sig, tailId, handlerHeadId, "exception"));
              });
    }
    return rows;
  }

  /** Columns: id, method_sig, from_block_id, to_block_id, edge_kind */
  public List<List<String>> basicBlockEdgeRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    return basicBlockEdgeRows(method, StatementIdIndex.create(method));
  }

  private List<List<String>> basicBlockEdgeRows(SootMethod method, StatementIdIndex idIndex) {
    Body body = method.getBody();
    StmtGraph<?> graph = body.getStmtGraph();
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();

    for (BasicBlock<?> block : graph.getBlocksSorted()) {
      String fromBlockId = idIndex.globalId(block.getHead());
      Stmt tail = block.getTail();
      List<? extends BasicBlock<?>> succs = block.getSuccessors();
      boolean isBranch = tail instanceof JIfStmt && succs.size() == 2;

      for (int i = 0; i < succs.size(); i++) {
        BasicBlock<?> succ = succs.get(i);
        String toBlockId = idIndex.globalId(succ.getHead());
        if (fromBlockId == null || toBlockId == null) {
          log.warn("[bb_edge] skipping edge with unmapped stmt in {}", sig);
          continue;
        }
        String kind = isBranch ? (i == 0 ? "true_branch" : "false_branch") : "normal";
        rows.add(List.of(UUID.randomUUID().toString(), sig, fromBlockId, toBlockId, kind));
      }

      // Exception edges between blocks (mirrors cfgEdgeRows exception handling)
      exceptionalSuccessors(block)
          .forEach(
              (ClassType exType, BasicBlock<?> handlerBlock) -> {
                String toBlockId = idIndex.globalId(handlerBlock.getHead());
                if (fromBlockId == null || toBlockId == null) {
                  log.warn("[bb_edge] skipping exception edge with unmapped stmt in {}", sig);
                  return;
                }
                rows.add(
                    List.of(
                        UUID.randomUUID().toString(), sig, fromBlockId, toBlockId, "exception"));
              });
    }
    return rows;
  }

  /** Columns: id, method_sig, local_name, local_type */
  public List<List<String>> localRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    String sig = method.getSignature().toString();
    return method.getBody().getLocals().stream()
        .map(
            (Local local) ->
                List.of(
                    UUID.randomUUID().toString(), sig, local.getName(), local.getType().toString()))
        .collect(Collectors.toList());
  }

  /**
   * Columns: id, method_sig, exception_type, begin_stmt_id, end_stmt_id, handler_stmt_id
   *
   * <p>Note: SootUp 2.0's {@link Body} does not expose a {@code getTraps()} method. Trap boundaries
   * are instead encoded in the block-level {@code getExceptionalSuccessors()} map. We use
   * block.getHead() as begin_stmt_id and block.getTail() as end_stmt_id, which approximates the
   * bytecode trap-table range at block granularity.
   */
  public List<List<String>> trapRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    return trapRows(method, StatementIdIndex.create(method));
  }

  private List<List<String>> trapRows(SootMethod method, StatementIdIndex idIndex) {
    Body body = method.getBody();
    StmtGraph<?> graph = body.getStmtGraph();
    String sig = method.getSignature().toString();
    List<List<String>> rows = new ArrayList<>();

    for (BasicBlock<?> block : graph.getBlocksSorted()) {
      String beginId = idIndex.globalId(block.getHead());
      String endId = idIndex.globalId(block.getTail());
      exceptionalSuccessors(block)
          .forEach(
              (ClassType exType, BasicBlock<?> handlerBlock) -> {
                String handlerId = idIndex.globalId(handlerBlock.getHead());
                if (beginId == null || endId == null || handlerId == null) {
                  log.warn("[trap] skipping trap with unmapped stmt in {}", sig);
                  return;
                }
                rows.add(
                    List.of(
                        UUID.randomUUID().toString(),
                        sig,
                        exType.getFullyQualifiedName(),
                        beginId,
                        endId,
                        handlerId));
              });
    }
    return rows;
  }

  @SuppressWarnings("unchecked")
  // SootUp 2.0 getExceptionalSuccessors() returns a raw Map; cast is safe — keys are always
  // ClassType, values always BasicBlock
  private Map<ClassType, ? extends BasicBlock<?>> exceptionalSuccessors(BasicBlock<?> block) {
    return (Map<ClassType, ? extends BasicBlock<?>>) block.getExceptionalSuccessors();
  }

  private String serializeAst(JimpleStmtJsonSerializer serializer, Stmt stmt) {
    try {
      Map<String, Object> ast = serializer.serialize(stmt);
      return MAPPER.writeValueAsString(ast);
    } catch (Exception e) {
      return "{}";
    }
  }
}
