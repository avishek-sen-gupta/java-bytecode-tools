package org.mojo.tools.sourcecfg;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.util.List;
import javax.tools.ToolProvider;

/** Compiles a fixture directory under src/test/resources/fixtures with the production front end. */
public final class FixtureCompiler {
  private static final Path FIXTURES = Path.of("src", "test", "resources", "fixtures");

  private final SourceDiscovery discovery = new SourceDiscovery();
  private final SourceModel model = new SourceModel(ToolProvider.getSystemJavaCompiler());

  public Path fixtureDir(String fixture) {
    return FIXTURES.resolve(fixture).toAbsolutePath();
  }

  public AttributedSources compile(String fixture) {
    AttributedSources sources = compileAllowingErrors(fixture);
    assertEquals(List.of(), sources.errors(), "fixture " + fixture + " must compile");
    return sources;
  }

  public AttributedSources compileAllowingErrors(String fixture) {
    List<Path> files = discovery.javaFiles(List.of(fixtureDir(fixture)), List.of());
    return model.compile(files, List.of(), StandardCharsets.UTF_8);
  }
}
