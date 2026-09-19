package com.example.app;

/**
 * Declares no greet(): the default method is the dispatch target.
 *
 * <p>Required by {@code BackwardResolverTest.aDefaultMethodIsReachedThroughASubtypesDirectInterfaceList()}
 * (asserts {@code callersOf(GREETER_GREET)} is empty) — without an implementor that leaves
 * {@code greet()} undeclared, {@link BwGreeter#greet()} would not remain a default method nobody
 * calls, and that assertion would no longer exercise anything.
 */
public class BwPlainGreeter implements BwGreeter {}
