package tools.bytecode.cli;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.Range;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.VariableDeclarator;
import com.github.javaparser.ast.stmt.BlockStmt;
import com.github.javaparser.resolution.UnsolvedSymbolException;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JarTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.io.IOException;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

@Command(
    name = "symbol-types",
    mixinStandardHelpOptions = true,
    description =
        "Resolve types for all symbols in a Java source file and emit per-method symbol tables.")
class SymbolTypesCommand extends BaseCommand {

  @Option(
      names = "--source-root",
      required = true,
      description = "Root directory of the Java source tree")
  Path sourceRoot;

  @Option(names = "--class", required = true, description = "Fully qualified class name to analyze")
  String className;

  @Option(
      names = "--jar",
      description = "Additional jar(s) to include in type resolution (repeatable)")
  List<Path> jars = List.of();

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Override
  public void run() {
    try {
      Path sourceFile = resolveSourceFile();
      CombinedTypeSolver solver = buildTypeSolver();
      CompilationUnit cu = parseSourceFile(sourceFile, solver);
      String simpleName = simpleNameOf(className);
      ClassOrInterfaceDeclaration classDecl = findClassDeclaration(cu, simpleName);
      List<Map<String, Object>> methods = extractMethods(classDecl, className);
      Map<String, Object> result = Map.of("class", className, "methods", methods);
      if (output != null) {
        writeJson(output, result, "[symbol-types]");
      } else {
        writeStdout(result);
      }
    } catch (Exception e) {
      System.err.println("[symbol-types] Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  private Path resolveSourceFile() {
    String relativePath = className.replace('.', '/') + ".java";
    return sourceRoot.resolve(relativePath);
  }

  private CombinedTypeSolver buildTypeSolver() {
    CombinedTypeSolver solver = new CombinedTypeSolver(new ReflectionTypeSolver());
    jars.forEach(
        jar -> {
          try {
            solver.add(new JarTypeSolver(jar));
          } catch (IOException e) {
            System.err.println(
                "[symbol-types] Warning: could not load jar " + jar + ": " + e.getMessage());
          }
        });
    return solver;
  }

  private CompilationUnit parseSourceFile(Path sourceFile, CombinedTypeSolver solver)
      throws Exception {
    ParserConfiguration config =
        new ParserConfiguration().setSymbolResolver(new JavaSymbolSolver(solver));
    return new JavaParser(config)
        .parse(sourceFile)
        .getResult()
        .orElseThrow(() -> new RuntimeException("Failed to parse: " + sourceFile));
  }

  private static String simpleNameOf(String fqcn) {
    int dot = fqcn.lastIndexOf('.');
    return dot < 0 ? fqcn : fqcn.substring(dot + 1);
  }

  private static ClassOrInterfaceDeclaration findClassDeclaration(
      CompilationUnit cu, String simpleName) {
    return cu.findAll(ClassOrInterfaceDeclaration.class).stream()
        .filter(c -> simpleName.equals(c.getNameAsString()))
        .findFirst()
        .orElseThrow(() -> new RuntimeException("Class not found: " + simpleName));
  }

  private static List<Map<String, Object>> extractMethods(
      ClassOrInterfaceDeclaration classDecl, String fqcn) {
    return classDecl.getMethods().stream()
        .map(method -> methodEntry(method, fqcn))
        .collect(Collectors.toList());
  }

  private static Map<String, Object> methodEntry(MethodDeclaration method, String fqcn) {
    List<Map<String, Object>> symbols = new ArrayList<>();
    method
        .getBody()
        .ifPresent(
            body -> {
              Range bodyRange = body.getRange().orElseThrow();
              if (!method.isStatic()) {
                symbols.add(symbolEntry("this", fqcn, bodyRange));
              }
              method
                  .getParameters()
                  .forEach(
                      param -> {
                        String type = resolveParamType(param);
                        symbols.add(symbolEntry(param.getNameAsString(), type, bodyRange));
                      });
              body.findAll(VariableDeclarator.class)
                  .forEach(
                      decl -> {
                        String type = resolveLocalType(decl);
                        Range scope = localScope(decl, body);
                        symbols.add(symbolEntry(decl.getNameAsString(), type, scope));
                      });
            });
    return Map.of("method", method.getNameAsString(), "symbols", symbols);
  }

  private static String resolveParamType(com.github.javaparser.ast.body.Parameter param) {
    try {
      return param.resolve().describeType();
    } catch (UnsolvedSymbolException | UnsupportedOperationException e) {
      return "unknown";
    }
  }

  private static String resolveLocalType(VariableDeclarator decl) {
    try {
      return decl.resolve().getType().describe();
    } catch (UnsolvedSymbolException | UnsupportedOperationException e) {
      return "unknown";
    }
  }

  private static Range localScope(VariableDeclarator decl, BlockStmt methodBody) {
    com.github.javaparser.Position declBegin = decl.getRange().orElseThrow().begin;
    // Walk up to find the nearest enclosing BlockStmt
    BlockStmt enclosingBlock = decl.findAncestor(BlockStmt.class).orElse(methodBody);
    com.github.javaparser.Position blockEnd = enclosingBlock.getRange().orElseThrow().end;
    return new Range(declBegin, blockEnd);
  }

  private static Map<String, Object> symbolEntry(String name, String type, Range range) {
    return Map.of(
        "name",
        name,
        "type",
        type,
        "scope",
        List.of(range.begin.line, range.begin.column, range.end.line, range.end.column));
  }
}
