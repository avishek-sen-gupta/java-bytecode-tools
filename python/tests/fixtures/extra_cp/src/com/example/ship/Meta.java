package com.example.ship;

import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;

@Retention(RetentionPolicy.RUNTIME)
public @interface Meta {
  ElementType kind();

  Inner inner();

  String[] names();

  int n();

  char c();
}
