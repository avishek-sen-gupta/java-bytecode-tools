// THROWAWAY SPIKE: source-level interprocedural CFG using javac's attributed trees.
// Symbol resolution = javac (static binding); dispatch = CHA over javac's own type model.
//
// Usage: java SrcXcfgSpike.java --src DIR [--cp CLASSPATH] --root pkg.Class#method --out PREFIX
// Writes PREFIX.json and PREFIX.dot.

import com.sun.source.tree.*;
import com.sun.source.util.*;
import java.io.IOException;
import java.nio.file.*;
import java.util.*;
import java.util.stream.*;
import javax.lang.model.element.*;
import javax.lang.model.type.*;
import javax.lang.model.util.*;
import javax.tools.*;

public class SrcXcfgSpike {

  record Call(String staticSig, List<String> targets, boolean hasLambdaArg) {}

  record Node(int id, String kind, int line, String text, List<Call> calls) {}

  record Edge(int from, int to, String label) {}

  record Pending(int from, String label) {}

  record MethodCfg(String sig, List<Node> nodes, List<Edge> edges) {}

  record Decl(MethodTree tree, CompilationUnitTree cu, ExecutableElement elem) {}

  final Trees trees;
  final Elements elements;
  final Types types;
  final Map<ExecutableElement, Decl> decls = new LinkedHashMap<>();
  final List<TypeElement> sourceClasses = new ArrayList<>();
  final Map<String, List<String>> dispatchCache = new HashMap<>();

  SrcXcfgSpike(JavacTask task, Iterable<? extends CompilationUnitTree> cus) {
    this.trees = Trees.instance(task);
    this.elements = task.getElements();
    this.types = task.getTypes();
    cus.forEach(this::index);
  }

  // ── index ──────────────────────────────────────────────────────────────────

  void index(CompilationUnitTree cu) {
    new TreePathScanner<Void, Void>() {
      @Override
      public Void visitClass(ClassTree t, Void v) {
        Element e = trees.getElement(getCurrentPath());
        if (e instanceof TypeElement te) sourceClasses.add(te);
        return super.visitClass(t, v);
      }

      @Override
      public Void visitMethod(MethodTree t, Void v) {
        Element e = trees.getElement(getCurrentPath());
        if (e instanceof ExecutableElement ee && t.getBody() != null)
          decls.put(ee, new Decl(t, cu, ee));
        return super.visitMethod(t, v);
      }
    }.scan(cu, null);
  }

  // ── signatures (SootUp style: <pkg.Outer$Inner: ret name(p1,p2)>) ────────────

  String typeName(TypeMirror t) {
    TypeMirror e = types.erasure(t);
    return switch (e.getKind()) {
      case ARRAY -> typeName(((ArrayType) e).getComponentType()) + "[]";
      case DECLARED ->
          elements.getBinaryName((TypeElement) ((DeclaredType) e).asElement()).toString();
      default -> e.toString();
    };
  }

  String sig(ExecutableElement m) {
    TypeElement owner = (TypeElement) m.getEnclosingElement();
    String ret = m.getKind() == ElementKind.CONSTRUCTOR ? "void" : typeName(m.getReturnType());
    String params =
        m.getParameters().stream().map(p -> typeName(p.asType())).collect(Collectors.joining(","));
    return "<" + elements.getBinaryName(owner) + ": " + ret + " " + m.getSimpleName() + "(" + params
        + ")>";
  }

  // ── dispatch: javac static binding + CHA over source types ──────────────────

  boolean isMonomorphic(ExecutableElement m, ExpressionTree receiver) {
    Set<Modifier> mods = m.getModifiers();
    boolean superCall =
        receiver instanceof IdentifierTree id && id.getName().contentEquals("super");
    return m.getKind() == ElementKind.CONSTRUCTOR
        || mods.contains(Modifier.STATIC)
        || mods.contains(Modifier.PRIVATE)
        || mods.contains(Modifier.FINAL)
        || superCall;
  }

