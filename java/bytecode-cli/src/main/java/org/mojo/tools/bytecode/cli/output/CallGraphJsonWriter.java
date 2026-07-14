package org.mojo.tools.bytecode.cli.output;

import com.fasterxml.jackson.core.JsonGenerator;
import java.io.IOException;
import java.util.List;
import java.util.Map;
import org.mojo.tools.bytecode.CallGraphBuilder;

/**
 * Streams a {@link CallGraphBuilder.CallGraphResult} to JSON via {@link JsonGenerator} instead of
 * building an intermediate wrapper object and serializing it in one pass, cutting peak heap and the
 * "hangs while serializing everything at the end" tail latency on very large call graphs. Top-level
 * fields are {@code callees}, {@code callsites}, {@code methodLines} — see docs/tools/buildcg.md
 * for the schema.
 */
public class CallGraphJsonWriter {

  public void write(JsonGenerator gen, CallGraphBuilder.CallGraphResult result) throws IOException {
    gen.writeStartObject();

    if (!result.seededFrom().isEmpty()) {
      gen.writeArrayFieldStart("seededFrom");
      for (String s : result.seededFrom()) gen.writeString(s);
      gen.writeEndArray();
    }

    gen.writeObjectFieldStart("callees");
    for (Map.Entry<String, List<String>> entry : result.graph().entrySet()) {
      gen.writeObjectField(entry.getKey(), entry.getValue());
    }
    gen.writeEndObject();

    gen.writeObjectFieldStart("callsites");
    for (Map.Entry<String, Map<String, List<CallGraphBuilder.CallSiteRef>>> entry :
        result.callsites().entrySet()) {
      gen.writeObjectField(entry.getKey(), entry.getValue());
    }
    gen.writeEndObject();

    gen.writeObjectFieldStart("methodLines");
    for (Map.Entry<String, CallGraphBuilder.MethodLineRange> entry :
        result.methodLines().entrySet()) {
      gen.writeObjectField(entry.getKey(), entry.getValue());
    }
    gen.writeEndObject();

    gen.writeEndObject();
  }
}
