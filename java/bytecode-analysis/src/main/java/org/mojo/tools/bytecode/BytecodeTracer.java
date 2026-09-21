package org.mojo.tools.bytecode;

import java.io.File;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.Stream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;
import org.mojo.tools.bytecode.output.IntraTrace;
import org.mojo.tools.bytecode.output.LineMapOutput;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.inputlocation.AnalysisInputLocation;
import sootup.core.model.SootMethod;
import sootup.core.model.SourceType;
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
    this(classpath, prefixes, callGraphCache, false);
  }

  /**
   * @param projectScopedDispatch when true, virtual-call subtype expansion is restricted to {@code
   *     prefixes} — see {@link CachingTypeHierarchy#subtypesOf}. Requires prefixes; ignored without
   *     them, since "the project" would then be the whole classpath.
   */
  public BytecodeTracer(
      String classpath, List<String> prefixes, Path callGraphCache, boolean projectScopedDispatch) {
    this.view = buildView(classpath, prefixes, projectScopedDispatch ? prefixes : List.of());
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

  /**
   * Registers each classpath entry, marking as {@link SourceType#Library} those that contain no
   * class matching any {@code --prefix}.
   *
   * <p>This is what keeps CHA inside the project. SootUp's worklist already skips any method whose
   * declaring class {@code isLibraryClass()}, and that flag comes from the source type of the input
   * location the class was read from — so an entry left at {@code Application} has all of its
   * bodies converted and walked, even though {@code buildcg} filters them out of the result
   * afterwards. On a classpath with an application server on it that is most of the work, and it is
   * also where the crashes are: a single library method whose bytecode SootUp cannot convert (empty
   * exception-table ranges are the common one) aborts the entire call graph.
   *
   * <p>The classification is inferred rather than declared, because an entry with no class inside
   * {@code --prefix} cannot contribute project code by definition — there is nothing for a caller
   * to ask about it. With no prefixes given, every entry stays {@code Application}: the caller has
   * declared the whole classpath to be the project. An entry that cannot be read, or whose contents
   * cannot be enumerated, also stays {@code Application} — the conservative direction, since it
   * only costs time.
   */
  private static JavaView buildView(
      String classpath, List<String> prefixes, List<String> dispatchPrefixes) {
    List<AnalysisInputLocation> locations = new ArrayList<>();
    int libraryEntries = 0;
    for (String path : classpath.split(":")) {
      if (path.isBlank()) continue;
      SourceType type =
          prefixes.isEmpty() || holdsProjectClasses(path, prefixes)
              ? SourceType.Application
              : SourceType.Library;
      if (type == SourceType.Library) libraryEntries++;
      log.info("[init] Registering classpath entry ({}): {}", type, path);
      locations.add(new JavaClassPathAnalysisInputLocation(path, type));
    }
    log.info(
        "[init] Building JavaView from {} location(s), {} of them library-only, dispatch scope"
            + " {}...",
        locations.size(),
        libraryEntries,
        dispatchPrefixes.isEmpty() ? "unrestricted" : "restricted to project prefixes");
    long t = System.currentTimeMillis();
    JavaView javaView = new CachedHierarchyJavaView(locations, dispatchPrefixes);
    log.info("[init] JavaView ready in {}ms", System.currentTimeMillis() - t);
    return javaView;
  }

  /**
   * True if the entry holds at least one class matching a prefix, or if its contents could not be
   * enumerated. Short-circuits on the first match, so a project entry costs almost nothing.
   */
  private static boolean holdsProjectClasses(String entry, List<String> prefixes) {
    Path p = Path.of(entry);
    try {
      if (Files.isDirectory(p)) {
        try (Stream<Path> walk = Files.walk(p)) {
          return walk.filter(f -> f.toString().endsWith(CLASS_SUFFIX))
              .anyMatch(f -> matches(fqcnOf(p.relativize(f).toString()), prefixes));
        }
      }
      if (!Files.isRegularFile(p)) return true; // wildcard entry, or absent — leave it alone
      try (ZipFile zip = new ZipFile(p.toFile())) {
        return zip.stream()
            .map(ZipEntry::getName)
            .filter(n -> n.endsWith(CLASS_SUFFIX))
            .anyMatch(n -> matches(fqcnOf(n), prefixes));
      }
    } catch (IOException | RuntimeException e) {
      log.warn("[init] Could not enumerate {} ({}); treating it as project code", entry, e);
      return true;
    }
  }

  private static final String CLASS_SUFFIX = ".class";

  /** Where a .war keeps its own classes; a jar nested in WEB-INF/lib is not looked into. */
  private static final String WAR_CLASSES = "WEB-INF/classes/";

  private static String fqcnOf(String entryName) {
    String n = entryName.replace(File.separatorChar, '/');
    if (n.startsWith(WAR_CLASSES)) n = n.substring(WAR_CLASSES.length());
    return n.substring(0, n.length() - CLASS_SUFFIX.length()).replace('/', '.');
  }

  private static boolean matches(String fqcn, List<String> prefixes) {
    return prefixes.stream().anyMatch(fqcn::startsWith);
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
  // resolution (--from in its signature, C#method and C:line forms)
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
