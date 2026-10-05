package com.example.app;

/** A field nothing ever writes, so every read sees its implicit default. */
public class ConstTerminalUnsetDto {

  String code;

  public String getCode() {
    return code;
  }
}
