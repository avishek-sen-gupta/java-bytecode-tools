package tools.bytecode.cli;

import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.SerializationFeature;
import fr.inria.controlflow.ControlFlowBuilder;
import fr.inria.controlflow.ControlFlowGraph;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import picocli.CommandLine;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;
import spoon.Launcher;
import spoon.reflect.declaration.CtClass;
import spoon.reflect.declaration.CtMethod;
import tools.bytecode.cfg.SourceCfgAdapter;

@Command(
    name = "src-cfg",
    mixinStandardHelpOptions = true,
    description =
        "Build a source-level CFG for a single Java method using Spoon and emit xtrace-compatible"
            + " JSON.")
public class SrcCfgCommand implements Runnable {

  private static final String LOG_PREFIX = "[src-cfg]";

  @Option(
      names = "--source-root",
      required = true,
      description =
          "Top-level project directory; all <module>/src subdirs are added as source paths")
  Path sourceRoot;

  @Option(names = "--class", required = true, description = "Fully qualified class name")
  String className;

  @Option(names = "--method", required = true, description = "Method name (first match by name)")
  String methodName;

  @Option(names = "--output", description = "Write JSON to file (default: stdout)")
  Path output;

  private final ObjectMapper mapper = new ObjectMapper().enable(SerializationFeature.INDENT_OUTPUT);

  @Override
  public void run() {
    try {
      List<Path> sourceDirs = discoverSourceDirs(sourceRoot);
      System.err.println("[src-cfg] Found " + sourceDirs.size() + " source directories");

      Launcher launcher = new Launcher();
      launcher.getEnvironment().setNoClasspath(true);
      launcher.getEnvironment().setComplianceLevel(11);
      launcher.getEnvironment().setIgnoreDuplicateDeclarations(true);
      sourceDirs.forEach(d -> launcher.addInputResource(d.toString()));

      System.err.println("[src-cfg] Building Spoon model...");
      launcher.buildModel();

      CtClass<?> cls = launcher.getFactory().Class().get(className);
      if (cls == null) {
        System.err.println("[src-cfg] ERROR: class not found: " + className);
        System.exit(1);
      }

      List<CtMethod<?>> methods = cls.getMethodsByName(methodName);
      if (methods.isEmpty()) {
        System.err.println("[src-cfg] ERROR: method not found: " + methodName);
        System.exit(1);
      }
      CtMethod<?> method = methods.get(0);
      System.err.println("[src-cfg] Building CFG for " + className + "." + methodName);

      ControlFlowGraph cfg = new ControlFlowBuilder().build(method);
      Map<String, Object> result = SourceCfgAdapter.adapt(cfg, className, methodName);

      String json = mapper.writeValueAsString(result);
      if (output != null) {
        if (output.getParent() != null) {
          Files.createDirectories(output.getParent());
        }
        Files.writeString(output, json);
        System.err.println("[src-cfg] Written to " + output);
      } else {
        System.out.println(json);
      }
    } catch (IOException e) {
      System.err.println(LOG_PREFIX + " ERROR: " + e.getMessage());
      System.exit(1);
    }
  }

  private List<Path> discoverSourceDirs(Path root) throws IOException {
    try (var dirs = Files.list(root)) {
      return dirs.filter(Files::isDirectory)
          .map(d -> d.resolve("src"))
          .filter(Files::isDirectory)
          .toList();
    }
  }

  public static void main(String[] args) {
    System.exit(new CommandLine(new SrcCfgCommand()).execute(args));
  }
}
