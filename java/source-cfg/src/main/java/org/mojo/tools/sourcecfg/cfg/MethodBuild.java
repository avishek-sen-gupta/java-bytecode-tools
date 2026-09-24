package org.mojo.tools.sourcecfg.cfg;

import com.sun.source.tree.AssertTree;
import com.sun.source.tree.BlockTree;
import com.sun.source.tree.BreakTree;
import com.sun.source.tree.CaseLabelTree;
import com.sun.source.tree.CaseTree;
import com.sun.source.tree.CatchTree;
import com.sun.source.tree.ClassTree;
import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.tree.ContinueTree;
import com.sun.source.tree.DefaultCaseLabelTree;
import com.sun.source.tree.DoWhileLoopTree;
import com.sun.source.tree.EmptyStatementTree;
import com.sun.source.tree.EnhancedForLoopTree;
import com.sun.source.tree.ExpressionStatementTree;
import com.sun.source.tree.ExpressionTree;
import com.sun.source.tree.ForLoopTree;
import com.sun.source.tree.IdentifierTree;
import com.sun.source.tree.IfTree;
import com.sun.source.tree.LabeledStatementTree;
import com.sun.source.tree.LambdaExpressionTree;
import com.sun.source.tree.MethodInvocationTree;
import com.sun.source.tree.MethodTree;
import com.sun.source.tree.PatternCaseLabelTree;
import com.sun.source.tree.ReturnTree;
import com.sun.source.tree.StatementTree;
import com.sun.source.tree.SwitchExpressionTree;
import com.sun.source.tree.SwitchTree;
import com.sun.source.tree.SynchronizedTree;
import com.sun.source.tree.ThrowTree;
import com.sun.source.tree.Tree;
import com.sun.source.tree.TryTree;
import com.sun.source.tree.UnionTypeTree;
import com.sun.source.tree.VariableTree;
import com.sun.source.tree.WhileLoopTree;
import com.sun.source.tree.YieldTree;
import com.sun.source.util.TreePath;
import com.sun.source.util.TreePathScanner;
import java.util.ArrayList;
import java.util.List;
import java.util.Objects;
import java.util.Optional;
import java.util.Set;
import java.util.function.Consumer;
import java.util.function.Supplier;
import java.util.stream.Collectors;
import java.util.stream.IntStream;
import java.util.stream.Stream;
import javax.lang.model.element.Name;
import javax.lang.model.type.TypeMirror;
import org.mojo.tools.sourcecfg.CallKind;
import org.mojo.tools.sourcecfg.CallResolver;
import org.mojo.tools.sourcecfg.Declaration;
import org.mojo.tools.sourcecfg.ResolvedCall;
import org.mojo.tools.sourcecfg.SourceSpan;
import org.mojo.tools.sourcecfg.SourceSpans;

/**
 * Builds one method's CFG. Every statement builder takes the dangling edges flowing into it and
 * returns the dangling edges of its normal completion; abrupt completions are wired through {@link
 * #route}, which runs any cleanup code (finally, resource closes) on the way out.
 */
final class MethodBuild {
  private static final List<Frame> NO_FRAMES = List.of();
  private static final String NO_LABEL = "";
  private static final String EXIT_TEXT = "EXIT";
  private static final String RETURN_KEY = "return";

  private static final String FINALLY = "finally";
  private static final String EXCEPTION_KEY = "exception";
  private static final String CLOSE_SUFFIX = ".close()";

  private static final Set<String> CONSTRUCTOR_CALLS = Set.of("super", "this");

  private final CallResolver resolver;
  private final SourceSpans spans;
  private final ExceptionTypes exceptions;
  private final Declaration declaration;
  private final CompilationUnitTree unit;
  private final Assembly asm = new Assembly();
  private final int entry;
  private final int exit;

  MethodBuild(
      CallResolver resolver,
      SourceSpans spans,
      ExceptionTypes exceptions,
      Declaration declaration) {
    this.resolver = resolver;
    this.spans = spans;
    this.exceptions = exceptions;
    this.declaration = declaration;
    this.unit = declaration.unit();
    SourceSpan header = entrySpan();
    this.entry =
        asm.add(
            NodeKind.ENTRY,
            header,
            spans.label(header),
            List.of(),
            List.of(),
            false,
            Continuation.NONE);
    this.exit =
        asm.add(
            NodeKind.EXIT, exitSpan(), EXIT_TEXT, List.of(), List.of(), false, Continuation.NONE);
  }

  MethodCfg build() {
    List<Pending> start = out(entry, EdgeLabel.SEQUENTIAL);
    List<Pending> end =
        switch (declaration.kind()) {
          case METHOD -> seq(bodyStatements(), start, NO_FRAMES);
          case CONSTRUCTOR -> constructorBody(start);
          case CLASS_INITIALIZER -> initializers(start);
        };
    asm.link(end, exit);
    return asm.finish(declaration);
  }

