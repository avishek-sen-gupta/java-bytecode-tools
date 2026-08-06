package tools.bytecode.agent.fixtures;

/** The un-instrumented base. Never transformed; only its call sites in HookFixture are. */
public class HookBase {

  public String record(int id, String label, long size) {
    return label + ":" + id + ":" + size;
  }
}
