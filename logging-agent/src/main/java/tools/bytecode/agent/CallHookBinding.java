package tools.bytecode.agent;

import java.util.Map;

/**
 * The agent's view of a user-supplied call hook.
 *
 * <p>{@code interestedIn} runs at transform time, once per {@code INVOKE*} instruction visited while
 * weaving a class; returning true causes the argument-capture sequence to be woven at that site.
 * {@code onCall} runs at runtime, only at accepted sites, and an empty map emits nothing.
 */
public interface CallHookBinding {

  boolean interestedIn(String owner, String name, String descriptor);

  Map<String, String> onCall(String owner, String name, String descriptor, Object[] args);
}
