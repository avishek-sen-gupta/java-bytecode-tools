package org.mojo.tools.bytecode.cli;

import org.mojo.tools.bytecode.BytecodeTracer;
import org.mojo.tools.bytecode.diagnostics.CallTargetRepetitionAnalyzer;
import org.mojo.tools.bytecode.diagnostics.CallTargetRepetitionReport;
import picocli.CommandLine.Command;

@Command(
    name = "call-target-repetition",
    mixinStandardHelpOptions = true,
    description = {
      "Diagnostic: measures how much virtual/interface call sites collapse onto the same",
      "target method signature. Not part of buildcg — used to validate whether memoizing",
      "SootUp CHA's per-call-site candidate resolution by target method signature would be",
      "worth pursuing."
    })
class CallTargetRepetitionCommand extends BaseCommand {

  @Override
  public void run() {
    BytecodeTracer tracer = createTracer();
    CallTargetRepetitionAnalyzer analyzer =
        new CallTargetRepetitionAnalyzer(tracer.getStmtAnalyzer());
    CallTargetRepetitionReport report = analyzer.analyze(tracer.getProjectClasses());

    System.out.printf("Total virtual/interface call sites: %d%n", report.totalCallSites());
    System.out.printf("Distinct target method signatures:  %d%n", report.distinctTargets());
    System.out.printf(
        "Repetition ratio (call sites / distinct targets): %.2fx%n", report.repetitionRatio());
    System.out.println();
    System.out.println("Top " + report.topTargets().size() + " most-repeated call targets:");
    report
        .topTargets()
        .forEach(
            t -> System.out.printf("  %6d  %s%n", t.callSiteCount(), t.targetMethodSignature()));
  }
}
