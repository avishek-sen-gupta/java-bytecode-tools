package com.example.app;

/**
 * A literal handed down three call levels to a sink that only sees a parameter.
 *
 * <p>The shape a backward slice has to cross to answer "what value reached this argument": the sink
 * never sees a constant, only {@code name}, and neither does its caller. The constant is written at
 * the top and travels down as an argument, so PARAM edges carry it as far as {@code middle} and a
 * CONST_PARAM edge closes the last gap at the call site in {@code entry}.
 */
public class ConstArgFixture {

  public String entry() {
    return middle("PGM0001", 1300);
  }

  private String middle(String name, int len) {
    return sink(name, len);
  }

  private String sink(String name, int len) {
    return name + ":" + len;
  }
}
