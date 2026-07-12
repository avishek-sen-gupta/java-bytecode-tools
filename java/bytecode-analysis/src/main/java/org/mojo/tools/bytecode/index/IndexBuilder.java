package org.mojo.tools.bytecode.index;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicInteger;
import java.util.stream.Collectors;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;
import sootup.core.inputlocation.AnalysisInputLocation;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

/**
 * Orchestrates the full program-model index build: loads classes via SootUp, fans out to all row
 * extractors, and flushes 19 TSV files.
 */
public class IndexBuilder {

  private static final Logger log = LoggerFactory.getLogger(IndexBuilder.class);

  /**
   * Build the index.
   *
   * @param inputs application JARs or class directories
   * @param dependencies dependency JARs (may be empty)
   * @param outputDir directory to write TSV files (created if absent)
   * @param scope "app" to write only app-class rows; anything else writes all loaded classes
   */
  public void build(List<String> inputs, List<String> dependencies, Path outputDir, String scope)
      throws Exception {
    outputDir.toFile().mkdirs();

    log.info("[index] Building view from {} input(s)...", inputs.size());
    long t0 = System.currentTimeMillis();
    JavaView appView = buildView(inputs, List.of());
    Set<String> appClassNames =
        appView
            .getClasses()
            .map(c -> c.getType().getFullyQualifiedName())
            .collect(Collectors.toSet());
    log.info(
        "[index] View ready: {} app classes in {}ms",
        appClassNames.size(),
        System.currentTimeMillis() - t0);

    JavaView fullView = dependencies.isEmpty() ? appView : buildView(inputs, dependencies);

    boolean appOnly = "app".equalsIgnoreCase(scope);
    Set<String> targetClasses = appOnly ? appClassNames : null;
    int totalClasses =
        targetClasses != null ? targetClasses.size() : (int) fullView.getClasses().count();
    log.info("[index] Extracting rows for {} classes (scope={})...", totalClasses, scope);
    long t1 = System.currentTimeMillis();
    AtomicInteger classCount = new AtomicInteger(0);

    TsvTableWriter clazzWriter = new TsvTableWriter(outputDir, "clazz");
    TsvTableWriter classInterfWriter = new TsvTableWriter(outputDir, "class_interface");
    TsvTableWriter classAnnWriter = new TsvTableWriter(outputDir, "class_annotation");
    TsvTableWriter methodWriter = new TsvTableWriter(outputDir, "method");
    TsvTableWriter methodParamWriter = new TsvTableWriter(outputDir, "method_param");
    TsvTableWriter methodAnnWriter = new TsvTableWriter(outputDir, "method_annotation");
    TsvTableWriter fieldWriter = new TsvTableWriter(outputDir, "field");
    TsvTableWriter localWriter = new TsvTableWriter(outputDir, "local");
    TsvTableWriter stmtWriter = new TsvTableWriter(outputDir, "statement");
    TsvTableWriter trapWriter = new TsvTableWriter(outputDir, "trap");
    TsvTableWriter cfgBlockEdgeWriter = new TsvTableWriter(outputDir, "cfg_block_edge");
    TsvTableWriter cfgTrapWriter = new TsvTableWriter(outputDir, "cfg_trap");
    TsvTableWriter cfgTrapCoversWriter = new TsvTableWriter(outputDir, "cfg_trap_covers");
    TsvTableWriter invocWriter = new TsvTableWriter(outputDir, "invocation");
    TsvTableWriter invocArgWriter = new TsvTableWriter(outputDir, "invocation_arg");
    TsvTableWriter fieldReadWriter = new TsvTableWriter(outputDir, "field_read");
    TsvTableWriter fieldWriteWriter = new TsvTableWriter(outputDir, "field_write");
    TsvTableWriter sfReadWriter = new TsvTableWriter(outputDir, "static_field_read");
    TsvTableWriter sfWriteWriter = new TsvTableWriter(outputDir, "static_field_write");

    ClassRowExtractor classEx = new ClassRowExtractor(appClassNames);
    MethodRowExtractor methodEx = new MethodRowExtractor(appClassNames);
    FieldRowExtractor fieldEx = new FieldRowExtractor(appClassNames);
    StatementRowExtractor stmtEx = new StatementRowExtractor();
    CfgBlockRowExtractor cfgEx = new CfgBlockRowExtractor();
    UsageRowExtractor usageEx = new UsageRowExtractor();

    fullView
        .getClasses()
        .parallel()
        .forEach(
            cls -> {
              String className = cls.getType().getFullyQualifiedName();
              if (targetClasses != null && !targetClasses.contains(className)) return;
              int done = classCount.incrementAndGet();
              if (done % 100 == 0 || done == totalClasses) {
                log.info(
                    "[index] {}/{} classes processed ({} elapsed)",
                    done,
                    totalClasses,
                    String.format("%.1fs", (System.currentTimeMillis() - t1) / 1000.0));
              }

              clazzWriter.addRow(classEx.clazzRow(cls));
              classEx.classInterfaceRows(cls).forEach(classInterfWriter::addRow);
              classEx.classAnnotationRows(cls).forEach(classAnnWriter::addRow);

              cls.getFields().forEach(f -> fieldWriter.addRow(fieldEx.fieldRow(f)));

              cls.getMethods()
                  .forEach(
                      method -> {
                        methodWriter.addRow(methodEx.methodRow(method));
                        methodEx.methodParamRows(method).forEach(methodParamWriter::addRow);
                        methodEx.methodAnnotationRows(method).forEach(methodAnnWriter::addRow);

                        if (method.hasBody()) {
                          stmtEx.localRows(method).forEach(localWriter::addRow);
                          stmtEx.statementRows(method).forEach(stmtWriter::addRow);
                          stmtEx.trapRows(method).forEach(trapWriter::addRow);
                          cfgEx.cfgBlockEdgeRows(method).forEach(cfgBlockEdgeWriter::addRow);
                          cfgEx.cfgTrapRows(method).forEach(cfgTrapWriter::addRow);
                          cfgEx.cfgTrapCoversRows(method).forEach(cfgTrapCoversWriter::addRow);

                          usageEx.invocationRows(method).forEach(invocWriter::addRow);
                          usageEx.invocationArgRows(method).forEach(invocArgWriter::addRow);
                          usageEx.fieldReadRows(method).forEach(fieldReadWriter::addRow);
                          usageEx.fieldWriteRows(method).forEach(fieldWriteWriter::addRow);
                          usageEx.staticFieldReadRows(method).forEach(sfReadWriter::addRow);
                          usageEx.staticFieldWriteRows(method).forEach(sfWriteWriter::addRow);
                        }
                      });
            });

    List<TsvTableWriter> writers =
        List.of(
            clazzWriter,
            classInterfWriter,
            classAnnWriter,
            methodWriter,
            methodParamWriter,
            methodAnnWriter,
            fieldWriter,
            localWriter,
            stmtWriter,
            trapWriter,
            cfgBlockEdgeWriter,
            cfgTrapWriter,
            cfgTrapCoversWriter,
            invocWriter,
            invocArgWriter,
            fieldReadWriter,
            fieldWriteWriter,
            sfReadWriter,
            sfWriteWriter);
    log.info(
        "[index] Extraction done in {}s. Closing TSVs...",
        String.format("%.1f", (System.currentTimeMillis() - t1) / 1000.0));
    writers.forEach(TsvTableWriter::close);
    log.info("[index] Done. TSVs written to {}", outputDir);
  }

  private JavaView buildView(List<String> appJars, List<String> depJars) {
    List<AnalysisInputLocation> locations = new ArrayList<>();
    appJars.forEach(jar -> locations.add(new JavaClassPathAnalysisInputLocation(jar)));
    depJars.forEach(jar -> locations.add(new JavaClassPathAnalysisInputLocation(jar)));
    return new JavaView(locations);
  }
}
