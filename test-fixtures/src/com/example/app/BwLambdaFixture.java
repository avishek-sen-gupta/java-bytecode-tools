package com.example.app;

import java.util.function.Supplier;

public class BwLambdaFixture {

  public String onlyViaMethodRef() {
    return "method-ref-only";
  }

  public Supplier<String> make() {
    return this::onlyViaMethodRef;
  }
}
