package com.example.app;

/**
 * A string constant containing a comma, passed alongside a second constant.
 *
 * <p>The argument list used to be recovered by slicing the rendered Jimple statement between its
 * last parentheses and splitting on commas. This shape broke that twice over: the first literal was
 * truncated at its comma, and the second argument's CONST_PARAM edge was dropped entirely.
 */
public class CommaArgFixture {

  public String entry() {
    return middle("PGM,001", 1300);
  }

  private String middle(String name, int len) {
    return sink(name, len);
  }

  private String sink(String name, int len) {
    return name + ":" + len;
  }
}
