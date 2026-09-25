package demo;

// Clean class — the analysis root. Calls into both broken classes.
// src-xcfg --root demo.Root#start --allow-errors should crash with NPE in DeclarationIndex.
public class Root extends BrokenBase {

    public void start() {
        initialize();                    // call into BrokenBase (bug 1 path)
        BrokenWithStaticInit.VALUE.length(); // reference that forces BrokenWithStaticInit
                                             // into the declaration index (bug 2 path)
    }
}