  // ── statements ─────────────────────────────────────────────────────────────

  List<Pending> seq(List<TreePath> statements, List<Pending> in, List<Frame> frames) {
    return statements.stream().reduce(in, (pending, s) -> stmt(s, pending, frames), (a, b) -> b);
  }

  List<Pending> stmt(TreePath path, List<Pending> in, List<Frame> frames) {
    return switch (path.getLeaf()) {
      case BlockTree block -> seq(children(path, block.getStatements()), in, frames);
      case LabeledStatementTree labelled -> labelled(path, labelled, in, frames);
      case IfTree t -> ifStatement(path, t, in, frames);
      case WhileLoopTree t -> whileLoop(path, t, in, frames, NO_LABEL);
      case DoWhileLoopTree t -> doWhileLoop(path, t, in, frames, NO_LABEL);
      case ForLoopTree t -> forLoop(path, t, in, frames, NO_LABEL);
      case EnhancedForLoopTree t -> forEachLoop(path, t, in, frames, NO_LABEL);
      case SynchronizedTree t -> synchronizedBlock(path, t, in, frames);
      case ReturnTree t -> returnStatement(path, in, frames);
      case ThrowTree t -> throwStatement(path, t, in, frames);
      case BreakTree t -> breakStatement(path, t, in, frames);
      case ContinueTree t -> continueStatement(path, t, in, frames);
      case AssertTree t -> assertStatement(path, t, in, frames);
      case SwitchTree t -> switchStatement(path, t, in, frames, NO_LABEL);
      case YieldTree t -> yieldStatement(path, in, frames);
      case TryTree t -> tryStatement(path, t, in, frames);
      case ClassTree localClass -> in;
      case EmptyStatementTree empty -> in;
      default ->
          out(expressionNode(NodeKind.STMT, path, List.of(), in, frames), EdgeLabel.SEQUENTIAL);
    };
  }

  private record CaseFlow(List<Pending> intoBody, List<Pending> intoTest, List<Pending> done) {}

  private List<Pending> switchStatement(
      TreePath path, SwitchTree t, List<Pending> in, List<Frame> frames, String label) {
    BreakFrame frame = new BreakFrame(asm.newFrameId(), label, true);
    List<Pending> arms =
        cases(path, t.getExpression(), t.getCases(), in, push(frame, frames), false);
    return concat(arms, asm.collected(frame.id()));
  }

  private List<Pending> switchExpression(TreePath path, List<Pending> in, List<Frame> frames) {
    SwitchExpressionTree t = (SwitchExpressionTree) path.getLeaf();
    YieldFrame frame = new YieldFrame(asm.newFrameId());
    List<Pending> arms =
        cases(path, t.getExpression(), t.getCases(), in, push(frame, frames), true);
    return concat(arms, asm.collected(frame.id()));
  }

  /**
   * One edge per case from the selector. Colon-style bodies fall through into the next body; a
   * false guard falls to the next case's test. Only a non-pattern switch statement without a
   * default can complete without matching (switch expressions and pattern switches are exhaustive).
   */
  private List<Pending> cases(
      TreePath path,
      ExpressionTree selector,
      List<? extends CaseTree> cases,
      List<Pending> in,
      List<Frame> frames,
      boolean expression) {
    int select = condition(child(path, selector), "switch ", in, frames);
    CaseFlow flow =
        children(path, cases).stream()
            .reduce(
                new CaseFlow(List.of(), List.of(), List.of()),
                (acc, c) -> oneCase(c, select, acc, frames),
                (a, b) -> b);
    boolean unmatched =
        !expression
            && cases.stream().noneMatch(this::isDefault)
            && cases.stream().noneMatch(this::hasPattern);
    List<Pending> remaining = concat(flow.intoBody(), flow.intoTest());
    return concat(
        concat(flow.done(), remaining), unmatched ? out(select, EdgeLabel.DEFAULT) : List.of());
  }

  private CaseFlow oneCase(TreePath casePath, int select, CaseFlow acc, List<Frame> frames) {
    CaseTree c = (CaseTree) casePath.getLeaf();
    List<Pending> tested = concat(acc.intoTest(), out(select, caseLabel(c)));
    Optional<Integer> guard =
        Optional.ofNullable(c.getGuard())
            .map(g -> condition(child(casePath, g), "when ", tested, frames));
    List<Pending> entering =
        concat(acc.intoBody(), guard.map(g -> out(g, EdgeLabel.TRUE)).orElse(tested));
    List<Pending> guardFalse = guard.map(g -> out(g, EdgeLabel.FALSE)).orElse(List.of());
    if (c.getCaseKind() == CaseTree.CaseKind.RULE) {
      return new CaseFlow(
          List.of(),
          guardFalse,
          concat(acc.done(), ruleBody(casePath, c.getBody(), entering, frames)));
    }
    return new CaseFlow(
        seq(children(casePath, c.getStatements()), entering, frames), guardFalse, acc.done());
  }

