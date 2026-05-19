package tools.bytecode.index;

import java.io.IOException;
import java.io.UncheckedIOException;
import java.nio.charset.StandardCharsets;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.concurrent.CopyOnWriteArrayList;

/**
 * Thread-safe TSV row collector. Rows are accumulated in memory; call flush() once (after all
 * parallel processing completes) to write the file. Tab characters within values are escaped as the
 * two-character sequence "\t".
 */
public class TsvTableWriter {

  private final Path outputFile;
  private final CopyOnWriteArrayList<List<String>> rows = new CopyOnWriteArrayList<>();

  public TsvTableWriter(Path outputDir, String tableName) {
    this.outputFile = outputDir.resolve(tableName + ".tsv");
  }

  public void addRow(List<String> columns) {
    rows.add(List.copyOf(columns));
  }

  public void flush() {
    List<String> lines =
        rows.stream()
            .map(cols -> String.join("\t", cols.stream().map(v -> v.replace("\t", "\\t")).toList()))
            .toList();
    try {
      Files.write(outputFile, lines, StandardCharsets.UTF_8);
    } catch (IOException e) {
      throw new UncheckedIOException(e);
    }
  }
}
