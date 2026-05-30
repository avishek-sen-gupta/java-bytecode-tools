package org.mojo.tools.bytecode.cli;

import java.io.IOException;
import java.net.URL;
import java.net.URLClassLoader;
import java.nio.file.Path;
import java.nio.file.Paths;
import java.util.Arrays;
import java.util.Map;
import org.mojo.tools.bytecode.BytecodeTracer;
import org.mojo.tools.bytecode.DdgInterCfgArtifactBuilder;
import org.mojo.tools.bytecode.FieldDepEnricher;
import org.mojo.tools.bytecode.artifact.Artifact;
import org.mojo.tools.bytecode.artifact.ReflectiveTypeResolver;
import picocli.CommandLine.Command;
import picocli.CommandLine.Option;

@Command(
    name = "ddg-inter-cfg",
    mixinStandardHelpOptions = true,
    description = {
      "Read a fw-calltree JSON artifact and emit a typed {metadata, calltree, ddg} artifact.",
      "Input: stdin by default, or --input <file>",
      "Output: stdout by default, or --output <file>"
    })
class DdgInterCfgCommand extends BaseCommand {

  @Option(names = "--input", description = "Read fw-calltree JSON from file instead of stdin")
  Path input;

  @Option(names = "--output", description = "Write JSON to file instead of stdout")
  Path output;

  @Option(
      names = "--unbounded",
      description =
          "Enrich DDG with conservative heap (field) dependency edges within fw-calltree scope")
  boolean unbounded;

  @Override
  public void run() {
    try {
      Map<String, Object> inputGraph = readInputGraph();
      BytecodeTracer tracer = createTracer();
      FieldDepEnricher enricher = buildEnricher(tracer, inputGraph);
      ReflectiveTypeResolver typeResolver = buildTypeResolver();
      Artifact artifact =
          new DdgInterCfgArtifactBuilder(tracer, enricher, typeResolver).build(inputGraph);
      if (output != null) {
        writeJson(output, artifact, "Output");
      } else {
        writeStdout(artifact);
      }
    } catch (Exception e) {
      System.err.println("Error: " + e.getMessage());
      throw new RuntimeException(e.getMessage(), e);
    }
  }

  private FieldDepEnricher buildEnricher(BytecodeTracer tracer, Map<String, Object> input) {
    if (!unbounded) {
      return null;
    }
    return new FieldDepEnricher((mA, lA, mB, lB) -> true, tracer::resolveMethod);
  }

  private ReflectiveTypeResolver buildTypeResolver() throws Exception {
    URL[] urls =
        Arrays.stream(parent.classpath.split(":"))
            .filter(p -> !p.isBlank())
            .map(
                p -> {
                  try {
                    return Paths.get(p).toUri().toURL();
                  } catch (Exception e) {
                    throw new RuntimeException(e);
                  }
                })
            .toArray(URL[]::new);
    return new ReflectiveTypeResolver(new URLClassLoader(urls, getClass().getClassLoader()));
  }

  @SuppressWarnings("unchecked")
  private Map<String, Object> readInputGraph() throws IOException {
    if (input != null) {
      return mapper.readValue(input.toFile(), Map.class);
    }
    return mapper.readValue(System.in, Map.class);
  }
}
