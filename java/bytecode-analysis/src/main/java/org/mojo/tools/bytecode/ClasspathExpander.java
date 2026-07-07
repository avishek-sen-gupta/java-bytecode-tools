package org.mojo.tools.bytecode;

import java.nio.file.Path;
import java.util.List;

/** Turns an already-extracted WAR root into SootUp classpath entry strings. Pure — no I/O. */
public class ClasspathExpander {

  public List<String> warEntries(Path extractedRoot) {
    return List.of(
        extractedRoot.resolve("WEB-INF/classes").toString(),
        extractedRoot.resolve("WEB-INF/lib/*").toString());
  }
}
