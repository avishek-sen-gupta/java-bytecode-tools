package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import org.junit.jupiter.api.Test;

class ElResolutionTest {
  @Test
  void elResolution_unresolved_hasNullTerminal() {
    ElResolution r =
        new ElResolution(
            ElKind.UNRESOLVED, List.of(), null, UnresolvedReason.UNKNOWN_BEAN, "bean not found");
    assertNull(r.terminal());
    assertEquals(ElKind.UNRESOLVED, r.kind());
    assertEquals("bean not found", r.detail());
  }
}
