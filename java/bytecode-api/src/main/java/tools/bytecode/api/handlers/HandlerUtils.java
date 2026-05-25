package tools.bytecode.api.handlers;

import java.net.URL;
import java.net.URLClassLoader;
import java.nio.file.Paths;
import java.util.Arrays;
import tools.bytecode.artifact.ReflectiveTypeResolver;

class HandlerUtils {

  private HandlerUtils() {}

  static ReflectiveTypeResolver buildTypeResolver(String classpath, ClassLoader parent)
      throws Exception {
    URL[] urls =
        Arrays.stream(classpath.split(":"))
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
    return new ReflectiveTypeResolver(new URLClassLoader(urls, parent));
  }
}
