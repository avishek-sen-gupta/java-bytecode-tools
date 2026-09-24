package org.mojo.tools.sourcecfg;

import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.util.Trees;
import java.util.List;
import javax.lang.model.util.Elements;
import javax.lang.model.util.Types;

/** The attributed compilation units and the javac utilities that interpret them. */
public record AttributedSources(
    List<CompilationUnitTree> units,
    Trees trees,
    Elements elements,
    Types types,
    List<String> errors) {}
