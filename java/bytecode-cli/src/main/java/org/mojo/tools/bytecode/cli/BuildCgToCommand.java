package org.mojo.tools.bytecode.cli;

import com.fasterxml.jackson.core.JsonEncoding;
import com.fasterxml.jackson.core.JsonGenerator;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Set;
import org.mojo.tools.bytecode.BackwardCallGraphBuilder;
import org.mojo.tools.bytecode.CallGraphBuilder;
import org.mojo.tools.bytecode.cli.output.CallGraphJsonWriter;
import picocli.CommandLine.Command;
import picocli.CommandLine.Model.CommandSpec;
import picocli.CommandLine.Option;
import picocli.CommandLine.ParameterException;
import picocli.CommandLine.Spec;

@Command(
    name = "buildcg-to",
    mixinStandardHelpOptions = true,
    description = {
      "Build the call graph restricted to the methods that can REACH given targets.",
      "",
      "Answers 'who calls this?' without building the whole-program call graph. CHA is never",
      "  run: an index of every call site is built in one parallel pass, then the search walks",
      "  BACKWARD from the targets, resolving each step with the inverse of CHA's rule. Every",
      "  hierarchy query is rooted at the target's own class, not at a call site's declared",
      "  type, which is where whole-program CHA spends its time.",
      "",
      "Output: the same JSON schema as buildcg, plus 'seededTo' naming the resolved targets.",
      "",
      "PATH EDGES ONLY. A caller's call sites that are NOT on a path to a target are absent, so",
      "  a consumer rendering a method's children must say so rather than present it as fully",
      "  expanded. 'seededTo' is how it knows.",
      "",
      "The output answers BACKWARD queries only (calltree --to-method/--to-class), and answers",
      "  them for ANY method present in it, not just the targets: if a method is in the slice it",
      "  reaches a target, so all of its callers are in the slice too. Forward queries are",
      "  refused by every consumer -- use buildcg for those.",
      "",
      "The search is UNBOUNDED. A target that most of the program reaches costs roughly what a",
      "  whole-program build costs; per-level frontier sizes are logged so that is visible while",
      "  it happens.",
      "",
      "LIMITATION: a <clinit> target is unreachable by this search. SootUp draws call-graph edges",
      "  into a static initialiser from a field read or a 'new', never from an invoke expression,",
      "  so the backward walk -- which only inverts invoke resolution -- cannot see them. A target",
      "  reached only through a <clinit> yields fewer callers than whole-program buildcg would"
          + " show",
      "  for the same method."
    })
class BuildCgToCommand extends BaseCommand {

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Option(
      names = "--to",
      description =
          "A backward-search target: a full method signature '<C: R m(A)>' or a class FQCN"
              + " meaning every non-abstract, non-bridge, non-<clinit> method it declares."
              + " Repeatable, and additive with --to-seeds.")
  List<String> targets = List.of();

  @Option(
      names = "--to-seeds",
      description =
          "File of targets, one per line, same grammar as --to. Blank lines and lines starting"
              + " with # are ignored. Additive with --to.")
  Path targetsFile;

  @Spec CommandSpec spec;

  @Override
  public void run() {
    try {
      List<String> specs = allSpecs();
      if (specs.isEmpty()) {
        throw new ParameterException(spec.commandLine(), "buildcg-to requires --to or --to-seeds");
      }
      CallGraphBuilder.CallGraphResult result = buildSlice(specs);
      write(result);
    } catch (ParameterException e) {
      throw e;
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  /**
   * An unmatched or malformed target is USER INPUT, not a defect: {@link ParameterException} is
   * picocli's idiom for that, and its handler prints the message with no stack trace. Anything else
   * -- a SootUp failure, an I/O error -- is a genuine defect and must stay loud.
   */
  private CallGraphBuilder.CallGraphResult buildSlice(List<String> specs) {
    try {
      return new BackwardCallGraphBuilder(createTracer(false)).buildBackwardSlice(specs);
    } catch (IllegalArgumentException e) {
      throw new ParameterException(spec.commandLine(), e.getMessage());
    }
  }

  private List<String> allSpecs() throws IOException {
    Set<String> specs = new LinkedHashSet<>(targets);
    if (targetsFile != null) {
      for (String line : Files.readAllLines(targetsFile)) {
        String s = line.trim();
        if (!s.isEmpty() && !s.startsWith("#")) specs.add(s);
      }
    }
    return List.copyOf(specs);
  }

  private void write(CallGraphBuilder.CallGraphResult result) throws IOException {
    CallGraphJsonWriter writer = new CallGraphJsonWriter();
    if (output == null) {
      try (JsonGenerator gen = mapper.createGenerator(System.out, JsonEncoding.UTF8)) {
        writer.write(gen, result);
      }
      System.out.println();
      return;
    }
    Path parentDir = output.getParent();
    if (parentDir != null) Files.createDirectories(parentDir);
    try (JsonGenerator gen = mapper.createGenerator(output.toFile(), JsonEncoding.UTF8)) {
      writer.write(gen, result);
    }
    System.err.println("Wrote backward-sliced call graph to " + output);
  }
}
