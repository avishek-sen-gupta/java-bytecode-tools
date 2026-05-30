package org.mojo.tools.bytecode;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import org.mojo.tools.bytecode.output.UsageEntry;
import sootup.core.jimple.common.ref.JInstanceFieldRef;
import sootup.core.jimple.common.ref.JStaticFieldRef;
import sootup.core.jimple.common.stmt.JAssignStmt;
import sootup.core.model.SootMethod;
import sootup.core.signatures.FieldSignature;

public class UsagesBuilder {

  private final BytecodeTracer tracer;
  private final StmtAnalyzer analyzer;

  public UsagesBuilder(BytecodeTracer tracer) {
    this.tracer = tracer;
    this.analyzer = new StmtAnalyzer();
  }

  public Map<String, Object> buildForField(String className, String fieldName) {
    List<UsageEntry> usages = new ArrayList<>();

    tracer
        .getProjectClasses()
        .forEach(
            cls ->
                cls.getMethods().stream()
                    .filter(SootMethod::hasBody)
                    .forEach(
                        method -> {
                          String callerSig = method.getSignature().toString();
                          String callerClass =
                              method.getDeclaringClassType().getFullyQualifiedName();
                          String callerMethod = method.getName();

                          method
                              .getBody()
                              .getStmtGraph()
                              .getNodes()
                              .forEach(
                                  stmt -> {
                                    if (!(stmt instanceof JAssignStmt assignStmt)) return;
                                    int line = analyzer.stmtLine(stmt);

                                    if (assignStmt.getLeftOp() instanceof JInstanceFieldRef ref
                                        && fieldMatches(
                                            ref.getFieldSignature(), className, fieldName)) {
                                      usages.add(
                                          entry(
                                              callerClass, callerMethod, callerSig, line, "write"));
                                    }
                                    if (assignStmt.getLeftOp() instanceof JStaticFieldRef ref
                                        && fieldMatches(
                                            ref.getFieldSignature(), className, fieldName)) {
                                      usages.add(
                                          entry(
                                              callerClass, callerMethod, callerSig, line, "write"));
                                    }

                                    if (assignStmt.getRightOp() instanceof JInstanceFieldRef ref
                                        && fieldMatches(
                                            ref.getFieldSignature(), className, fieldName)) {
                                      usages.add(
                                          entry(
                                              callerClass, callerMethod, callerSig, line, "read"));
                                    }
                                    if (assignStmt.getRightOp() instanceof JStaticFieldRef ref
                                        && fieldMatches(
                                            ref.getFieldSignature(), className, fieldName)) {
                                      usages.add(
                                          entry(
                                              callerClass, callerMethod, callerSig, line, "read"));
                                    }
                                  });
                        }));

    Map<String, Object> metadata = new LinkedHashMap<>();
    metadata.put("tool", "usages");
    metadata.put("class", className);
    metadata.put("field", fieldName);
    return Map.of("usages", usages, "metadata", metadata);
  }

  public Map<String, Object> buildForMethod(String className, String methodName) {
    List<UsageEntry> usages = new ArrayList<>();

    tracer
        .getProjectClasses()
        .forEach(
            cls ->
                cls.getMethods().stream()
                    .filter(SootMethod::hasBody)
                    .forEach(
                        method -> {
                          String callerSig = method.getSignature().toString();
                          String callerClass =
                              method.getDeclaringClassType().getFullyQualifiedName();
                          String callerMethod = method.getName();

                          method
                              .getBody()
                              .getStmtGraph()
                              .getNodes()
                              .forEach(
                                  stmt -> {
                                    int line = analyzer.stmtLine(stmt);
                                    analyzer
                                        .extractInvoke(stmt)
                                        .ifPresent(
                                            invoke -> {
                                              var sig = invoke.getMethodSignature();
                                              if (sig.getDeclClassType()
                                                      .getFullyQualifiedName()
                                                      .equals(className)
                                                  && sig.getName().equals(methodName)) {
                                                usages.add(
                                                    entry(
                                                        callerClass,
                                                        callerMethod,
                                                        callerSig,
                                                        line,
                                                        "invoke"));
                                              }
                                            });
                                  });
                        }));

    Map<String, Object> metadata = new LinkedHashMap<>();
    metadata.put("tool", "usages");
    metadata.put("class", className);
    metadata.put("method", methodName);
    return Map.of("usages", usages, "metadata", metadata);
  }

  private boolean fieldMatches(FieldSignature sig, String className, String fieldName) {
    return sig.getDeclClassType().getFullyQualifiedName().equals(className)
        && sig.getName().equals(fieldName);
  }

  private UsageEntry entry(String cls, String method, String sig, int line, String kind) {
    return new UsageEntry(cls, method, sig, line, kind);
  }
}
