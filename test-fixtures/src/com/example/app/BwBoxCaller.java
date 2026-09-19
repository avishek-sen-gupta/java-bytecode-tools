package com.example.app;

public class BwBoxCaller {
  public Object go(BwBox<String> box) {
    return box.unwrap("boxed");
  }
}
