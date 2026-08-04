package com.example;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertFalse;
import static org.junit.jupiter.api.Assertions.assertTrue;

import edu.neu.ccs.prl.galette.internal.runtime.Tag;
import edu.neu.ccs.prl.galette.internal.runtime.Tainter;
import java.util.Arrays;
import java.util.Set;
import java.util.stream.Collectors;
import org.junit.jupiter.api.Test;

class ProvenanceIT {

    private static Set<String> labelsOf(int value) {
        Tag tag = Tainter.getTag(value);
        Object[] labels = Tag.getLabels(tag);
        return labels == null
                ? Set.of()
                : Arrays.stream(labels).map(String::valueOf).collect(Collectors.toSet());
    }

    @Test
    void sinkValueIsStillCorrect() {
        // seed=5 -> scaled=16 -> buf[2]=16 -> stashed=16 -> viaField=16 -> mangled=16 -> 16^7=23
        assertEquals(23, new ProvenanceSubject().run(5));
    }

    @Test
    void sinkCarriesTheSourceLabelThroughEveryTransformation() {
        int sink = new ProvenanceSubject().run(5);

        Set<String> labels = labelsOf(sink);

        assertTrue(
                labels.contains("seed"),
                "sink must carry the source label through arithmetic, an array cell, a field, a "
                        + "JDK String round-trip and a call; got: " + labels);
    }

    @Test
    void sinkLabelSetNamesEveryContributingVariable() {
        int sink = new ProvenanceSubject().run(5);

        Set<String> labels = labelsOf(sink);

        assertEquals(
                Set.of("seed", "scaled", "fromArray", "viaField"),
                labels,
                "the label set is the provenance: every variable that contributed, and only those");
    }

    @Test
    void negativeControlsNeverReachTheSink() {
        int sink = new ProvenanceSubject().run(5);

        Set<String> labels = labelsOf(sink);

        assertFalse(labels.isEmpty(), "empty label set would satisfy every check below vacuously");
        assertFalse(labels.contains("DECOY"), "buf[0] was never read; got: " + labels);
        assertFalse(labels.contains("UNTOUCHED"), "untouched field never read; got: " + labels);
        assertFalse(labels.contains("noise"), "noise only reaches sideChannel; got: " + labels);
    }

    @Test
    void negativeControlsAreThemselvesTaggedSoTheirAbsenceIsMeaningful() {
        ProvenanceSubject subject = new ProvenanceSubject();
        subject.run(5);

        assertTrue(
                labelsOf(subject.untouched()).contains("UNTOUCHED"),
                "the UNTOUCHED control must actually carry its label, or its absence from the "
                        + "sink proves nothing");
        assertTrue(
                labelsOf(subject.sideChannel()).contains("noise"),
                "the noise control must actually carry its label, or its absence from the sink "
                        + "proves nothing");
    }
}