  /**
   * javac gives a switch statement's rule body as a statement ({@code a();}), and a switch
   * expression's as the bare value expression ({@code 10}).
   */
  private List<Pending> ruleBody(
      TreePath casePath, Tree body, List<Pending> in, List<Frame> frames) {
    TreePath bodyPath = child(casePath, body);
    return body instanceof StatementTree
        ? stmt(bodyPath, in, frames)
        : out(expressionNode(NodeKind.STMT, bodyPath, List.of(), in, frames), EdgeLabel.SEQUENTIAL);
  }

  private boolean isDefault(CaseTree c) {
    return c.getLabels().stream().anyMatch(DefaultCaseLabelTree.class::isInstance);
  }

  private boolean hasPattern(CaseTree c) {
    return c.getLabels().stream().anyMatch(PatternCaseLabelTree.class::isInstance);
  }

  private EdgeLabel caseLabel(CaseTree c) {
    List<? extends CaseLabelTree> labels = c.getLabels();
    return labels.stream().allMatch(DefaultCaseLabelTree.class::isInstance)
        ? EdgeLabel.DEFAULT
        : new EdgeLabel(
            EdgeCategory.CASE,
            labels.stream()
                .map(l -> spans.collapse(spans.of(unit, l).source()))
                .collect(Collectors.joining(", ")));
  }

  private List<TreePath> switchExpressionsIn(TreePath path) {
    List<TreePath> found = new ArrayList<>();
    new TreePathScanner<Void, Void>() {
      @Override
      public Void visitSwitchExpression(SwitchExpressionTree tree, Void unused) {
        found.add(getCurrentPath());
        return null;
      }

      @Override
      public Void visitLambdaExpression(LambdaExpressionTree tree, Void unused) {
        return null;
      }

      @Override
      public Void visitClass(ClassTree tree, Void unused) {
        return null;
      }
    }.scan(path, null);
    return List.copyOf(found);
  }

  private List<Pending> yieldStatement(TreePath path, List<Pending> in, List<Frame> frames) {
    int id = expressionNode(NodeKind.YIELD, path, List.of(), in, frames);
    frames.stream()
        .filter(YieldFrame.class::isInstance)
        .findFirst()
        .ifPresent(
            target ->
                route(
                    out(id, EdgeLabel.SEQUENTIAL),
                    frames,
                    new Jump(
                        Continuation.YIELD,
                        "yield:" + target.id(),
                        f -> f.id() == target.id(),
                        pending -> asm.collect(target.id(), pending))));
    return List.of();
  }

  private record ResourceFlow(List<Pending> pending, List<Closer> closers) {}

  private List<Pending> tryStatement(
      TreePath path, TryTree t, List<Pending> in, List<Frame> frames) {
    int id = asm.newFrameId();
    List<TreePath> catchPaths = children(path, t.getCatches());
    List<Handler> handlers = catchPaths.stream().map(this::handler).toList();
    Optional<BlockTree> finallyBlock = Optional.ofNullable(t.getFinallyBlock());
    List<TreePath> finallyBody =
        finallyBlock.map(b -> children(child(path, b), b.getStatements())).orElse(List.of());
    SourceSpan finallySpan =
        finallyBlock.map(b -> spans.keyword(unit, FINALLY, b)).orElse(SourceSpan.NONE);
    boolean hasFinally = finallyBlock.isPresent();
    HandlerFrame tryFrame =
        new HandlerFrame(id, handlers, finallyBody, hasFinally, finallySpan, frames);
    HandlerFrame catchFrame =
        new HandlerFrame(id, List.of(), finallyBody, hasFinally, finallySpan, frames);
    List<Pending> bodyOut = resourcesAndBody(path, t, in, push(tryFrame, frames));
    List<Pending> catchOut =
        IntStream.range(0, handlers.size())
            .mapToObj(i -> catchBody(catchPaths.get(i), handlers.get(i), push(catchFrame, frames)))
            .flatMap(List::stream)
            .toList();
    List<Pending> normal = concat(bodyOut, catchOut);
    return hasFinally
        ? afterCleanup(normal, () -> finallyCopy(tryFrame, Continuation.NORMAL))
        : normal;
  }

  private Handler handler(TreePath catchPath) {
    CatchTree clause = (CatchTree) catchPath.getLeaf();
    SourceSpan span = spans.upTo(unit, clause, clause.getBlock());
    int id =
        asm.add(
            NodeKind.CATCH,
            span,
            spans.label(span),
            List.of(),
            List.of(),
            false,
            Continuation.NONE);
    return new Handler(id, caughtTypes(catchPath, clause));
  }

  private List<TypeMirror> caughtTypes(TreePath catchPath, CatchTree clause) {
    TreePath parameter = child(catchPath, clause.getParameter());
    TreePath type = child(parameter, clause.getParameter().getType());
    return type.getLeaf() instanceof UnionTypeTree union
        ? children(type, union.getTypeAlternatives()).stream().map(resolver::typeOf).toList()
        : List.of(resolver.typeOf(type));
  }

