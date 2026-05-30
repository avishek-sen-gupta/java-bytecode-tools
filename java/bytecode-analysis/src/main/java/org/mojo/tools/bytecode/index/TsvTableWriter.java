package org.mojo.tools.bytecode.index;

import java.io.BufferedWriter;
import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;

/**
 * Thread-safe TSV row writer. Rows are written directly to disk as they arrive; no in-memory
 * accumulation. Tab characters within values are escaped as the two-character sequence "\t". Call
 * close() once (after all parallel processing completes) to flush and close the file.
 */
public class TsvTableWriter implements AutoCloseable {

  private final BufferedWriter writer;

  public TsvTableWriter(Path outputDir, String tableName) {
    Path outputFile = outputDir.resolve(tableName + ".tsv");
    try {
      this.writer = Files.newBufferedWriter(outputFile, StandardCharsets.UTF_8);
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  public synchronized void addRow(List<String> columns) {
    try {
      writer.write(
          String.join(
              "\t",
              columns.stream()
                  .map(v -> v.replace("\t", "\\t").replace("\n", "\\n").replace("\r", "\\r"))
                  .toList()));
      writer.newLine();
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }

  @Override
  public synchronized void close() {
    try {
      writer.close();
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }
}
