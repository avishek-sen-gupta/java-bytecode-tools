package org.mojo.tools.sourcecfg;

import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.util.JavacTask;
import com.sun.source.util.Trees;
import java.io.File;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.Charset;
import java.nio.file.Path;
import java.util.List;
import java.util.Optional;
import java.util.stream.Stream;
import java.util.stream.StreamSupport;
import javax.tools.Diagnostic;
import javax.tools.DiagnosticCollector;
import javax.tools.JavaCompiler;
import javax.tools.JavaFileObject;
import javax.tools.StandardJavaFileManager;

/**
 * The only javac invocation: parse and attribute, never generate bytecode. Classpath entries are
 * read as class-file symbols only.
 */
public final class SourceModel {
  private final JavaCompiler compiler;

  public SourceModel(JavaCompiler compiler) {
    this.compiler = compiler;
  }

  public AttributedSources compile(List<Path> files, List<String> classpath, Charset encoding) {
    DiagnosticCollector<JavaFileObject> diagnostics = new DiagnosticCollector<>();
    StandardJavaFileManager fileManager =
        compiler.getStandardFileManager(diagnostics, null, encoding);
    JavacTask task =
        (JavacTask)
            compiler.getTask(
                null,
                fileManager,
                diagnostics,
                options(classpath, encoding),
                null,
                fileManager.getJavaFileObjectsFromPaths(files));
    List<CompilationUnitTree> units = parse(task);
    analyze(task);
    return new AttributedSources(
        units, Trees.instance(task), task.getElements(), task.getTypes(), errors(diagnostics));
  }

  private List<String> options(List<String> classpath, Charset encoding) {
    Stream<String> base = Stream.of("-proc:none", "-encoding", encoding.name());
    Stream<String> cp =
        classpath.isEmpty()
            ? Stream.empty()
            : Stream.of("-classpath", String.join(File.pathSeparator, classpath));
    return Stream.concat(base, cp).toList();
  }

  private List<CompilationUnitTree> parse(JavacTask task) {
    try {
      return StreamSupport.stream(task.parse().spliterator(), false)
          .map(CompilationUnitTree.class::cast)
          .toList();
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private void analyze(JavacTask task) {
    try {
      task.analyze();
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  private List<String> errors(DiagnosticCollector<JavaFileObject> diagnostics) {
    return diagnostics.getDiagnostics().stream()
        .filter(d -> d.getKind() == Diagnostic.Kind.ERROR)
        .map(this::describe)
        .toList();
  }

  private String describe(Diagnostic<? extends JavaFileObject> d) {
    String file = Optional.ofNullable(d.getSource()).map(JavaFileObject::getName).orElse("");
    return file + ":" + d.getLineNumber() + ": " + d.getMessage(null);
  }
}
