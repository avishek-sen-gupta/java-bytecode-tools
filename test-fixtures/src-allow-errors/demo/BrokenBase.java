package demo;

// Reproduces allow-errors NPE: the superclass is from a missing package, breaking
// the class hierarchy. When the supertype is unresolvable, javac cannot create
// ExecutableElement entries for methods, so trees.getElement(methodPath) returns null.
import nonexistent.pkg.Missing;

public class BrokenBase extends Missing {  // extends unresolvable type

    public void initialize() {
        // body present — DeclarationIndex tries to build a Declaration for this,
        // gets null from trees.getElement(), crashes on element.getKind()
    }
}
