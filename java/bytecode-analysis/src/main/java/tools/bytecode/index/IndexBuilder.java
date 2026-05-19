package tools.bytecode.index;

import java.nio.file.Path;
import java.util.ArrayList;
import java.util.List;
import java.util.Set;
import java.util.stream.Collectors;
import sootup.core.inputlocation.AnalysisInputLocation;
import sootup.java.bytecode.frontend.inputlocation.JavaClassPathAnalysisInputLocation;
import sootup.java.core.views.JavaView;

/**
 * Orchestrates the full program-model index build: loads classes via SootUp, fans out to all row
 * extractors, and flushes 18 TSV files.
 */
public class IndexBuilder {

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

    JavaView appView = buildView(inputs, List.of());
    Set<String> appClassNames =
        appView
            .getClasses()
            .map(c -> c.getType().getFullyQualifiedName())
            .collect(Collectors.toSet());

    JavaView fullView = dependencies.isEmpty() ? appView : buildView(inputs, dependencies);

    boolean appOnly = "app".equalsIgnoreCase(scope);
    Set<String> targetClasses = appOnly ? appClassNames : null;

    TsvTableWriter clazzWriter = new TsvTableWriter(outputDir, "clazz");
    TsvTableWriter classInterfWriter = new TsvTableWriter(outputDir, "class_interface");
    TsvTableWriter classAnnWriter = new TsvTableWriter(outputDir, "class_annotation");
    TsvTableWriter methodWriter = new TsvTableWriter(outputDir, "method");
    TsvTableWriter methodParamWriter = new TsvTableWriter(outputDir, "method_param");
    TsvTableWriter methodAnnWriter = new TsvTableWriter(outputDir, "method_annotation");
    TsvTableWriter fieldWriter = new TsvTableWriter(outputDir, "field");
    TsvTableWriter localWriter = new TsvTableWriter(outputDir, "local");
    TsvTableWriter stmtWriter = new TsvTableWriter(outputDir, "statement");
    TsvTableWriter cfgEdgeWriter = new TsvTableWriter(outputDir, "cfg_edge");
    TsvTableWriter bbEdgeWriter = new TsvTableWriter(outputDir, "basic_block_edge");
    TsvTableWriter trapWriter = new TsvTableWriter(outputDir, "trap");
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
    UsageRowExtractor usageEx = new UsageRowExtractor();

    fullView
        .getClasses()
        .parallel()
        .forEach(
            cls -> {
              String className = cls.getType().getFullyQualifiedName();
              if (targetClasses != null && !targetClasses.contains(className)) return;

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
                          stmtEx.cfgEdgeRows(method).forEach(cfgEdgeWriter::addRow);
                          stmtEx.basicBlockEdgeRows(method).forEach(bbEdgeWriter::addRow);
                          stmtEx.trapRows(method).forEach(trapWriter::addRow);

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
            cfgEdgeWriter,
            bbEdgeWriter,
            trapWriter,
            invocWriter,
            invocArgWriter,
            fieldReadWriter,
            fieldWriteWriter,
            sfReadWriter,
            sfWriteWriter);
    writers.forEach(TsvTableWriter::flush);
  }

  private JavaView buildView(List<String> appJars, List<String> depJars) {
    List<AnalysisInputLocation> locations = new ArrayList<>();
    appJars.forEach(jar -> locations.add(new JavaClassPathAnalysisInputLocation(jar)));
    depJars.forEach(jar -> locations.add(new JavaClassPathAnalysisInputLocation(jar)));
    return new JavaView(locations);
  }
}
