package demo;

// Reproduces allow-errors NPE: a duplicate class declaration causes javac to fail to
// attribute the second copy's methods, so trees.getElement(methodPath) returns null,
// crashing on element.getKind() at DeclarationIndex.java:129.
//
// To reproduce: pass the directory containing this file as TWO --src roots, or add
// a second copy of this file in a different --src directory with the same package/name.
public class Duplicate {
    public void method() {
        // body present — will crash DeclarationIndex when this class appears twice
    }
}
