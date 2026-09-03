package org.mojo.tools.bytecode.cli;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import com.fasterxml.jackson.databind.SerializationFeature;
import java.io.IOException;
import java.nio.file.Files;
import java.nio.file.Path;
import org.mojo.tools.bytecode.BytecodeTracer;
import picocli.CommandLine.ParentCommand;

/** Shared setup for all subcommands — creates the tracer, handles JSON formatting helpers. */
abstract class BaseCommand implements Runnable {

  @ParentCommand CLI parent;

  final ObjectMapper mapper =
      new ObjectMapper()
          .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
          .enable(SerializationFeature.INDENT_OUTPUT)
          .configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false);

  BytecodeTracer createTracer() {
    return createTracer(false);
  }

  BytecodeTracer createTracer(boolean projectScopedDispatch) {
    return new BytecodeTracer(parent.classpath, parent.prefixes, null, projectScopedDispatch);
  }

  protected void writeJson(Path output, Object result, String label) throws IOException {
    Path parentDir = output.getParent();
    if (parentDir != null) {
      Files.createDirectories(parentDir);
    }
    mapper.writeValue(output.toFile(), result);
    System.err.println(label + ": " + output);
  }

  protected void writeStdout(Object result) throws IOException {
    System.out.println(mapper.writeValueAsString(result));
  }
}
