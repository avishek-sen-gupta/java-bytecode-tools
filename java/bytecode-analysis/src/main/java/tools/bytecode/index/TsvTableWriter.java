package tools.bytecode.index;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.concurrent.ConcurrentLinkedQueue;

/**
 * Thread-safe TSV row collector. Rows are accumulated in memory; call flush() once (after all
 * parallel processing completes) to write the file. Tab characters within values are escaped as the
 * two-character sequence "\t".
 */
public class TsvTableWriter {

  private final Path outputFile;
  private final ConcurrentLinkedQueue<List<String>> rows = new ConcurrentLinkedQueue<>();

  public TsvTableWriter(Path outputDir, String tableName) {
    this.outputFile = outputDir.resolve(tableName + ".tsv");
  }

  public void addRow(List<String> columns) {
    rows.add(List.copyOf(columns));
  }

  public void flush() {
    try (var writer = Files.newBufferedWriter(outputFile, StandardCharsets.UTF_8)) {
      for (List<String> cols : rows) {
        writer.write(String.join("\t", cols.stream().map(v -> v.replace("\t", "\\t")).toList()));
        writer.newLine();
      }
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }
}
