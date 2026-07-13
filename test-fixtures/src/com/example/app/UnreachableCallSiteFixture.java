package com.example.app;

import java.util.Locale;
import java.util.MissingResourceException;
import java.util.ResourceBundle;

/**
 * Attempts to reproduce a call site whose statement lives in NO basic block.
 *
 * <p>Mirrors jdtcore's Main.relocalize(): catch a RuntimeException subclass, print, rethrow.
 */
public class UnreachableCallSiteFixture {
  static ResourceBundle bundle;

  public static void relocalizeLike() {
    try {
      bundle = ResourceBundle.getBundle("com.example.messages", Locale.getDefault());
    } catch (MissingResourceException e) {
      System.out.println("Missing resource : " + "com.example.messages".replace('.', '/'));
      throw e;
    }
  }
}
