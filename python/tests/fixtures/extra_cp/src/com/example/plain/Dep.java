package com.example.plain;

public class Dep {
  public static void use() {
    com.example.deep.Deep.use();
  }
}
