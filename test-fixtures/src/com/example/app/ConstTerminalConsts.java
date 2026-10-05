package com.example.app;

/** Static fields whose values a backward slice has to recover through {@code <clinit>}. */
public class ConstTerminalConsts {

  public static final String COMPUTED = String.valueOf("PGM_B");

  public static String mutableCode = "PGM_C";

  public static final String OWN = ConstTerminalCodeSource.defaultCode();
}
