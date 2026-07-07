package org.mojo.tools.bytecode;

import java.io.IOException;
import java.io.InputStream;
import java.io.OutputStream;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.zip.ZipEntry;
import java.util.zip.ZipInputStream;

/** Unpacks a WAR file's full contents into a target directory using java.util.zip. */
public class ZipWarUnpacker implements WarUnpacker {

  @Override
  public Path unpack(Path warFile, Path targetDir) {
    try (InputStream in = Files.newInputStream(warFile);
        ZipInputStream zis = new ZipInputStream(in)) {
      ZipEntry entry;
      while ((entry = zis.getNextEntry()) != null) {
        Path entryPath = targetDir.resolve(entry.getName()).normalize();
        if (entry.isDirectory()) {
          Files.createDirectories(entryPath);
        } else {
          Files.createDirectories(entryPath.getParent());
          try (OutputStream out = Files.newOutputStream(entryPath)) {
            zis.transferTo(out);
          }
        }
        zis.closeEntry();
      }
      return targetDir;
    } catch (IOException e) {
      throw new RuntimeException("Failed to unpack WAR: " + warFile, e);
    }
  }
}