  private List<Pending> catchBody(TreePath catchPath, Handler handler, List<Frame> frames) {
    CatchTree clause = (CatchTree) catchPath.getLeaf();
    return stmt(
        child(catchPath, clause.getBlock()), out(handler.entry(), EdgeLabel.SEQUENTIAL), frames);
  }

  /** Resources open in order; each is inside a frame that closes the ones opened before it. */
  private List<Pending> resourcesAndBody(
      TreePath path, TryTree t, List<Pending> in, List<Frame> frames) {
    ResourceFlow opened =
        children(path, t.getResources()).stream()
            .reduce(
                new ResourceFlow(in, List.of()),
                (acc, resource) -> open(resource, acc, frames),
                (a, b) -> b);
    List<Frame> bodyFrames = withResources(opened.closers(), frames);
    List<Pending> body = stmt(child(path, t.getBlock()), opened.pending(), bodyFrames);
    return opened.closers().isEmpty()
        ? body
        : afterCleanup(body, () -> closeCopy((ResourceFrame) bodyFrames.get(0)));
  }

  private ResourceFlow open(TreePath resource, ResourceFlow acc, List<Frame> frames) {
    List<Frame> scope = withResources(acc.closers(), frames);
    List<Pending> after =
        resource.getLeaf() instanceof VariableTree
            ? out(
                expressionNode(NodeKind.STMT, resource, List.of(), acc.pending(), scope),
                EdgeLabel.SEQUENTIAL)
            : acc.pending();
    return new ResourceFlow(
        after, concat(acc.closers(), List.of(new Closer(resource, resourceName(resource)))));
  }

  private List<Frame> withResources(List<Closer> closers, List<Frame> frames) {
    return closers.isEmpty()
        ? frames
        : push(new ResourceFrame(asm.newFrameId(), closers, frames), frames);
  }

  private String resourceName(TreePath resource) {
    return resource.getLeaf() instanceof VariableTree variable
        ? variable.getName().toString()
        : spans.of(unit, resource.getLeaf()).source();
  }

  /** Nothing completes normally into it (every path returned or threw): build no copy at all. */
  private List<Pending> afterCleanup(List<Pending> in, Supplier<Cleanup> build) {
    if (in.isEmpty()) {
      return List.of();
    }
    Cleanup cleanup = build.get();
    asm.link(in, cleanup.entry());
    return cleanup.exits();
  }

  private Cleanup finallyCopy(HandlerFrame frame, Continuation kind) {
    int id =
        asm.add(NodeKind.FINALLY, frame.finallySpan(), FINALLY, List.of(), List.of(), false, kind);
    return new Cleanup(id, seq(frame.finallyBody(), out(id, EdgeLabel.SEQUENTIAL), frame.outer()));
  }

  private Cleanup closeCopy(ResourceFrame frame) {
    List<Integer> ids =
        frame.closers().reversed().stream().map(c -> closeNode(c, frame.outer())).toList();
    IntStream.range(1, ids.size())
        .forEach(i -> asm.link(out(ids.get(i - 1), EdgeLabel.SEQUENTIAL), ids.get(i)));
    return new Cleanup(ids.get(0), out(ids.get(ids.size() - 1), EdgeLabel.SEQUENTIAL));
  }

  private int closeNode(Closer closer, List<Frame> frames) {
    return raisingNode(
        NodeKind.STMT,
        spans.of(unit, closer.resource().getLeaf()),
        spans.collapse(closer.name() + CLOSE_SUFFIX),
        List.of(resolver.closeCall(closer.resource())),
        List.of(),
        frames,
        false);
  }

  /**
   * javac runs a constructor's super(...) call, then the class's instance initializers, then the
   * rest of the body. The index leaves the prelude empty for a constructor that calls this(...).
   */
  private List<Pending> constructorBody(List<Pending> start) {
    List<TreePath> statements = bodyStatements();
    boolean explicitCall = !statements.isEmpty() && isConstructorCall(statements.get(0));
    List<Pending> afterCall = explicitCall ? stmt(statements.get(0), start, NO_FRAMES) : start;
    List<TreePath> rest = explicitCall ? statements.subList(1, statements.size()) : statements;
    return seq(rest, initializers(afterCall), NO_FRAMES);
  }

  private boolean isConstructorCall(TreePath statement) {
    return statement.getLeaf() instanceof ExpressionStatementTree expression
        && expression.getExpression() instanceof MethodInvocationTree call
        && call.getMethodSelect() instanceof IdentifierTree name
        && CONSTRUCTOR_CALLS.contains(name.getName().toString());
  }

  private List<Pending> initializers(List<Pending> in) {
    return declaration.prelude().stream()
        .reduce(in, (pending, member) -> initializer(member, pending), (a, b) -> b);
  }

