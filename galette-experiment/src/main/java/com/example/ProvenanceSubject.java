package com.example;

import edu.neu.ccs.prl.galette.internal.runtime.Tag;
import edu.neu.ccs.prl.galette.internal.runtime.Tainter;

/**
 * Source-to-sink subject. The source value is routed through arithmetic, an array cell, a field, a
 * method call, and a String round-trip through the JDK, and the sink is asserted to still carry
 * the source's label.
 *
 * <p>Each intermediate variable is additionally tagged with its own label, so the sink's final
 * label set names every variable that contributed to it — provenance as a set, with no static
 * analysis at all.
 *
 * <p>DECOY, UNTOUCHED and noise are negative controls: each is tagged, and none may reach the sink.
 * Note that a negative control must be genuinely unused, not merely arithmetically cancelled —
 * taint propagation is value-insensitive, so {@code noise - noise} is 0 but still carries noise's
 * label. That is correct taint behaviour, not a bug.
 */
public class ProvenanceSubject {

    private int stashed;
    private int untouched;
    private int sideChannel;

    /**
     * Adds a label to whatever labels a value already carries.
     *
     * <p>Tainter.setTag REPLACES a value's tag rather than adding to it, so tagging each
     * intermediate directly would leave only the last label standing. Union is what accumulates
     * provenance.
     */
    private static int addLabel(int value, String label) {
        return Tainter.setTag(value, Tag.union(Tainter.getTag(value), Tag.of(label)));
    }

    public int run(int rawSeed) {
        int seed = addLabel(rawSeed, "seed");

        int scaled = addLabel(seed * 3 + 1, "scaled");

        int[] buf = new int[4];
        buf[2] = scaled;
        buf[0] = Tainter.setTag(999, Tag.of("DECOY"));

        int fromArray = addLabel(buf[2], "fromArray");

        this.stashed = fromArray;
        this.untouched = Tainter.setTag(7, Tag.of("UNTOUCHED"));

        int viaField = addLabel(this.stashed, "viaField");

        // Round-trips through the JDK: int -> String -> int. Galette instruments the JDK, so the
        // label should survive. If it does not, this is exactly where it will be lost.
        int mangled = Integer.parseInt(String.valueOf(viaField));

        return helper(mangled);
    }

    /** The sink is the return value of this call, reached across a method boundary. */
    private int helper(int v) {
        int noise = Tainter.setTag(42, Tag.of("noise"));
        this.sideChannel = noise;
        return v ^ 7;
    }

    public int untouched() {
        return untouched;
    }

    public int sideChannel() {
        return sideChannel;
    }
}