  List<ExecutableElement> dispatch(ExecutableElement m, TypeMirror receiverType) {
    TypeMirror recv = types.erasure(receiverType);
    return sourceClasses.stream()
        .filter(c -> !c.getKind().isInterface())
        .filter(c -> !c.getModifiers().contains(Modifier.ABSTRACT))
        .filter(c -> types.isSubtype(types.erasure(c.asType()), recv))
        .map(c -> implementationIn(c, m))
        .flatMap(Optional::stream)
        .distinct()
        .toList();
  }

  Optional<ExecutableElement> implementationIn(TypeElement c, ExecutableElement m) {
    return ElementFilter.methodsIn(elements.getAllMembers(c)).stream()
        .filter(e -> e.getSimpleName().equals(m.getSimpleName()))
        .filter(e -> e.equals(m) || elements.overrides(e, m, c))
        .filter(e -> !e.getModifiers().contains(Modifier.ABSTRACT))
        .findFirst();
  }

  List<Call> callsIn(Tree tree, CompilationUnitTree cu) {
    if (tree == null) return List.of();
    List<Call> out = new ArrayList<>();
    TreePath root = trees.getPath(cu, tree);
    new TreePathScanner<Void, Void>() {
      @Override
      public Void visitLambdaExpression(LambdaExpressionTree t, Void v) {
        return null; // deferred: runs where the lambda is invoked, not here
      }

      @Override
      public Void visitClass(ClassTree t, Void v) {
        return null; // anonymous class bodies are their own methods
      }

      @Override
      public Void visitMethodInvocation(MethodInvocationTree t, Void v) {
        super.visitMethodInvocation(t, v); // receiver + args evaluate first
        Element e = trees.getElement(getCurrentPath());
        if (e instanceof ExecutableElement m) out.add(resolve(m, t, getCurrentPath()));
        return null;
      }

      @Override
      public Void visitNewClass(NewClassTree t, Void v) {
        super.visitNewClass(t, v);
        Element e = trees.getElement(getCurrentPath());
        if (e instanceof ExecutableElement m)
          out.add(new Call(sig(m), List.of(sig(m)), hasLambda(t.getArguments())));
        return null;
      }
    }.scan(root, null);
    return out;
  }

  Call resolve(ExecutableElement m, MethodInvocationTree t, TreePath path) {
    ExpressionTree select = t.getMethodSelect();
    ExpressionTree receiver =
        select instanceof MemberSelectTree ms ? ms.getExpression() : null;
    boolean lambda = hasLambda(t.getArguments());
    if (isMonomorphic(m, receiver)) return new Call(sig(m), List.of(sig(m)), lambda);
    TypeMirror recvType =
        receiver != null
            ? trees.getTypeMirror(new TreePath(path, receiver))
            : enclosingClass(path).asType();
    List<String> targets =
        dispatchCache.computeIfAbsent(
            sig(m) + "|" + typeName(recvType),
            k -> dispatch(m, recvType).stream().map(this::sig).toList());
    return new Call(sig(m), targets.isEmpty() ? List.of(sig(m)) : targets, lambda);
  }

  boolean hasLambda(List<? extends ExpressionTree> args) {
    return args.stream()
        .anyMatch(a -> a instanceof LambdaExpressionTree || a instanceof MemberReferenceTree);
  }

  TypeElement enclosingClass(TreePath p) {
    return p.getLeaf() instanceof ClassTree
        ? (TypeElement) trees.getElement(p)
        : enclosingClass(p.getParentPath());
  }

  // ── intraprocedural CFG over javac statements ────────────────────────────────

  final class Builder {
    final CompilationUnitTree cu;
    final String src;
    final List<Node> nodes = new ArrayList<>();
    final List<Edge> edges = new ArrayList<>();
    final Deque<Jump> jumps = new ArrayDeque<>();
    final Deque<List<Integer>> catchStack = new ArrayDeque<>();
    final int exit;

