package org.mojo.tools.bytecode;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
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

  /**
   * The project's classes: those matching a {@code --prefix}, ONE PER FULLY-QUALIFIED NAME.
   *
   * <p>{@code view.getClasses()} streams every classpath entry, so a class present in more than one
   * entry is streamed more than once. That has to be collapsed, and not merely for cost: {@code
   * view.getClass(type)} — which is what {@link MethodResolver} and therefore every line number and
   * every method body goes through — answers with ONE copy, the first on the classpath, exactly as
   * a classloader would. Keeping the duplicates means the call graph's method set is drawn from
   * copies that nothing else in the analysis will ever resolve to, so an edge can name a signature
   * whose body and line range were read out of a different copy of the same class.
   *
   * <p>So the copy kept here is not "the first one streamed" but whatever {@code view.getClass}
   * resolves the type to, which makes this method agree with the rest of the analysis by
   * construction rather than by assuming the stream order matches the classpath order.
   *
   * <p>On a classpath assembled from many deployable units this is not a rare case: shared utility
   * classes are repackaged into every unit that uses them, so the same name can appear a hundred
   * times over.
   */
  public List<JavaSootClass> getProjectClasses() {
    log.info("[init] Enumerating classes (prefixes={})...", projectPrefixes);
    long t = System.currentTimeMillis();
    List<JavaSootClass> allClasses = view.getClasses().collect(Collectors.toList());
    if (view instanceof CachedHierarchyJavaView cachedView) {
      cachedView.setTotalTypesEstimate(allClasses.size());
    }

    Map<String, JavaSootClass> byName = new LinkedHashMap<>();
    int occurrences = 0;
    for (JavaSootClass c : allClasses) {
      String fqcn = c.getType().getFullyQualifiedName();
      if (!projectPrefixes.isEmpty() && projectPrefixes.stream().noneMatch(fqcn::startsWith)) {
        continue;
      }
      occurrences++;
      byName.computeIfAbsent(fqcn, k -> view.getClass(c.getType()).orElse(c));
    }
    List<JavaSootClass> result = List.copyOf(byName.values());
    log.info(
        "[init] Found {} classes in {}ms ({} shadowed classpath occurrence(s) collapsed)",
        result.size(),
        System.currentTimeMillis() - t,
        occurrences - result.size());
    return result;
  }

  // ------------------------------------------------------------------
  // Delegating API for CallGraphBuilder, ForwardTracer, and CfgRootCommand's rooted-mode root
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
}
