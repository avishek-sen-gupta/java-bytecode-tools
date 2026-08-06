package tools.bytecode.agent.fixtures;

import java.util.LinkedHashMap;
import java.util.Map;

/**
 * A well-shaped hook: no interface, no agent import — resolved purely by method shape.
 *
 * <p>Accepts calls to a method named {@code record} and reports its arguments. Emits nothing for a
 * call whose first argument is 0, which is how the "empty map emits nothing" path is exercised.
 */
public class RecordingHook {

  public boolean interestedIn(String owner, String name, String descriptor) {
    return name.equals("record");
  }

  public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
    if (args[0].equals(0)) {
      return Map.of();
    }
    Map<String, String> fields = new LinkedHashMap<>();
    fields.put("id", String.valueOf(args[0]));
    fields.put("label", String.valueOf(args[1]));
    fields.put("size", String.valueOf(args[2]));
    fields.put("argc", String.valueOf(args.length));
    return fields;
  }
}