    final class Jump {
      final String label;
      final boolean loop;
      final int continueTo;
      final List<Pending> breaks = new ArrayList<>();

      Jump(String label, boolean loop, int continueTo) {
        this.label = label;
        this.loop = loop;
        this.continueTo = continueTo;
      }
    }

    Builder(CompilationUnitTree cu) throws IOException {
      this.cu = cu;
      this.src = cu.getSourceFile().getCharContent(true).toString();
      int entry = node("entry", null, "ENTRY", List.of());
      this.exit = node("exit", null, "EXIT", List.of());
      entryId = entry;
    }

    int entryId;

    int line(Tree t) {
      long pos = trees.getSourcePositions().getStartPosition(cu, t);
      return pos < 0 ? 0 : (int) cu.getLineMap().getLineNumber(pos);
    }

    String text(Tree t) {
      var sp = trees.getSourcePositions();
      long s = sp.getStartPosition(cu, t), e = sp.getEndPosition(cu, t);
      String raw = (s < 0 || e < 0) ? t.toString() : src.substring((int) s, (int) e);
      String one = raw.replaceAll("\\s+", " ").trim();
      return one.length() > 100 ? one.substring(0, 97) + "..." : one;
    }

    int node(String kind, Tree t, String text, List<Call> calls) {
      int id = nodes.size();
      nodes.add(new Node(id, kind, t == null ? 0 : line(t), text, calls));
      return id;
    }

    int stmtNode(String kind, Tree t, String text, Tree callScope) {
      int id = node(kind, t, text, callsIn(callScope, cu));
      if (!nodes.get(id).calls().isEmpty() || kind.equals("throw"))
        catchStack.forEach(cs -> cs.forEach(c -> edges.add(new Edge(id, c, "exc"))));
      return id;
    }

    List<Pending> link(List<Pending> in, int to) {
      in.forEach(p -> edges.add(new Edge(p.from(), to, p.label())));
      return List.of(new Pending(to, ""));
    }

    List<Pending> seq(List<? extends StatementTree> stmts, List<Pending> in) {
      List<Pending> cur = in;
      for (StatementTree s : stmts) cur = build(s, cur, null);
      return cur;
    }

    List<Pending> build(StatementTree s, List<Pending> in, String label) {
      return switch (s) {
        case BlockTree b -> seq(b.getStatements(), in);
        case LabeledStatementTree l -> build(l.getStatement(), in, l.getLabel().toString());
        case IfTree t -> buildIf(t, in);
        case WhileLoopTree t -> buildWhile(t, in, label);
        case DoWhileLoopTree t -> buildDo(t, in, label);
        case ForLoopTree t -> buildFor(t, in, label);
        case EnhancedForLoopTree t -> buildForEach(t, in, label);
        case SwitchTree t -> buildSwitch(t, in, label);
        case TryTree t -> buildTry(t, in);
        case SynchronizedTree t ->
            seq(t.getBlock().getStatements(),
                link(in, stmtNode("stmt", t, "synchronized " + text(t.getExpression()), t.getExpression())));
        case ReturnTree t -> {
          link(in, stmtNode("return", t, text(t), t.getExpression()));
          edges.add(new Edge(nodes.size() - 1, exit, ""));
          yield List.of();
        }
        case ThrowTree t -> {
          int n = stmtNode("throw", t, text(t), t.getExpression());
          link(in, n);
          if (catchStack.isEmpty()) edges.add(new Edge(n, exit, "throw"));
          yield List.of();
        }
        case BreakTree t -> {
          int n = node("break", t, text(t), List.of());
          link(in, n);
          target(t.getLabel(), false).breaks.add(new Pending(n, ""));
          yield List.of();
        }
        case ContinueTree t -> {
          int n = node("continue", t, text(t), List.of());
          link(in, n);
          edges.add(new Edge(n, target(t.getLabel(), true).continueTo, ""));
          yield List.of();
        }
        case EmptyStatementTree t -> in;
        default -> link(in, stmtNode("stmt", s, text(s), s));
      };
    }