  private List<Pending> initializer(TreePath member, List<Pending> in) {
    return member.getLeaf() instanceof BlockTree
        ? stmt(member, in, NO_FRAMES)
        : out(
            expressionNode(NodeKind.STMT, member, List.of(), in, NO_FRAMES), EdgeLabel.SEQUENTIAL);
  }

  private List<Pending> labelled(
      TreePath path, LabeledStatementTree t, List<Pending> in, List<Frame> frames) {
    TreePath inner = child(path, t.getStatement());
    String label = t.getLabel().toString();
    return switch (inner.getLeaf()) {
      case WhileLoopTree loop -> whileLoop(inner, loop, in, frames, label);
      case DoWhileLoopTree loop -> doWhileLoop(inner, loop, in, frames, label);
      case ForLoopTree loop -> forLoop(inner, loop, in, frames, label);
      case EnhancedForLoopTree loop -> forEachLoop(inner, loop, in, frames, label);
      default -> labelledStatement(inner, label, in, frames);
    };
  }

  private List<Pending> labelledStatement(
      TreePath inner, String label, List<Pending> in, List<Frame> frames) {
    BreakFrame frame = new BreakFrame(asm.newFrameId(), label, false);
    return concat(stmt(inner, in, push(frame, frames)), asm.collected(frame.id()));
  }

  private List<Pending> ifStatement(TreePath path, IfTree t, List<Pending> in, List<Frame> frames) {
    int cond = condition(child(path, t.getCondition()), "if ", in, frames);
    List<Pending> thenOut =
        stmt(child(path, t.getThenStatement()), out(cond, EdgeLabel.TRUE), frames);
    List<Pending> elseOut =
        Optional.ofNullable(t.getElseStatement())
            .map(e -> stmt(child(path, e), out(cond, EdgeLabel.FALSE), frames))
            .orElse(out(cond, EdgeLabel.FALSE));
    return concat(thenOut, elseOut);
  }

  private List<Pending> whileLoop(
      TreePath path, WhileLoopTree t, List<Pending> in, List<Frame> frames, String label) {
    int cond = condition(child(path, t.getCondition()), "while ", in, frames);
    LoopFrame frame = new LoopFrame(asm.newFrameId(), label, cond);
    asm.link(
        stmt(child(path, t.getStatement()), out(cond, EdgeLabel.TRUE), push(frame, frames)), cond);
    return concat(out(cond, EdgeLabel.FALSE), asm.collected(frame.id()));
  }

  /**
   * The body runs before the condition, and the back edge must re-enter the body's first node,
   * which is only known once the body is built: build it from a sentinel, then rewire.
   */
  private List<Pending> doWhileLoop(
      TreePath path, DoWhileLoopTree t, List<Pending> in, List<Frame> frames, String label) {
    int cond = condition(child(path, t.getCondition()), "while ", List.of(), frames);
    LoopFrame frame = new LoopFrame(asm.newFrameId(), label, cond);
    int sentinel = asm.newSentinel();
    asm.link(
        stmt(
            child(path, t.getStatement()),
            out(sentinel, EdgeLabel.SEQUENTIAL),
            push(frame, frames)),
        cond);
    asm.rewire(sentinel, in).forEach(bodyEntry -> asm.link(out(cond, EdgeLabel.TRUE), bodyEntry));
    return concat(out(cond, EdgeLabel.FALSE), asm.collected(frame.id()));
  }

  private List<Pending> forLoop(
      TreePath path, ForLoopTree t, List<Pending> in, List<Frame> frames, String label) {
    List<Pending> afterInit = seq(children(path, t.getInitializer()), in, frames);
    Optional<ExpressionTree> test = Optional.ofNullable(t.getCondition());
    List<ResolvedCall> testCalls =
        test.map(c -> resolver.callsIn(child(path, c), Set.of())).orElse(List.of());
    int cond = header(spans.loopHeader(unit, t, t.getStatement()), testCalls, afterInit, frames);
    int continueTarget =
        t.getUpdate().isEmpty() ? cond : updateNode(path, t.getUpdate(), cond, frames);
    LoopFrame frame = new LoopFrame(asm.newFrameId(), label, continueTarget);
    asm.link(
        stmt(child(path, t.getStatement()), out(cond, EdgeLabel.TRUE), push(frame, frames)),
        continueTarget);
    List<Pending> exhausted = test.isPresent() ? out(cond, EdgeLabel.FALSE) : List.of();
    return concat(exhausted, asm.collected(frame.id()));
  }

  private int updateNode(
      TreePath path, List<? extends StatementTree> updates, int cond, List<Frame> frames) {
    SourceSpan span = spans.spanning(unit, updates.get(0), updates.get(updates.size() - 1));
    List<ResolvedCall> calls =
        children(path, updates).stream()
            .flatMap(u -> resolver.callsIn(u, Set.of()).stream())
            .toList();
    int id = raisingNode(NodeKind.STMT, span, spans.label(span), calls, List.of(), frames, false);
    asm.link(out(id, EdgeLabel.SEQUENTIAL), cond);
    return id;
  }

