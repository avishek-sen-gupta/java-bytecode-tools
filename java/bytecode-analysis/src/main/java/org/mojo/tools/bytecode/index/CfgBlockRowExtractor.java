package org.mojo.tools.bytecode.index;

import java.util.ArrayList;
import java.util.List;
import java.util.UUID;
import org.mojo.tools.bytecode.ForwardTracer;
import org.mojo.tools.bytecode.StmtAnalyzer;
import org.mojo.tools.bytecode.output.BlockTrace;
import org.mojo.tools.bytecode.output.CfgEdge;
import org.mojo.tools.bytecode.output.TrapHandler;
import sootup.core.model.SootMethod;

/**
 * Extracts CFG block structure rows for persistence in the program model DB.
 *
 * <p>Uses {@link ForwardTracer#buildBlockTrace} — the same machinery as the {@code cfg-index}
 * command — so block IDs, T/F edge labels, trap gap-filling, and covered/handler block computation
 * are all consistent with cfg-index JSON output.
 */
public class CfgBlockRowExtractor {

  private final ForwardTracer forwardTracer;

  public CfgBlockRowExtractor() {
    this.forwardTracer = new ForwardTracer(new StmtAnalyzer());
  }

  /**
   * Columns: id, method_sig, from_block_id, to_block_id, kind, label
   *
   * <p>kind: "normal" | "trap"; label: "T" | "F" | "" (empty for unconditional edges)
   */
  public List<List<String>> cfgBlockEdgeRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    String sig = method.getSignature().toString();
    BlockTrace trace = forwardTracer.buildBlockTrace(method);
    List<List<String>> rows = new ArrayList<>();
    for (CfgEdge edge : trace.edges()) {
      String kind = edge.kind() != null ? edge.kind() : "normal";
      String label = edge.label() != null ? edge.label() : "";
      rows.add(
          List.of(
              UUID.randomUUID().toString(), sig, edge.fromBlock(), edge.toBlock(), kind, label));
    }
    return rows;
  }

  /** Columns: id, method_sig, exception_type, handler_block_id */
  public List<List<String>> cfgTrapRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    String sig = method.getSignature().toString();
    BlockTrace trace = forwardTracer.buildBlockTrace(method);
    List<List<String>> rows = new ArrayList<>();
    for (TrapHandler trap : trace.traps()) {
      rows.add(List.of(UUID.randomUUID().toString(), sig, trap.type(), trap.handler()));
    }
    return rows;
  }

  /** Columns: id, method_sig, handler_block_id, covered_block_id */
  public List<List<String>> cfgTrapCoversRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    String sig = method.getSignature().toString();
    BlockTrace trace = forwardTracer.buildBlockTrace(method);
    List<List<String>> rows = new ArrayList<>();
    for (TrapHandler trap : trace.traps()) {
      String handlerId = trap.handler();
      for (String coveredBlockId : trap.coveredBlocks()) {
        rows.add(List.of(UUID.randomUUID().toString(), sig, handlerId, coveredBlockId));
      }
    }
    return rows;
  }
}
