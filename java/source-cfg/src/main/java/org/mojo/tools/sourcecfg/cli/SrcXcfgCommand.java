package org.mojo.tools.sourcecfg.cli;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.io.OutputStream;
import java.io.PrintWriter;
import java.nio.charset.Charset;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.concurrent.Callable;
import javax.tools.ToolProvider;
import org.mojo.tools.sourcecfg.AttributedSources;
import org.mojo.tools.sourcecfg.CallResolver;
import org.mojo.tools.sourcecfg.Declaration;
import org.mojo.tools.sourcecfg.DeclarationIndex;
import org.mojo.tools.sourcecfg.HierarchyIndex;
import org.mojo.tools.sourcecfg.RootSpecException;
import org.mojo.tools.sourcecfg.SignatureNamer;
import org.mojo.tools.sourcecfg.SourceDiscovery;
import org.mojo.tools.sourcecfg.SourceModel;
import org.mojo.tools.sourcecfg.SourceSpans;
import org.mojo.tools.sourcecfg.cfg.ExceptionTypes;
import org.mojo.tools.sourcecfg.cfg.MethodCfgBuilder;
import org.mojo.tools.sourcecfg.cfg.NodeKind;
import org.mojo.tools.sourcecfg.graph.GraphJsonWriter;
import org.mojo.tools.sourcecfg.graph.ProgramGraph;
import org.mojo.tools.sourcecfg.graph.ProgramGraphBuilder;
import picocli.CommandLine;
import picocli.CommandLine.Command;
import picocli.CommandLine.Model.CommandSpec;
import picocli.CommandLine.Option;
import picocli.CommandLine.ParameterException;
import picocli.CommandLine.Spec;

@Command(
    name = "src-xcfg",
    mixinStandardHelpOptions = true,
    description = {
      "Source-level interprocedural CFG from javac-attributed Java source.",
      "",
      "Nodes are source statements and whole conditions; calls are resolved by javac and",
      "dispatched by CHA over source classes. Methods without source are opaque nodes.",
      "Writes {root, nodes, edges} JSON; render it with src-xcfg-to-dot."
    })
public final class SrcXcfgCommand implements Callable<Integer> {
  static final int COMPILE_ERRORS = 3;
  private static final int REPORTED_ERRORS = 20;
  private static final double NANOS_PER_SECOND = 1e9;

  @Option(names = "--src", description = "Directory walked for .java files (repeatable)")
  List<Path> src = new ArrayList<>();

  @Option(names = "--src-root", description = "Use every src/main/java under DIR (repeatable)")
  List<Path> srcRoots = new ArrayList<>();

  @Option(names = "--cp", description = "Classpath string (repeatable)")
  List<String> classpath = new ArrayList<>();

  @Option(names = "--cp-dir", description = "Add every *.jar under DIR (repeatable)")
  List<Path> classpathDirs = new ArrayList<>();

  @Option(names = "--encoding", defaultValue = "UTF-8", description = "Source encoding")
  String encoding;

  @Option(
      names = "--root",
      required = true,
      description = "Full signature <C: R m(A)>, or pkg.Class#method")
  String root;

  @Option(
      names = "--output",
      defaultValue = "",
      description = "JSON output file (stdout if omitted)")
  String output;

  @Option(names = "--allow-errors", description = "Build even if the sources do not compile")
  boolean allowErrors;

  @Spec CommandSpec spec;

  @Override
  public Integer call() throws IOException {
    PrintWriter err = spec.commandLine().getErr();
    SourceDiscovery discovery = new SourceDiscovery();
    List<Path> files = discovery.javaFiles(src, srcRoots);
    List<String> entries = discovery.classpathEntries(classpath, classpathDirs);
    err.printf("[src-xcfg] %d source files, %d classpath entries%n", files.size(), entries.size());
    long started = System.nanoTime();
    AttributedSources sources =
        new SourceModel(ToolProvider.getSystemJavaCompiler())
            .compile(files, entries, Charset.forName(encoding));
    err.printf(
        "[src-xcfg] javac: %.1fs, %d compile errors%n",
        (System.nanoTime() - started) / NANOS_PER_SECOND, sources.errors().size());
    sources.errors().stream().limit(REPORTED_ERRORS).forEach(e -> err.println("  " + e));
    if (!sources.errors().isEmpty() && !allowErrors) {
      err.println(
          "[src-xcfg] the sources do not compile; fix the classpath or pass --allow-errors");
      err.flush();
      return COMPILE_ERRORS;
    }
    ProgramGraph graph = graph(sources, err);
    write(graph);
    err.printf(
        "[src-xcfg] %d methods with source, %d opaque%n",
        count(graph, NodeKind.ENTRY), count(graph, NodeKind.OPAQUE));
    err.flush();
    return CommandLine.ExitCode.OK;
  }

  private ProgramGraph graph(AttributedSources sources, PrintWriter err) {
    SignatureNamer namer = new SignatureNamer(sources);
    DeclarationIndex index = new DeclarationIndex(sources, namer);
    warnUnentered(index.unenteredClasses(), err);
    MethodCfgBuilder methods =
        new MethodCfgBuilder(
            new CallResolver(sources, namer, new HierarchyIndex(sources, namer)),
            new SourceSpans(sources),
            new ExceptionTypes(sources, namer));
    return new ProgramGraphBuilder(index, methods).build(rootDeclaration(index));
  }

  /** Loud, because a class missing from the graph is otherwise indistinguishable from dead code. */
  private void warnUnentered(List<String> unentered, PrintWriter err) {
    if (unentered.isEmpty()) {
      return;
    }
    err.printf(
        "[src-xcfg] WARNING: %d class%s not entered by javac (see compile errors, e.g. duplicate"
            + " class) and left out of the graph:%n",
        unentered.size(), unentered.size() == 1 ? " was" : "es were");
    unentered.stream().limit(REPORTED_ERRORS).forEach(c -> err.println("  " + c));
  }

  private Declaration rootDeclaration(DeclarationIndex index) {
    try {
      return index.root(root);
    } catch (RootSpecException e) {
      throw new ParameterException(spec.commandLine(), e.getMessage());
    }
  }

  private void write(ProgramGraph graph) throws IOException {
    GraphJsonWriter writer = new GraphJsonWriter(new ObjectMapper());
    if (output.isEmpty()) {
      spec.commandLine().getOut().print(writer.toJson(graph));
      spec.commandLine().getOut().flush();
      return;
    }
    Path path = Path.of(output).toAbsolutePath();
    Files.createDirectories(path.getParent());
    try (OutputStream out = Files.newOutputStream(path)) {
      writer.write(graph, out);
    }
  }

  private long count(ProgramGraph graph, NodeKind kind) {
    return graph.nodes().stream().filter(n -> n.cfg().kind() == kind).count();
  }

  public static void main(String[] args) {
    System.exit(new CommandLine(new SrcXcfgCommand()).execute(args));
  }
}
