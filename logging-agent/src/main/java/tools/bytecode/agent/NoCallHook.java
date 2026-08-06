package tools.bytecode.agent;

import java.util.Map;

/** The binding in force when -Dlogging.agent.hook is unset: nothing is woven, nothing is emitted. */
public final class NoCallHook implements CallHookBinding {

  @Override
  public boolean interestedIn(String owner, String name, String descriptor) {
    return false;
  }

  @Override
  public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
    return Map.of();
  }
}
