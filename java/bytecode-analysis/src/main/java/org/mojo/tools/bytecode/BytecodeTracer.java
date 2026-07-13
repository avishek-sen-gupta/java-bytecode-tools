package org.mojo.tools.bytecode;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.stream.Collectors;
import org.mojo.tools.bytecode.output.IntraTrace;
import org.mojo.tools.bytecode.output.LineMapOutput;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.inputlocation.AnalysisInputLocation;
import sootup.core.model.SootMethod;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.JavaSootClass;
import sootup.java.core.views.JavaView;

/**
 * Thin facade — constructs and wires all bytecode-analysis collaborators. Public API is unchanged;
 * {@link CallGraphBuilder} and {@link ForwardTracer} receive this class as before.
 */
public class BytecodeTracer {

  private static final Logger log = LoggerFactory.getLogger(BytecodeTracer.class);

  private final JavaView view;
  private final String classpath;
  private final List<String> projectPrefixes;
  private final Path callGraphCache;
  private final StmtAnalyzer stmtAnalyzer;
  private final MethodResolver methodResolver;
  private final FrameBuilder frameBuilder;
  private final IntraproceduralSlicer slicer;
  private final LineMapReporter lineMapReporter;

  public BytecodeTracer(String classpath, List<String> prefixes, Path callGraphCache) {
    this.view = buildView(classpath);
    this.classpath = classpath;
    this.projectPrefixes = prefixes;
    this.callGraphCache = callGraphCache;
    this.stmtAnalyzer = new StmtAnalyzer();
    this.methodResolver = new MethodResolver(view, stmtAnalyzer);
    this.frameBuilder = new FrameBuilder(stmtAnalyzer);
    this.slicer = new IntraproceduralSlicer(view, methodResolver, stmtAnalyzer);
    this.lineMapReporter = new LineMapReporter(view, stmtAnalyzer);
  }

  public StmtAnalyzer getStmtAnalyzer() {
    return stmtAnalyzer;
  }

  public String getClasspath() {
    return classpath;
  }

  public List<String> getProjectPrefixes() {
    return projectPrefixes;
  }

  private static JavaView buildView(String classpath) {
    List<AnalysisInputLocation> locations = new ArrayList<>();
    for (String path : classpath.split(":")) {
      if (!path.isBlank()) {
        log.info("[init] Registering classpath entry: {}", path);
        locations.add(new JavaClassPathAnalysisInputLocation(path));
      }
    }
    log.info("[init] Building JavaView from {} location(s)...", locations.size());
    long t = System.currentTimeMillis();
    JavaView javaView = new CachedHierarchyJavaView(locations);
    log.info("[init] JavaView ready in {}ms", System.currentTimeMillis() - t);
    return javaView;
  }

  // ------------------------------------------------------------------
  // Configuration
  // ------------------------------------------------------------------

  public JavaView getView() {
    return view;
  }

  public Path getCallGraphCache() {
    return callGraphCache;
  }

  public List<JavaSootClass> getProjectClasses() {
    log.info("[init] Enumerating classes (prefixes={})...", projectPrefixes);
    long t = System.currentTimeMillis();
    List<JavaSootClass> allClasses = view.getClasses().collect(Collectors.toList());
    if (view instanceof CachedHierarchyJavaView cachedView) {
      cachedView.setTotalTypesEstimate(allClasses.size());
    }

    List<JavaSootClass> result =
        projectPrefixes.isEmpty()
            ? allClasses
            : allClasses.stream()
                .filter(
                    c ->
                        projectPrefixes.stream()
                            .anyMatch(c.getType().getFullyQualifiedName()::startsWith))
                .collect(Collectors.toList());
    log.info("[init] Found {} classes in {}ms", result.size(), System.currentTimeMillis() - t);
    return result;
  }

  // ------------------------------------------------------------------
  // Delegating API for CallGraphBuilder, ForwardTracer, and CfgIndexCommand's rooted-mode root
  // resolution (--from/--from-method/--from-line)
  // ------------------------------------------------------------------

  public SootMethod resolveMethodByName(String className, String methodName) {
    return methodResolver.resolveByName(className, methodName);
  }

  public SootMethod resolveMethod(String className, int line) {
    return methodResolver.resolveByLine(className, line);
  }

  public SootMethod resolveMethod(String methodSignature) {
    return methodResolver.resolveBySignature(methodSignature);
  }

  CallFrame buildFrame(SootMethod method, String sig) {
    return frameBuilder.buildFrame(method, sig);
  }

  CallFrame buildFlatFrame(SootMethod method, String sig) {
    return frameBuilder.buildFlatFrame(method, sig);
  }

  // ------------------------------------------------------------------
  // Public feature methods
  // ------------------------------------------------------------------

  public IntraTrace trace(String className, int fromLine, int toLine) {
    return slicer.trace(className, fromLine, toLine);
  }

  public LineMapOutput dumpLineMap(String className) {
    return lineMapReporter.dumpLineMap(className);
  }

  /**
   * Returns the method signatures of all direct callees of the given method, computed on-demand by
   * scanning the method body. Returns empty list if the method is not found, has no body, or throws
   * during analysis.
   */
  public List<String> computeCallees(String methodSig) {
    try {
      SootMethod method = resolveMethod(methodSig);
      if (!method.hasBody()) return List.of();
      return method.getBody().getStmtGraph().getStmts().stream()
          .flatMap(stmt -> stmtAnalyzer.extractInvoke(stmt).stream())
          .map(invoke -> invoke.getMethodSignature().toString())
          .distinct()
          .toList();
    } catch (Exception e) {
      log.warn("computeCallees: could not resolve callees for {}: {}", methodSig, e.getMessage());
      return List.of();
    }
  }
}
