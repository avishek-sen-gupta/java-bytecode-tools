package org.mojo.tools.sourcecfg;

import com.sun.source.tree.CompilationUnitTree;
import com.sun.source.util.TreePath;
import com.sun.source.util.Trees;
import java.util.List;
import java.util.Optional;
import javax.lang.model.util.Elements;
import javax.lang.model.util.Types;

/** The attributed compilation units and the javac utilities that interpret them. */
public record AttributedSources(
    List<CompilationUnitTree> units,
    Trees trees,
    Elements elements,
    Types types,
    List<String> errors) {

  /**
   * Whether javac entered this class declaration. The second copy of a duplicate class gets a stub
   * symbol that is not its own declaration (wrong modifiers, no member symbols), so a non-null
   * element is not enough: the element's declaration must be this very tree.
   */
  public boolean entered(TreePath classPath) {
    return Optional.ofNullable(trees.getElement(classPath))
        .map(element -> trees.getTree(element) == classPath.getLeaf())
        .orElse(false);
  }
}
