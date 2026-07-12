package org.mojo.tools.bytecode.diagnostics;

import java.util.List;

/**
 * Result of {@link CallTargetRepetitionAnalyzer#analyze}. {@code repetitionRatio} is {@code
 * totalCallSites / distinctTargets} — how many call sites, on average, share each distinct target
 * method signature.
 */
public record CallTargetRepetitionReport(
    long totalCallSites, long distinctTargets, List<TargetCount> topTargets) {

  public double repetitionRatio() {
    return distinctTargets == 0 ? 0.0 : (double) totalCallSites / distinctTargets;
  }

  public record TargetCount(String targetMethodSignature, long callSiteCount) {}
}