  private List<Pending> forEachLoop(
      TreePath path, EnhancedForLoopTree t, List<Pending> in, List<Frame> frames, String label) {
    TreePath iterable = child(path, t.getExpression());
    List<ResolvedCall> calls =
        concat(resolver.callsIn(iterable, Set.of()), resolver.iteratorCalls(iterable));
    int cond = header(spans.loopHeader(unit, t, t.getStatement()), calls, in, frames);
    LoopFrame frame = new LoopFrame(asm.newFrameId(), label, cond);
    asm.link(
        stmt(child(path, t.getStatement()), out(cond, EdgeLabel.NEXT), push(frame, frames)), cond);
    return concat(out(cond, EdgeLabel.FALSE), asm.collected(frame.id()));
  }

  private List<Pending> synchronizedBlock(
      TreePath path, SynchronizedTree t, List<Pending> in, List<Frame> frames) {
    SourceSpan span = spans.upTo(unit, t, t.getBlock());
    List<ResolvedCall> calls = resolver.callsIn(child(path, t.getExpression()), Set.of());
    int id = raisingNode(NodeKind.STMT, span, spans.label(span), calls, List.of(), frames, false);
    asm.link(in, id);
    return stmt(child(path, t.getBlock()), out(id, EdgeLabel.SEQUENTIAL), frames);
  }

  private List<Pending> returnStatement(TreePath path, List<Pending> in, List<Frame> frames) {
    int id = expressionNode(NodeKind.RETURN, path, List.of(), in, frames);
    route(
        out(id, EdgeLabel.SEQUENTIAL),
        frames,
        new Jump(Continuation.RETURN, RETURN_KEY, f -> false, pending -> asm.link(pending, exit)));
    return List.of();
  }

  private List<Pending> throwStatement(
      TreePath path, ThrowTree t, List<Pending> in, List<Frame> frames) {
    TypeMirror thrown = resolver.typeOf(child(path, t.getExpression()));
    expressionNode(NodeKind.THROW, path, List.of(thrown), in, frames);
    return List.of();
  }

  private List<Pending> breakStatement(
      TreePath path, BreakTree t, List<Pending> in, List<Frame> frames) {
    int id = expressionNode(NodeKind.BREAK, path, List.of(), in, frames);
    String label = labelOf(t.getLabel());
    frames.stream()
        .filter(f -> breaksTo(f, label))
        .findFirst()
        .ifPresent(
            target ->
                route(
                    out(id, EdgeLabel.SEQUENTIAL),
                    frames,
                    new Jump(
                        Continuation.BREAK,
                        "break:" + target.id(),
                        f -> f.id() == target.id(),
                        pending -> asm.collect(target.id(), pending))));
    return List.of();
  }

  private boolean breaksTo(Frame frame, String label) {
    return switch (frame) {
      case LoopFrame loop -> label.isEmpty() || label.equals(loop.label());
      case BreakFrame block ->
          label.isEmpty() ? block.unlabelledTarget() : label.equals(block.label());
      default -> false;
    };
  }

  private List<Pending> continueStatement(
      TreePath path, ContinueTree t, List<Pending> in, List<Frame> frames) {
    int id = expressionNode(NodeKind.CONTINUE, path, List.of(), in, frames);
    String label = labelOf(t.getLabel());
    frames.stream()
        .filter(LoopFrame.class::isInstance)
        .map(LoopFrame.class::cast)
        .filter(loop -> label.isEmpty() || label.equals(loop.label()))
        .findFirst()
        .ifPresent(
            target ->
                route(
                    out(id, EdgeLabel.SEQUENTIAL),
                    frames,
                    new Jump(
                        Continuation.CONTINUE,
                        "continue:" + target.id(),
                        f -> f.id() == target.id(),
                        pending -> asm.link(pending, target.continueTarget()))));
    return List.of();
  }

  private List<Pending> assertStatement(
      TreePath path, AssertTree t, List<Pending> in, List<Frame> frames) {
    int cond = condition(child(path, t.getCondition()), "assert ", in, frames);
    Optional<TreePath> detail = Optional.ofNullable(t.getDetail()).map(d -> child(path, d));
    List<ResolvedCall> detailCalls =
        detail.map(d -> resolver.callsIn(d, Set.of())).orElse(List.of());
    String detailText = detail.map(d -> spans.of(unit, d.getLeaf()).source()).orElse("");
    int failure =
        raisingNode(
            NodeKind.THROW,
            spans.of(unit, t),
            spans.collapse("throw new AssertionError(" + detailText + ")"),
            detailCalls,
            List.of(exceptions.assertionError()),
            frames,
            false);
    asm.link(out(cond, EdgeLabel.FALSE), failure);
    return out(cond, EdgeLabel.TRUE);
  }

