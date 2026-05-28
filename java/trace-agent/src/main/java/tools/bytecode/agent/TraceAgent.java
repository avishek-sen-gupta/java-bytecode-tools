package tools.bytecode.agent;

import com.fasterxml.jackson.core.type.TypeReference;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.io.File;
import java.lang.instrument.Instrumentation;
import java.nio.file.Paths;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.stream.Collectors;
import java.util.stream.IntStream;

/** JVM agent entry point. Reads path JSON, scopes instrumentation, wires TraceCollector. */
public final class TraceAgent {

  private static final ObjectMapper MAPPER = new ObjectMapper();

  public static void premain(String agentArgs, Instrumentation inst) throws Exception {
    Map<String, String> args = parseArgs(agentArgs);
    String pathFile = args.get("path");
    int pathIndex = Integer.parseInt(args.getOrDefault("path_index", "0"));
    String output = args.getOrDefault("output", "/tmp/trace.json");

    List<Map<String, Object>> path = loadPath(pathFile, pathIndex);
    Map<String, Integer> internalNameToClassId = buildClassIdMap(path);
    String[] classIdToName = buildClassIdToName(internalNameToClassId);

    TraceCollector.init(classIdToName, Paths.get(output));
    Runtime.getRuntime().addShutdownHook(new Thread(TraceCollector::flush));
    inst.addTransformer(new LineProbeTransformer(internalNameToClassId));
  }

  static Map<String, String> parseArgs(String agentArgs) {
    Map<String, String> map = new HashMap<>();
    if (agentArgs == null || agentArgs.isBlank()) return map;
    for (String pair : agentArgs.split(",")) {
      int eq = pair.indexOf('=');
      if (eq > 0) {
        map.put(pair.substring(0, eq).strip(), pair.substring(eq + 1).strip());
      }
    }
    return map;
  }

  static List<Map<String, Object>> loadPath(String pathFile, int pathIndex) throws Exception {
    List<List<Map<String, Object>>> allPaths =
        MAPPER.readValue(new File(pathFile), new TypeReference<>() {});
    if (pathIndex < 0 || pathIndex >= allPaths.size()) {
      throw new IllegalArgumentException(
          "path_index " + pathIndex + " is out of range; file has " + allPaths.size() + " path(s)");
    }
    return allPaths.get(pathIndex);
  }

  static Map<String, Integer> buildClassIdMap(List<Map<String, Object>> path) {
    var dotNames =
        path.stream()
            .map(
                step -> {
                  String cls = (String) step.get("class");
                  if (cls == null)
                    throw new IllegalArgumentException("Path step missing 'class' key: " + step);
                  return cls;
                })
            .collect(Collectors.toCollection(LinkedHashSet::new));
    var nameList = List.copyOf(dotNames);
    return IntStream.range(0, nameList.size())
        .boxed()
        .collect(Collectors.toMap(i -> nameList.get(i).replace('.', '/'), i -> i));
  }

  private static String[] buildClassIdToName(Map<String, Integer> internalNameToClassId) {
    return internalNameToClassId.entrySet().stream()
        .sorted(Map.Entry.comparingByValue())
        .map(e -> e.getKey().replace('/', '.'))
        .toArray(String[]::new);
  }
}
