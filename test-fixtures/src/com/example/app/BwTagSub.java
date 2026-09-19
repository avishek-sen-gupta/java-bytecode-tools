package com.example.app;

/**
 * Inherits tag() from the superclass, which wins over the interface default, so it declares none
 * itself. A call on BwTagBase nevertheless reaches BwDefaultTag.tag() because CHA collects the
 * default methods of every subtype's DIRECT interfaces.
 */
public class BwTagSub extends BwTagBase implements BwDefaultTag {}
