package tools.bytecode.agent.fixtures;

import java.util.Map;

/** Wrong shape: {@code onCall} is missing its {@code Object[]} parameter. */
public class MisshapenHook {

  public boolean interestedIn(String owner, String name, String descriptor) {
    return true;
  }

  public Map<String, String> onCall(String owner, String name, String descriptor) {
    return Map.of();
  }
}
