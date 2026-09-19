package com.example.app;

/**
 * Declares no static initialiser of its own. Initialising it still runs {@link BwInitBase}'s, which
 * is the superclass fan-out SootUp performs and the backward search must invert.
 */
public class BwInitDerived extends BwInitBase {}
