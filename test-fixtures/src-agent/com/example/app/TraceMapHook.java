package com.example.app;

import java.util.Map;
import tools.bytecode.agent.CallHookBinding;

/** Emits a hook event per hiccup call, so the pipeline has hook nodes to carry. */
public class TraceMapHook implements CallHookBinding {
  @Override
  public boolean interestedIn(String owner, String name, String descriptor) {
    return name.equals("hiccup");
  }

  @Override
  public Map<String, String> onCall(String owner, String name, String descriptor, Object[] args) {
    return Map.of("map", "Screen" + args[0]);
  }
}
