package org.mojo.tools.bytecode.cli;

import com.github.javaparser.JavaParser;
import com.github.javaparser.ParserConfiguration;
import com.github.javaparser.Position;
import com.github.javaparser.Range;
import com.github.javaparser.ast.CompilationUnit;
import com.github.javaparser.ast.Node;
import com.github.javaparser.ast.body.ClassOrInterfaceDeclaration;
import com.github.javaparser.ast.body.MethodDeclaration;
import com.github.javaparser.ast.body.VariableDeclarator;
import com.github.javaparser.ast.expr.FieldAccessExpr;
import com.github.javaparser.ast.expr.MethodCallExpr;
import com.github.javaparser.ast.expr.NameExpr;
import com.github.javaparser.ast.expr.SimpleName;
import com.github.javaparser.ast.expr.ThisExpr;
import com.github.javaparser.ast.stmt.BlockStmt;
import com.github.javaparser.resolution.Resolvable;
import com.github.javaparser.resolution.UnsolvedSymbolException;
import com.github.javaparser.resolution.declarations.ResolvedMethodDeclaration;
import com.github.javaparser.resolution.declarations.ResolvedValueDeclaration;
import com.github.javaparser.symbolsolver.JavaSymbolSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.CombinedTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JarTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.JavaParserTypeSolver;
import com.github.javaparser.symbolsolver.resolution.typesolvers.ReflectionTypeSolver;
import java.io.IOException;
import java.nio.file.Path;
import java.util.Comparator;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import org.mojo.tools.bytecode.cli.output.CallEntry;
import org.mojo.tools.bytecode.cli.output.ClassSymbols;
import org.mojo.tools.bytecode.cli.output.MethodEntry;
import org.mojo.tools.bytecode.cli.output.ResolvedCall;
import org.mojo.tools.bytecode.cli.output.SymbolEntry;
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

  @Option(
      names = "--tab-size",
      defaultValue = "4",
      description = "Tab width for column number calculation (default: 4)")
  int tabSize;

  @Override
  public void run() {
    try {
      Path sourceFile = resolveSourceFile();
      CombinedTypeSolver solver = buildTypeSolver();
      CompilationUnit cu = parseSourceFile(sourceFile, solver);
      String simpleName = simpleNameOf(className);
      ClassOrInterfaceDeclaration classDecl = findClassDeclaration(cu, simpleName);
      ClassSymbols result = new ClassSymbols(className, extractMethods(classDecl, className));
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

  private Path resolveSourceFile() throws IOException {
    String suffix = className.replace('.', '/') + ".java";
    try (var walk = java.nio.file.Files.walk(sourceRoot)) {
      return walk.filter(p -> p.toString().replace('\\', '/').endsWith(suffix))
          .findFirst()
          .orElseThrow(() -> new RuntimeException("Source file not found for: " + className));
    }
  }

  private CombinedTypeSolver buildTypeSolver() {
    CombinedTypeSolver solver =
        new CombinedTypeSolver(new ReflectionTypeSolver(), new JavaParserTypeSolver(sourceRoot));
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
        new ParserConfiguration()
            .setSymbolResolver(new JavaSymbolSolver(solver))
            .setTabSize(tabSize);
    return new JavaParser(config)
        .parse(sourceFile)
        .getResult()
        .orElseThrow(() -> new RuntimeException("Failed to parse: " + sourceFile));
  }

  private String simpleNameOf(String fqcn) {
    int dot = fqcn.lastIndexOf('.');
    return dot < 0 ? fqcn : fqcn.substring(dot + 1);
  }

  private ClassOrInterfaceDeclaration findClassDeclaration(CompilationUnit cu, String simpleName) {
    return cu.findAll(ClassOrInterfaceDeclaration.class).stream()
        .filter(c -> simpleName.equals(c.getNameAsString()))
        .findFirst()
        .orElseThrow(() -> new RuntimeException("Class not found: " + simpleName));
  }

  private List<MethodEntry> extractMethods(ClassOrInterfaceDeclaration classDecl, String fqcn) {
    List<VariableDeclarator> fieldDecls =
        classDecl.getFields().stream().flatMap(fd -> fd.getVariables().stream()).toList();
    return classDecl.getMethods().stream()
        .map(method -> methodEntry(method, fqcn, fieldDecls))
        .toList();
  }

  private MethodEntry methodEntry(
      MethodDeclaration method, String fqcn, List<VariableDeclarator> fieldDecls) {
    BlockStmt body = method.getBody().orElseThrow();
    Range bodyRange = body.getRange().orElseThrow();

    Map<Range, List<List<Integer>>> uses = usesByDeclaration(body);

    Stream<SymbolEntry> thisStream =
        method.isStatic()
            ? Stream.empty()
            : Stream.of(symbolEntry("this", fqcn, bodyRange, thisOccurrences(body)));

    Stream<SymbolEntry> fieldStream =
        fieldDecls.stream()
            .filter(d -> !occurrences(uses, d).isEmpty())
            .map(
                d ->
                    symbolEntry(
                        d.getNameAsString(), resolveLocalType(d), bodyRange, occurrences(uses, d)));

    Stream<SymbolEntry> paramStream =
        method.getParameters().stream()
            .map(
                p ->
                    symbolEntry(
                        p.getNameAsString(), resolveParamType(p), bodyRange, occurrences(uses, p)));

    Stream<SymbolEntry> localStream =
        body.findAll(VariableDeclarator.class).stream()
            .map(
                d ->
                    symbolEntry(
                        d.getNameAsString(),
                        resolveLocalType(d),
                        localScope(d, body),
                        occurrences(uses, d)));

    List<SymbolEntry> symbols =
        Stream.concat(
                Stream.concat(Stream.concat(thisStream, fieldStream), paramStream), localStream)
            .toList();

    List<CallEntry> calls = collectCalls(method);

    return new MethodEntry(method.getNameAsString(), symbols, calls);
  }

  private List<CallEntry> collectCalls(MethodDeclaration method) {
    return method.findAll(MethodCallExpr.class).stream().map(this::callEntry).toList();
  }

  private CallEntry callEntry(MethodCallExpr call) {
    Range range = call.getName().getRange().orElseThrow();
    return new CallEntry(
        range.begin.line, range.begin.column, call.getNameAsString(), resolvedEntry(call));
  }

  private ResolvedCall resolvedEntry(MethodCallExpr call) {
    try {
      ResolvedMethodDeclaration decl = call.resolve();
      return new ResolvedCall(
          decl.declaringType().getQualifiedName(),
          decl.getSignature(),
          decl.getReturnType().describe());
    } catch (UnsolvedSymbolException | UnsupportedOperationException e) {
      return null;
    }
  }

  // Keyed on Range, not on the declaration Node: JavaParser's Node.equals is structural, so two
  // identical declarations in sibling blocks would collide as map keys and merge their use sites.
  private Map<Range, List<List<Integer>>> usesByDeclaration(BlockStmt body) {
    Stream<UseSite> fromNameExprs =
        body.findAll(NameExpr.class).stream().map(n -> useSite(n, n.getName()));
    Stream<UseSite> fromFieldAccess =
        body.findAll(FieldAccessExpr.class).stream().map(f -> useSite(f, f.getName()));
    return Stream.concat(fromNameExprs, fromFieldAccess)
        .filter(u -> u.declaration() != null)
        .sorted(
            Comparator.<UseSite>comparingInt(u -> u.position().get(0))
                .thenComparingInt(u -> u.position().get(1)))
        .collect(
            Collectors.groupingBy(
                UseSite::declaration, Collectors.mapping(UseSite::position, Collectors.toList())));
  }

  private UseSite useSite(Resolvable<ResolvedValueDeclaration> expr, SimpleName name) {
    Position begin = name.getRange().orElseThrow().begin;
    return new UseSite(
        declarationRange(expr, name.getIdentifier()), List.of(begin.line, begin.column));
  }

  // resolve().toAst() yields the enclosing declaration (FieldDeclaration, VariableDeclarationExpr),
  // so narrow to the one declarator that binds this name — `int a, b;` declares two.
  private Range declarationRange(Resolvable<ResolvedValueDeclaration> expr, String name) {
    try {
      return expr.resolve()
          .toAst()
          .map(declaration -> declaratorOf(declaration, name))
          .flatMap(Node::getRange)
          .orElse(null);
    } catch (RuntimeException e) {
      return null;
    }
  }

  private Node declaratorOf(Node declaration, String name) {
    return declaration.findAll(VariableDeclarator.class).stream()
        .filter(v -> name.equals(v.getNameAsString()))
        .findFirst()
        .map(Node.class::cast)
        .orElse(declaration);
  }

  private List<List<Integer>> occurrences(Map<Range, List<List<Integer>>> uses, Node declaration) {
    return uses.getOrDefault(declaration.getRange().orElseThrow(), List.of());
  }

  private List<List<Integer>> thisOccurrences(BlockStmt body) {
    return body.findAll(ThisExpr.class).stream()
        .map(t -> t.getRange().orElseThrow().begin)
        .map(p -> List.of(p.line, p.column))
        .toList();
  }

  private record UseSite(Range declaration, List<Integer> position) {}

  private String resolveParamType(com.github.javaparser.ast.body.Parameter param) {
    try {
      return param.resolve().describeType();
    } catch (UnsolvedSymbolException | UnsupportedOperationException e) {
      return "unknown";
    }
  }

  private String resolveLocalType(VariableDeclarator decl) {
    try {
      return decl.resolve().getType().describe();
    } catch (UnsolvedSymbolException | UnsupportedOperationException e) {
      return "unknown";
    }
  }

  private Range localScope(VariableDeclarator decl, BlockStmt methodBody) {
    com.github.javaparser.Position declBegin = decl.getRange().orElseThrow().begin;
    // Walk up to find the nearest enclosing BlockStmt
    BlockStmt enclosingBlock = decl.findAncestor(BlockStmt.class).orElse(methodBody);
    com.github.javaparser.Position blockEnd = enclosingBlock.getRange().orElseThrow().end;
    return new Range(declBegin, blockEnd);
  }

  private SymbolEntry symbolEntry(
      String name, String type, Range range, List<List<Integer>> occurrences) {
    return new SymbolEntry(
        name,
        type,
        List.of(range.begin.line, range.begin.column, range.end.line, range.end.column),
        occurrences);
  }
}