    Jump target(Name label, boolean continuing) {
      return jumps.stream()
          .filter(j -> label == null ? (j.loop || !continuing) : label.contentEquals(j.label == null ? "" : j.label))
          .findFirst()
          .orElseThrow();
    }

    List<Pending> buildIf(IfTree t, List<Pending> in) {
      int c = stmtNode("cond", t, "if " + text(t.getCondition()), t.getCondition());
      link(in, c);
      List<Pending> out = new ArrayList<>(build(t.getThenStatement(), List.of(new Pending(c, "T")), null));
      out.addAll(t.getElseStatement() == null
          ? List.of(new Pending(c, "F"))
          : build(t.getElseStatement(), List.of(new Pending(c, "F")), null));
      return out;
    }

    List<Pending> loop(String label, int cond, int continueTo, StatementTree body, String bodyLabel) {
      Jump j = new Jump(label, true, continueTo);
      jumps.push(j);
      List<Pending> bodyOut = build(body, List.of(new Pending(cond, bodyLabel)), null);
      jumps.pop();
      List<Pending> out = new ArrayList<>(j.breaks);
      out.add(new Pending(cond, "F"));
      link(bodyOut, continueTo);
      return out;
    }

    List<Pending> buildWhile(WhileLoopTree t, List<Pending> in, String label) {
      int c = stmtNode("cond", t, "while " + text(t.getCondition()), t.getCondition());
      link(in, c);
      return loop(label, c, c, t.getStatement(), "T");
    }

    List<Pending> buildDo(DoWhileLoopTree t, List<Pending> in, String label) {
      int c = stmtNode("cond", t.getCondition(), "do ... while " + text(t.getCondition()), t.getCondition());
      Jump j = new Jump(label, true, c);
      jumps.push(j);
      List<Pending> bodyOut = build(t.getStatement(), in, null);
      jumps.pop();
      link(bodyOut, c);
      // back edge: re-enter the body at its first node
      int bodyEntry = edges.stream().filter(e -> in.stream().anyMatch(p -> p.from() == e.from())).mapToInt(Edge::to).min().orElse(c);
      edges.add(new Edge(c, bodyEntry, "T"));
      List<Pending> out = new ArrayList<>(j.breaks);
      out.add(new Pending(c, "F"));
      return out;
    }

    List<Pending> buildFor(ForLoopTree t, List<Pending> in, String label) {
      List<Pending> cur = seq(t.getInitializer(), in);
      String condText = t.getCondition() == null ? "true" : text(t.getCondition());
      int c = stmtNode("cond", t, "for " + condText, t.getCondition());
      link(cur, c);
      int update = t.getUpdate().isEmpty() ? c
          : stmtNode("stmt", t.getUpdate().get(0),
              t.getUpdate().stream().map(this::text).collect(Collectors.joining(", ")), t.getUpdate().get(0));
      if (update != c) edges.add(new Edge(update, c, ""));
      return loop(label, c, update, t.getStatement(), "T");
    }

    List<Pending> buildForEach(EnhancedForLoopTree t, List<Pending> in, String label) {
      int c = stmtNode("cond", t, "for (" + text(t.getVariable()) + " : " + text(t.getExpression()) + ")", t.getExpression());
      link(in, c);
      return loop(label, c, c, t.getStatement(), "next");
    }

