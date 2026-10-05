package com.example.app;

/**
 * An argument whose value depends on a branch: either literal can reach {@link #sink}, so a
 * backward slice from {@code code} has to report both.
 */
public class BranchArgFixture {

  public String entry(boolean override) {
    String code = "PGM_X";
    if (override) {
      code = "PGM_Y";
    }
    return sink(code);
  }

  private String sink(String code) {
    return "sent:" + code;
  }
}
