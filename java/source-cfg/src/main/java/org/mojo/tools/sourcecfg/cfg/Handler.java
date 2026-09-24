package org.mojo.tools.sourcecfg.cfg;

import java.util.List;
import javax.lang.model.type.TypeMirror;

/** One catch clause: its CATCH node and the types it names (several for a multi-catch). */
record Handler(int entry, List<TypeMirror> types) {}
