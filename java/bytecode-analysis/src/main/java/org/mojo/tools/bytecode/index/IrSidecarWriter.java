package org.mojo.tools.bytecode.index;

import com.fasterxml.jackson.core.JsonEncoding;
import com.fasterxml.jackson.core.JsonGenerator;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.IOException;
import java.nio.file.Path;
import java.util.Collection;
import java.util.List;
import sootup.core.model.SootMethod;

/**
 * Emits the reaching-conditions IR sidecar: {stmtId -> {stmtKind, jimple, ast, sourceNames,
 * methodSignature, line}} over the full statement list of every given method.
 */
public class IrSidecarWriter {

  private final StatementRowExtractor extractor = new StatementRowExtractor();
  private final ObjectMapper om = new ObjectMapper();

  public void write(Collection<SootMethod> methods, Path out) throws IOException {
    try (JsonGenerator gen = om.createGenerator(out.toFile(), JsonEncoding.UTF8)) {
      gen.writeStartObject();
      for (SootMethod method : methods) {
        for (List<String> row : extractor.statementRows(method)) {
          // columns: id, stmt_id, method_sig, ordinal, line, stmt_kind, jimple, ast, block_id
          String stmtId = row.get(1);
          gen.writeObjectFieldStart(stmtId);
          gen.writeStringField("stmtKind", row.get(5));
          gen.writeStringField("jimple", row.get(6));
          gen.writeFieldName("ast");
          gen.writeTree(om.readTree(row.get(7))); // ast string -> embedded object
          gen.writeObjectFieldStart("sourceNames");
          gen.writeEndObject();
          gen.writeStringField("methodSignature", row.get(2));
          gen.writeNumberField("line", Integer.parseInt(row.get(4)));
          gen.writeEndObject();
        }
      }
      gen.writeEndObject();
    }
  }
}
