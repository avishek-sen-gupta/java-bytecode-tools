package tools.bytecode.cli;

import java.nio.file.Path;
import picocli.CommandLine.ArgGroup;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import tools.bytecode.BytecodeTracer;
import tools.bytecode.FilterConfig;
import tools.bytecode.ForwardTracer;

@Command(
    name = "xtrace",
    mixinStandardHelpOptions = true,
    description = {
      "Forward interprocedural trace — DFS from an entry point through all reachable callees.",
      "",
      "Two-pass pipeline:",
      "  1. Discover — DFS over the call graph; classifies each reachable method as",
      "               normal, cycle, or filtered.",
      "  2. Build   — constructs a CFG-rich body for the root method; all other callees",
      "               are emitted as lightweight ref leaves with full bodies in refIndex.",
      "",
      "Output envelope: {\"trace\": <root-body>, \"refIndex\": {\"<sig>\": <body>, ...}}",
      "  ref      — non-root callee (body in refIndex; expand with ftrace-expand-refs)",
      "  cycle    — recursive edge; emitted as a leaf, not expanded",
      "  filtered — excluded by --filter; emitted as a leaf, not expanded",
      "",
      "Typical pipeline:",
      "  xtrace ... | ftrace-slice --to <class> | ftrace-expand-refs | ftrace-semantic |"
          + " ftrace-to-dot"
    })
class XtraceCommand extends BaseCommand {

  static class EntryPoint {
    @Option(names = "--from-line", description = "Source line in --from class")
    int fromLine = -1;

    @Option(names = "--from-method", description = "Entry-point method name")
    String fromMethod;
  }

  @Option(names = "--from", required = true, description = "Entry-point class")
  String fromClass;

  @ArgGroup(exclusive = true, multiplicity = "1")
  EntryPoint entryPoint;

  @Option(names = "--filter", description = "JSON filter file with allow/stop prefix arrays")
  Path filterFile;

  @Option(names = "--call-graph", required = true, description = "Path to call graph JSON file")
  Path callGraphFile;

  @Option(names = "--cfg-output", required = true, description = "Write CFG envelope JSON here")
  Path cfgOutput;

  @Option(
      names = "--stmt-ast-output",
      required = true,
      description = "Write statement AST sidecar JSON here")
  Path stmtAstOutput;

  @Override
  public void run() {
    try {
      var tracer = new BytecodeTracer(parent.classpath, parent.prefix, callGraphFile);
      FilterConfig filter = FilterConfig.load(filterFile);
      ForwardTracer.TraceArtifacts artifacts =
          entryPoint.fromMethod != null
              ? new ForwardTracer(tracer)
                  .traceForwardArtifacts(fromClass, entryPoint.fromMethod, filter)
              : new ForwardTracer(tracer)
                  .traceForwardArtifacts(fromClass, entryPoint.fromLine, filter);
      writeJson(cfgOutput, artifacts.cfg(), "CFG output");
      writeJson(stmtAstOutput, artifacts.stmtAst(), "Stmt AST output");
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      System.exit(1);
    }
  }
}
