package com.example.app;

/** Static constants and fields whose values a backward slice has to recover. */
public class ConstTerminalConsts {

  public static final String INLINED = "PGM_A";

  public static final String COMPUTED = String.valueOf("PGM_B");

  public static String mutableCode = "PGM_C";

  public static final String OWN = ConstTerminalCodeSource.defaultCode();

  public static String viaGetter() {
    return INLINED;
  }
}
