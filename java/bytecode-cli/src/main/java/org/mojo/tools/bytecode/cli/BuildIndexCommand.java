package org.mojo.tools.bytecode.cli;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import org.mojo.tools.bytecode.index.IndexBuilder;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

@Command(
    name = "build-index",
    mixinStandardHelpOptions = true,
    description = "Serialize SootUp program model to TSV files for DuckDB ingestion")
public class BuildIndexCommand implements Callable<Integer> {

  @Option(
      names = {"--input", "-i"},
      required = true,
      description = "Application JAR or class directory (repeatable)",
      arity = "1..*")
  List<String> inputs = new ArrayList<>();

  @Option(
      names = {"--dependency", "-ld"},
      description = "Dependency JAR (repeatable)",
      arity = "0..*")
  List<String> dependencies = new ArrayList<>();

  @Option(
      names = {"--output-dir", "-d"},
      required = true,
      description = "Directory to write TSV files")
  Path outputDir;

  @Option(
      names = {"--scope"},
      description = "app | app+deps (default: app+deps)",
      defaultValue = "app+deps")
  String scope;

  @Override
  public Integer call() throws Exception {
    new IndexBuilder().build(inputs, dependencies, outputDir, scope);
    System.out.println("Index written to: " + outputDir);
    return 0;
  }
}
