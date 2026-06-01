package org.mojo.example;

public class JbmcTest {
  public static void main(String[] args) {
    extracted(10);
  }

  private static void extracted(int a) {
    //        a = org.cprover.CProver.nondetInt();
    org.cprover.CProver.assume(a > 0);
    assert (a > 2);
  }
}