  // ── nodes ──────────────────────────────────────────────────────────────────

  /**
   * A statement-level expression. Any switch expressions inside it run first, as their own
   * subgraph, and the statement's node then holds only the calls outside them.
   */
  int expressionNode(
      NodeKind kind,
      TreePath path,
      List<TypeMirror> explicit,
      List<Pending> in,
      List<Frame> frames) {
    List<TreePath> switches = switchExpressionsIn(path);
    List<Pending> ready =
        switches.stream()
            .reduce(in, (pending, sw) -> switchExpression(sw, pending, frames), (a, b) -> b);
    Set<Tree> expanded =
        switches.stream().map(TreePath::getLeaf).collect(Collectors.toUnmodifiableSet());
    int id = sourceNode(kind, path, resolver.callsIn(path, expanded), explicit, frames);
    asm.link(ready, id);
    return id;
  }

  int condition(TreePath expression, String prefix, List<Pending> in, List<Frame> frames) {
    SourceSpan span = spans.of(unit, expression.getLeaf());
    int id =
        raisingNode(
            NodeKind.COND,
            span,
            spans.label(prefix, span),
            resolver.callsIn(expression, Set.of()),
            List.of(),
            frames,
            false);
    asm.link(in, id);
    return id;
  }

  private int header(
      SourceSpan span, List<ResolvedCall> calls, List<Pending> in, List<Frame> frames) {
    int id = raisingNode(NodeKind.COND, span, spans.label(span), calls, List.of(), frames, false);
    asm.link(in, id);
    return id;
  }

  int sourceNode(
      NodeKind kind,
      TreePath path,
      List<ResolvedCall> calls,
      List<TypeMirror> explicit,
      List<Frame> frames) {
    Tree leaf = path.getLeaf();
    boolean synthetic = !spans.positioned(unit, leaf);
    SourceSpan span = synthetic ? entrySpan() : spans.of(unit, leaf);
    String text = synthetic ? spans.collapse(leaf.toString()) : spans.label(span);
    return raisingNode(kind, span, text, calls, explicit, frames, synthetic);
  }

  /**
   * Adds a node and routes what it may raise. Declared and explicit exceptions may escape the
   * method; the unchecked baseline of every executed call only reaches handlers and cleanups.
   */
  int raisingNode(
      NodeKind kind,
      SourceSpan span,
      String text,
      List<ResolvedCall> calls,
      List<TypeMirror> explicit,
      List<Frame> frames,
      boolean synthetic) {
    List<ResolvedCall> executed = calls.stream().filter(this::executes).toList();
    List<TypeMirror> declared =
        Stream.concat(explicit.stream(), executed.stream().flatMap(c -> c.thrownTypes().stream()))
            .toList();
    List<TypeMirror> baseline = executed.isEmpty() ? List.of() : exceptions.unchecked();
    List<String> raises =
        Stream.concat(declared.stream(), baseline.stream())
            .map(exceptions::name)
            .distinct()
            .toList();
    int id = asm.add(kind, span, text, calls, raises, synthetic, Continuation.NONE);
    declared.forEach(t -> routeException(out(id, EdgeLabel.SEQUENTIAL), t, frames, true));
    baseline.forEach(t -> routeException(out(id, EdgeLabel.SEQUENTIAL), t, frames, false));
    return id;
  }

  private boolean executes(ResolvedCall call) {
    return call.kind() != CallKind.REFERENCE;
  }

  // ── abrupt completion ──────────────────────────────────────────────────────

  void route(List<Pending> in, List<Frame> frames, Jump jump) {
    if (frames.isEmpty() || jump.isTarget().test(frames.get(0))) {
      jump.arrive().accept(in);
      return;
    }
    Frame head = frames.get(0);
    List<Frame> rest = frames.subList(1, frames.size());
    cleanupOf(head, jump.kind())
        .ifPresentOrElse(
            build ->
                through(in, head.id() + "|" + jump.key(), build, exits -> route(exits, rest, jump)),
            () -> route(in, rest, jump));
  }

  Optional<Supplier<Cleanup>> cleanupOf(Frame frame, Continuation kind) {
    return switch (frame) {
      case HandlerFrame handler when handler.hasFinally() ->
          Optional.of(() -> finallyCopy(handler, kind));
      case ResourceFrame resources -> Optional.of(() -> closeCopy(resources));
      default -> Optional.empty();
    };
  }

  private void through(
      List<Pending> in, String key, Supplier<Cleanup> build, Consumer<List<Pending>> onward) {
    Optional<Cleanup> existing = asm.cleanup(key);
    Cleanup cleanup = existing.orElseGet(() -> asm.remember(key, build.get()));
    asm.link(in, cleanup.entry());
    if (existing.isEmpty()) {
      onward.accept(cleanup.exits());
    }
  }

