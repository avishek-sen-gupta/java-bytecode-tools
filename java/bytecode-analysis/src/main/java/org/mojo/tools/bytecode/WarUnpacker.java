package org.mojo.tools.bytecode;

import java.nio.file.Path;

/** Unpacks a WAR (or any zip) file into a target directory. */
public interface WarUnpacker {
  Path unpack(Path warFile, Path targetDir);
}