    List<Pending> buildSwitch(SwitchTree t, List<Pending> in, String label) {
      int c = stmtNode("cond", t, "switch " + text(t.getExpression()), t.getExpression());
      link(in, c);
      Jump j = new Jump(label, false, -1);
      jumps.push(j);
      List<Pending> fallthrough = List.of();
      List<Pending> out = new ArrayList<>();
      boolean hasDefault = false;
      for (CaseTree k : t.getCases()) {
        boolean isDefault = k.getExpressions().isEmpty() && k.getLabels().stream().noneMatch(l -> l instanceof PatternCaseLabelTree);
        hasDefault |= isDefault;
        String caseLabel = isDefault ? "default"
            : "case " + k.getLabels().stream().map(this::text).collect(Collectors.joining(", "));
        List<Pending> entry = new ArrayList<>(fallthrough);
        entry.add(new Pending(c, caseLabel));
        if (k.getCaseKind() == CaseTree.CaseKind.RULE) {
          Tree body = k.getBody();
          out.addAll(body instanceof StatementTree st ? build(st, entry, null)
              : link(entry, stmtNode("stmt", body, text(body), body)));
          fallthrough = List.of();
        } else {
          fallthrough = seq(k.getStatements(), entry);
        }
      }
      jumps.pop();
      out.addAll(fallthrough);
      out.addAll(j.breaks);
      if (!hasDefault) out.add(new Pending(c, "default"));
      return out;
    }

    List<Pending> buildTry(TryTree t, List<Pending> in) {
      List<Pending> cur = seq(t.getResources().stream().map(r -> (StatementTree) (r instanceof StatementTree st ? st : null)).filter(Objects::nonNull).toList(), in);
      List<Integer> catchEntries = t.getCatches().stream()
          .map(k -> node("catch", k, "catch (" + text(k.getParameter().getType()) + ")", List.of()))
          .toList();
      catchStack.push(catchEntries);
      List<Pending> out = new ArrayList<>(seq(t.getBlock().getStatements(), cur));
      catchStack.pop();
      for (int i = 0; i < catchEntries.size(); i++)
        out.addAll(seq(t.getCatches().get(i).getBlock().getStatements(), List.of(new Pending(catchEntries.get(i), ""))));
      if (t.getFinallyBlock() == null) return out;
      int f = node("finally", t.getFinallyBlock(), "finally", List.of());
      return seq(t.getFinallyBlock().getStatements(), link(out, f));
    }

    MethodCfg build(Decl d) {
      List<Pending> out = seq(d.tree().getBody().getStatements(), List.of(new Pending(entryId, "")));
      link(out, exit);
      return new MethodCfg(sig(d.elem()), List.copyOf(nodes), List.copyOf(edges));
    }
  }

  // ── stitch ──────────────────────────────────────────────────────────────────

  record Program(List<MethodCfg> methods, Set<String> opaque) {}

  Program stitch(ExecutableElement root) throws IOException {
    Map<String, Decl> bySig = decls.values().stream()
        .collect(Collectors.toMap(d -> sig(d.elem()), d -> d, (a, b) -> a, LinkedHashMap::new));
    Deque<String> work = new ArrayDeque<>(List.of(sig(root)));
    Map<String, MethodCfg> done = new LinkedHashMap<>();
    Set<String> opaque = new TreeSet<>();
    while (!work.isEmpty()) {
      String s = work.pop();
      if (done.containsKey(s)) continue;
      Decl d = bySig.get(s);
      if (d == null) { opaque.add(s); continue; }
      MethodCfg cfg = new Builder(d.cu()).build(d);
      done.put(s, cfg);
      cfg.nodes().stream().flatMap(n -> n.calls().stream()).flatMap(c -> c.targets().stream())
          .filter(t -> !done.containsKey(t)).forEach(work::add);
    }
    return new Program(List.copyOf(done.values()), opaque);
  }

  // ── output ──────────────────────────────────────────────────────────────────

  static String q(String s) {
    return "\"" + s.replace("\\", "\\\\").replace("\"", "\\\"") + "\"";
  }

