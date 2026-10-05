package com.example.app;

/** A field defaulted to a literal and read through a getter. */
public class ConstTerminalDto {

  String code = "PGM0042";

  public String getCode() {
    return code;
  }

  public void setCode(String code) {
    this.code = code;
  }
}