  void routeException(List<Pending> in, TypeMirror type, List<Frame> frames, boolean escapes) {
    if (frames.isEmpty()) {
      if (escapes) {
        asm.link(relabel(in, EdgeLabel.THROW), exit);
      }
      return;
    }
    Frame head = frames.get(0);
    List<Frame> rest = frames.subList(1, frames.size());
    if (head instanceof HandlerFrame handler && caught(in, type, handler)) {
      return;
    }
    String typeName = exceptions.name(type);
    cleanupOf(head, Continuation.EXCEPTION)
        .ifPresentOrElse(
            build ->
                throughForType(
                    relabel(in, new EdgeLabel(EdgeCategory.EXCEPTION, typeName)),
                    head.id() + "|" + EXCEPTION_KEY,
                    typeName,
                    build,
                    exits -> routeException(exits, type, rest, true)),
            () -> routeException(in, type, rest, escapes));
  }

  /**
   * Links every clause that may catch {@code type} (each matching alternative of a multi-catch gets
   * its own labelled edge); true when one definitely does.
   */
  private boolean caught(List<Pending> in, TypeMirror type, HandlerFrame frame) {
    frame.handlers().stream()
        .takeWhile(h -> matching(h, t -> exceptions.isSubtype(type, t)).isEmpty())
        .forEach(
            h ->
                h.types().stream()
                    .filter(t -> exceptions.isSubtype(t, type))
                    .forEach(t -> linkHandler(in, t, h)));
    Optional<Handler> definite =
        frame.handlers().stream()
            .filter(h -> matching(h, t -> exceptions.isSubtype(type, t)).isPresent())
            .findFirst();
    definite.ifPresent(
        h -> linkHandler(in, matching(h, t -> exceptions.isSubtype(type, t)).orElseThrow(), h));
    return definite.isPresent();
  }

  private Optional<TypeMirror> matching(
      Handler handler, java.util.function.Predicate<TypeMirror> test) {
    return handler.types().stream().filter(test).findFirst();
  }

  private void linkHandler(List<Pending> in, TypeMirror caughtAs, Handler handler) {
    asm.link(
        relabel(in, new EdgeLabel(EdgeCategory.EXCEPTION, exceptions.name(caughtAs))),
        handler.entry());
  }

  /** One exception cleanup copy per frame, routed onward once per exception type reaching it. */
  private void throughForType(
      List<Pending> in,
      String key,
      String typeName,
      Supplier<Cleanup> build,
      Consumer<List<Pending>> onward) {
    if (in.isEmpty()) {
      return;
    }
    Cleanup cleanup = asm.cleanup(key).orElseGet(() -> asm.remember(key, build.get()));
    asm.link(in, cleanup.entry());
    if (asm.firstRoute(key + "|" + typeName)) {
      onward.accept(cleanup.exits());
    }
  }

  // ── spans ──────────────────────────────────────────────────────────────────

  SourceSpan entrySpan() {
    return declaration.path().getLeaf() instanceof MethodTree method
            && spans.positioned(unit, method)
            && spans.positioned(unit, method.getBody())
        ? spans.upTo(unit, method, method.getBody())
        : spans.classHeader(unit, enclosingClass());
  }

  private SourceSpan exitSpan() {
    return declaration.path().getLeaf() instanceof MethodTree method
            && spans.positioned(unit, method.getBody())
        ? spans.closingBrace(unit, method.getBody())
        : spans.classHeader(unit, enclosingClass());
  }

  private ClassTree enclosingClass() {
    return (ClassTree)
        Stream.iterate(declaration.path(), Objects::nonNull, TreePath::getParentPath)
            .map(TreePath::getLeaf)
            .filter(ClassTree.class::isInstance)
            .findFirst()
            .orElseThrow();
  }

  // ── helpers ────────────────────────────────────────────────────────────────

  List<TreePath> bodyStatements() {
    MethodTree method = (MethodTree) declaration.path().getLeaf();
    TreePath body = child(declaration.path(), method.getBody());
    return children(body, method.getBody().getStatements());
  }

  List<TreePath> children(TreePath parent, List<? extends Tree> trees) {
    return trees.stream().map(t -> new TreePath(parent, t)).toList();
  }

  TreePath child(TreePath parent, Tree tree) {
    return new TreePath(parent, tree);
  }

  List<Frame> push(Frame frame, List<Frame> frames) {
    return Stream.concat(Stream.of(frame), frames.stream()).toList();
  }

  List<Pending> out(int node, EdgeLabel label) {
    return List.of(new Pending(node, label));
  }

  <T> List<T> concat(List<T> first, List<T> second) {
    return Stream.concat(first.stream(), second.stream()).toList();
  }

  List<Pending> relabel(List<Pending> in, EdgeLabel label) {
    return in.stream().map(p -> new Pending(p.from(), label)).toList();
  }

  private String labelOf(Name label) {
    return Optional.ofNullable(label).map(Name::toString).orElse(NO_LABEL);
  }
}
