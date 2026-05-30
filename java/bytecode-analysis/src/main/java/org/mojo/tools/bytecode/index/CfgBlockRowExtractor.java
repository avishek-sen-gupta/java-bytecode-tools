package org.mojo.tools.bytecode.index;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;
import org.mojo.tools.bytecode.ForwardTracer;
import org.mojo.tools.bytecode.StmtAnalyzer;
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
  @SuppressWarnings("unchecked")
  public List<List<String>> cfgBlockEdgeRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    String sig = method.getSignature().toString();
    Map<String, Object> trace = forwardTracer.buildBlockTrace(method);
    List<Map<String, Object>> edges = (List<Map<String, Object>>) trace.get("edges");
    List<List<String>> rows = new ArrayList<>();
    for (Map<String, Object> edge : edges) {
      String kind = (String) edge.getOrDefault("kind", "normal");
      String label = (String) edge.getOrDefault("label", "");
      rows.add(
          List.of(
              UUID.randomUUID().toString(),
              sig,
              (String) edge.get("fromBlock"),
              (String) edge.get("toBlock"),
              kind,
              label == null ? "" : label));
    }
    return rows;
  }

  /** Columns: id, method_sig, exception_type, handler_block_id */
  @SuppressWarnings("unchecked")
  public List<List<String>> cfgTrapRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    String sig = method.getSignature().toString();
    Map<String, Object> trace = forwardTracer.buildBlockTrace(method);
    List<Map<String, Object>> traps = (List<Map<String, Object>>) trace.get("traps");
    List<List<String>> rows = new ArrayList<>();
    for (Map<String, Object> trap : traps) {
      rows.add(
          List.of(
              UUID.randomUUID().toString(),
              sig,
              (String) trap.get("type"),
              (String) trap.get("handler")));
    }
    return rows;
  }

  /** Columns: id, method_sig, handler_block_id, covered_block_id */
  @SuppressWarnings("unchecked")
  public List<List<String>> cfgTrapCoversRows(SootMethod method) {
    if (!method.hasBody()) return List.of();
    String sig = method.getSignature().toString();
    Map<String, Object> trace = forwardTracer.buildBlockTrace(method);
    List<Map<String, Object>> traps = (List<Map<String, Object>>) trace.get("traps");
    List<List<String>> rows = new ArrayList<>();
    for (Map<String, Object> trap : traps) {
      String handlerId = (String) trap.get("handler");
      List<String> covered = (List<String>) trap.get("coveredBlocks");
      for (String coveredBlockId : covered) {
        rows.add(List.of(UUID.randomUUID().toString(), sig, handlerId, coveredBlockId));
      }
    }
    return rows;
  }
}
