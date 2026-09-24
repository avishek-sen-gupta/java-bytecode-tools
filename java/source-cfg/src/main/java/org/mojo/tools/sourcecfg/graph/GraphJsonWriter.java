package org.mojo.tools.sourcecfg.graph;

import com.fasterxml.jackson.core.JsonProcessingException;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.node.ArrayNode;
import com.fasterxml.jackson.databind.node.ObjectNode;
import java.io.IOException;
import java.io.OutputStream;
import java.io.UncheckedIOException;
import java.util.List;
import java.util.Locale;
import java.util.function.Function;
import org.mojo.tools.sourcecfg.MethodSignature;
import org.mojo.tools.sourcecfg.ResolvedCall;
import org.mojo.tools.sourcecfg.cfg.CfgNode;
import org.mojo.tools.sourcecfg.cfg.NodeKind;

/** The JSON contract consumed by src-xcfg-to-dot. Enum values are written lower-case. */
public final class GraphJsonWriter {
  private final ObjectMapper mapper;

  public GraphJsonWriter(ObjectMapper mapper) {
    this.mapper = mapper;
  }

  public void write(ProgramGraph graph, OutputStream out) throws IOException {
    mapper.writerWithDefaultPrettyPrinter().writeValue(out, tree(graph));
  }

  public String toJson(ProgramGraph graph) {
    try {
      return mapper.writerWithDefaultPrettyPrinter().writeValueAsString(tree(graph));
    } catch (JsonProcessingException e) {
      throw new UncheckedIOException(e);
    }
  }

  private ObjectNode tree(ProgramGraph graph) {
    ObjectNode root = mapper.createObjectNode().put("root", graph.root());
    root.set("nodes", array(graph.nodes(), this::node));
    root.set("edges", array(graph.edges(), this::edge));
    return root;
  }

  private <T> ArrayNode array(
      List<T> items, Function<T, ? extends com.fasterxml.jackson.databind.JsonNode> render) {
    ArrayNode array = mapper.createArrayNode();
    items.stream().map(render).forEach(array::add);
    return array;
  }

  private ObjectNode node(GraphNode node) {
    CfgNode cfg = node.cfg();
    ObjectNode json =
        mapper
            .createObjectNode()
            .put("id", node.id())
            .put("kind", lower(cfg.kind()))
            .put("method", node.method());
    return cfg.kind() == NodeKind.OPAQUE ? json : withSource(json, node);
  }

  private ObjectNode withSource(ObjectNode json, GraphNode node) {
    CfgNode cfg = node.cfg();
    json.put("sourcePath", cfg.span().sourcePath().toString())
        .put("fileName", cfg.span().sourcePath().getFileName().toString())
        .put("startLine", cfg.span().startLine())
        .put("endLine", cfg.span().endLine())
        .put("text", cfg.text())
        .put("source", cfg.span().source());
    json.set("calls", array(cfg.calls(), this::call));
    json.set("raises", array(cfg.raises(), mapper.getNodeFactory()::textNode));
    if (cfg.synthetic()) {
      json.put("synthetic", true);
    }
    if (cfg.kind() == NodeKind.ENTRY) {
      json.put("approximateSignature", node.approximateSignature());
    }
    if (cfg.kind() == NodeKind.FINALLY) {
      json.put("continuation", lower(cfg.continuation()));
    }
    return json;
  }

  private ObjectNode call(ResolvedCall call) {
    ObjectNode json =
        mapper
            .createObjectNode()
            .put("kind", lower(call.kind()))
            .put("static", call.staticTarget().value());
    json.set(
        "targets",
        array(
            call.targets().stream().map(MethodSignature::value).toList(),
            mapper.getNodeFactory()::textNode));
    json.put("deferredArg", call.deferredArgument());
    return json;
  }

  private ObjectNode edge(GraphEdge edge) {
    return mapper
        .createObjectNode()
        .put("from", edge.from())
        .put("to", edge.to())
        .put("kind", lower(edge.kind()))
        .put("category", lower(edge.label().category()))
        .put("detail", edge.label().detail());
  }

  private String lower(Enum<?> value) {
    return value.name().toLowerCase(Locale.ROOT);
  }
}
