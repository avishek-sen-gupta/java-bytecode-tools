package com.example.app;

/**
 * Each entry point hands {@link #sink} a value that originates as a literal somewhere other than
 * the call site, so a backward slice from {@code code} has to find it by following the value.
 */
public class ConstTerminalFixture {

  public String staticField() {
    return sink(ConstTerminalConsts.mutableCode);
  }

  public String staticFieldFromJdkCall() {
    return sink(ConstTerminalConsts.COMPUTED);
  }

  public String staticFieldFromOwnCall() {
    return sink(ConstTerminalConsts.OWN);
  }

  private String sink(String code) {
    return "sent:" + code;
  }
}
