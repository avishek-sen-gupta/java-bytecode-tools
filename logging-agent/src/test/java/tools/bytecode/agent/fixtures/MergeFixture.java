package tools.bytecode.agent.fixtures;

/**
 * A branch whose two arms yield related-but-distinct types, so COMPUTE_FRAMES must name their real
 * common superclass. Writing java/lang/Object instead produces a frame the verifier rejects at the
 * subsequent invokevirtual.
 */
public class MergeFixture extends HookBase {

  public String merge(int id, String label, long size) {
    HookBase base = id > 0 ? new HookSubBase() : new HookBase();
    return base.record(id, label, size);
  }
}
