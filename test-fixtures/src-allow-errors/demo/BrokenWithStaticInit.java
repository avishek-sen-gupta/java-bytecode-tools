package demo;

// Reproduces allow-errors NPE bug 2: missing import causes javac to fail to attribute
// this class, AND the class has a static initializer. trees.getElement(classPath) returns
// null, which is then passed to namer.classInitializer(null) at DeclarationIndex.java:118.
import nonexistent.pkg.Missing;

public class BrokenWithStaticInit {

    static final String VALUE = "hello"; // triggers static initializer block in javac

    static {
        System.out.println("static init");
    }
}