  static String json(Program p) {
    String methods = p.methods().stream().map(m -> "  " + q(m.sig()) + ": {\n    \"nodes\": [\n"
        + m.nodes().stream().map(n -> "      {\"id\": " + n.id() + ", \"kind\": " + q(n.kind()) + ", \"line\": " + n.line()
            + ", \"text\": " + q(n.text()) + ", \"calls\": ["
            + n.calls().stream().map(c -> "{\"static\": " + q(c.staticSig()) + ", \"targets\": ["
                + c.targets().stream().map(SrcXcfgSpike::q).collect(Collectors.joining(", ")) + "]"
                + (c.hasLambdaArg() ? ", \"lambdaArg\": true" : "") + "}").collect(Collectors.joining(", "))
            + "]}").collect(Collectors.joining(",\n"))
        + "\n    ],\n    \"edges\": ["
        + m.edges().stream().map(e -> "{\"from\": " + e.from() + ", \"to\": " + e.to() + (e.label().isEmpty() ? "" : ", \"label\": " + q(e.label())) + "}")
            .collect(Collectors.joining(", "))
        + "]\n  }").collect(Collectors.joining(",\n"));
    return "{\n\"methods\": {\n" + methods + "\n},\n\"opaque\": ["
        + p.opaque().stream().map(SrcXcfgSpike::q).collect(Collectors.joining(", ")) + "]\n}\n";
  }

  static String dot(Program p) {
    Map<String, Integer> idx = new HashMap<>();
    IntStream.range(0, p.methods().size()).forEach(i -> idx.put(p.methods().get(i).sig(), i));
    StringBuilder sb = new StringBuilder("digraph G {\n  compound=true; node [shape=box, fontname=monospace, fontsize=10];\n");
    for (int i = 0; i < p.methods().size(); i++) {
      MethodCfg m = p.methods().get(i);
      sb.append("  subgraph cluster_").append(i).append(" {\n    label=").append(q(m.sig())).append(";\n");
      for (Node n : m.nodes()) {
        String shape = n.kind().equals("cond") ? "diamond" : n.kind().equals("entry") || n.kind().equals("exit") ? "oval" : "box";
        sb.append("    m").append(i).append("_").append(n.id()).append(" [shape=").append(shape).append(", label=")
            .append(q((n.line() > 0 ? n.line() + ": " : "") + n.text())).append("];\n");
      }
      m.edges().forEach(e -> sb.append("    m").append(idx.get(m.sig())).append("_").append(e.from()).append(" -> m")
          .append(idx.get(m.sig())).append("_").append(e.to()).append(e.label().isEmpty() ? "" : " [label=" + q(e.label()) + "]").append(";\n"));
      sb.append("  }\n");
    }
    for (int i = 0; i < p.methods().size(); i++) {
      MethodCfg m = p.methods().get(i);
      for (Node n : m.nodes())
        for (Call c : n.calls())
          for (String t : c.targets())
            if (idx.containsKey(t))
              sb.append("  m").append(i).append("_").append(n.id()).append(" -> m").append(idx.get(t))
                  .append("_0 [color=red, style=dashed];\n");
    }
    return sb.append("}\n").toString();
  }

  // ── main ────────────────────────────────────────────────────────────────────

  static List<Path> walk(Path dir, java.util.function.Predicate<Path> keep) throws IOException {
    try (Stream<Path> w = Files.walk(dir)) {
      return w.filter(keep).toList();
    }
  }

  static List<Path> sourceDirs(Map<String, List<String>> a) throws IOException {
    List<Path> dirs = new ArrayList<>(a.getOrDefault("--src", List.of()).stream().map(Path::of).toList());
    for (String root : a.getOrDefault("--src-root", List.of()))
      dirs.addAll(walk(Path.of(root), p -> Files.isDirectory(p) && p.endsWith(Path.of("src", "main", "java"))));
    return dirs;
  }

