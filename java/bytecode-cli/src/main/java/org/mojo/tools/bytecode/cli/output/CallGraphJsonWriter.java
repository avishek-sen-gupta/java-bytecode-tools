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
 *
 * <p>Two optional markers distinguish three graph states, and are mutually exclusive: neither
 * present means whole-program; {@code seededFrom} means a forward slice from those CHA roots;
 * {@code seededTo} means a backward slice to those targets, carrying PATH EDGES ONLY — edges that
 * lie on some path to a target, not a method's full callee set. A result claiming both throws,
 * because a graph that is forward- and backward-seeded at once would make every consumer guard
 * ambiguous.
 */
public class CallGraphJsonWriter {

  public void write(JsonGenerator gen, CallGraphBuilder.CallGraphResult result) throws IOException {
    if (!result.seededFrom().isEmpty() && !result.seededTo().isEmpty()) {
      throw new IllegalArgumentException(
          "a call graph is forward-seeded or backward-sliced, never both: seededFrom="
              + result.seededFrom().size()
              + ", seededTo="
              + result.seededTo().size());
    }

    gen.writeStartObject();

    if (!result.seededFrom().isEmpty()) {
      gen.writeArrayFieldStart("seededFrom");
      for (String s : result.seededFrom()) gen.writeString(s);
      gen.writeEndArray();
    }

    if (!result.seededTo().isEmpty()) {
      gen.writeArrayFieldStart("seededTo");
      for (String s : result.seededTo()) gen.writeString(s);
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
