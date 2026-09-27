package org.mojo.tools.bytecode.cli;

import java.util.List;
import org.mojo.tools.bytecode.el.ElPrecompute;
import picocli.CommandLine;
import picocli.CommandLine.*;

@Command(
    name = "bytecode",
    mixinStandardHelpOptions = true,
    description = {
      "SootUp-based interprocedural bytecode analysis.",
      "",
      "Usage: bytecode [--prefix <pkg.>]... <classpath> <subcommand> [options]",
      "",
      "  --prefix  Limit analysis to classes whose FQCN starts with this string.",
      "            Repeatable — a class is included if it matches any given prefix.",
      "            Without it, every class visible on the classpath is analyzed.",
      "  classpath Colon-separated compiled .class directories or jars.",
      "",
      "Subcommands: buildcg  buildcg-to  dump  cfg-root  ddg-inter-cfg  ddg-slice  symbol-types",
      "             call-target-repetition  el-precompute  portlet-map",
      "",
      "JSON-producing commands write to stdout by default; use --output <file> to write a file.",
      "cfg-root output feeds into the Python post-processing tools:",
      "  xtrace-slice | xtrace-semantic | xtrace-semantic-to-dot",
      "  frames-print"
    },
    subcommands = {
      DumpCommand.class,
      BuildCgCommand.class,
      BuildCgToCommand.class,
      CfgRootCommand.class,
      DdgInterCfgCommand.class,
      DdgSliceCommand.class,
      SymbolTypesCommand.class,
      CallTargetRepetitionCommand.class,
      ElPrecompute.class,
      PortletMapCommand.class
    })
public class CLI implements Runnable {

  @Option(
      names = "--prefix",
      description =
          "Limit analysis to classes whose FQCN starts with this prefix (repeatable — OR-matched)")
  List<String> prefixes = List.of();

  @Parameters(
      index = "0",
      defaultValue = "",
      description = "Classpath (colon-separated directories/jars). Not required for symbol-types.")
  String classpath;

  @Override
  public void run() {
    CommandLine.usage(this, System.err);
  }

  public static void main(String[] args) {
    System.exit(new CommandLine(new CLI()).execute(args));
  }
}