  static String classpath(Map<String, List<String>> a) throws IOException {
    List<String> parts = new ArrayList<>(a.getOrDefault("--cp", List.of()));
    for (String dir : a.getOrDefault("--cp-dir", List.of()))
      walk(Path.of(dir), p -> p.toString().endsWith(".jar")).forEach(p -> parts.add(p.toString()));
    return String.join(java.io.File.pathSeparator, parts);
  }

  static ExecutableElement findRoot(SrcXcfgSpike s, String spec) {
    List<ExecutableElement> hits = s.decls.keySet().stream()
        .filter(e -> spec.startsWith("<") ? s.sig(e).equals(spec) : matchesClassHashMethod(s, e, spec))
        .toList();
    if (hits.isEmpty()) throw new IllegalArgumentException("no such root: " + spec);
    if (hits.size() > 1) {
      hits.forEach(e -> System.err.println("  candidate: " + s.sig(e)));
      throw new IllegalArgumentException("ambiguous root (overloaded); pass the full signature: " + spec);
    }
    return hits.get(0);
  }

  static boolean matchesClassHashMethod(SrcXcfgSpike s, ExecutableElement e, String spec) {
    String[] parts = spec.split("#");
    return s.elements.getBinaryName((TypeElement) e.getEnclosingElement()).contentEquals(parts[0])
        && e.getSimpleName().contentEquals(parts[1]);
  }

  public static void main(String[] args) throws IOException {
    Map<String, List<String>> a = new HashMap<>();
    for (int i = 0; i < args.length; i += 2) a.computeIfAbsent(args[i], k -> new ArrayList<>()).add(args[i + 1]);
    long t0 = System.currentTimeMillis();

    List<Path> dirs = sourceDirs(a);
    List<Path> files = new ArrayList<>();
    for (Path d : dirs) files.addAll(walk(d, p -> p.toString().endsWith(".java")));
    String cp = classpath(a);
    System.err.println("[spike] " + dirs.size() + " source dirs, " + files.size() + " files, classpath entries: "
        + (cp.isEmpty() ? 0 : cp.split(java.io.File.pathSeparator).length));

    JavaCompiler jc = ToolProvider.getSystemJavaCompiler();
    StandardJavaFileManager fm = jc.getStandardFileManager(null, null, null);
    List<String> opts = new ArrayList<>(List.of("-proc:none", "-encoding", a.getOrDefault("--encoding", List.of("UTF-8")).get(0)));
    if (!cp.isEmpty()) opts.addAll(List.of("-classpath", cp));
    DiagnosticCollector<JavaFileObject> diags = new DiagnosticCollector<>();
    JavacTask task = (JavacTask) jc.getTask(null, fm, diags, opts, null, fm.getJavaFileObjectsFromPaths(files));
    Iterable<? extends CompilationUnitTree> cus = task.parse();
    task.analyze();
    long t1 = System.currentTimeMillis();
    List<Diagnostic<? extends JavaFileObject>> errors = diags.getDiagnostics().stream()
        .filter(d -> d.getKind() == Diagnostic.Kind.ERROR).collect(Collectors.toList());
    System.err.println("[spike] javac parse+attribute: " + (t1 - t0) / 1000.0 + "s, " + errors.size() + " compile errors");
    errors.stream().limit(10).forEach(d -> System.err.println("  " + d));

    SrcXcfgSpike s = new SrcXcfgSpike(task, cus);
    System.err.println("[spike] indexed " + s.decls.size() + " method bodies, " + s.sourceClasses.size() + " classes");
    Program p = s.stitch(findRoot(s, a.get("--root").get(0)));
    long t2 = System.currentTimeMillis();
    String out = a.get("--out").get(0);
    Files.writeString(Path.of(out + ".json"), json(p));
    Files.writeString(Path.of(out + ".dot"), dot(p));
    System.err.println("[spike] stitch: " + (t2 - t1) / 1000.0 + "s, " + p.methods().size() + " methods with source, "
        + p.opaque().size() + " opaque. Wrote " + out + ".json and " + out + ".dot");
  }
}
