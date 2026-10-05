package com.example.app;

/**
 * Each entry point hands {@link #sink} a value that originates as a literal somewhere other than
 * the call site, so a backward slice from {@code code} has to find it by following the value.
 */
public class ConstTerminalFixture {

  public String inlinedConstant() {
    return sink(ConstTerminalConsts.INLINED);
  }

  public String inlinedConstantViaGetter() {
    return sink(ConstTerminalConsts.viaGetter());
  }

  public String instanceField() {
    return sink(new ConstTerminalDto().getCode());
  }

  public String instanceFieldOverwrittenBySetter() {
    ConstTerminalDto dto = new ConstTerminalDto();
    dto.setCode("PGM9999");
    return sink(dto.getCode());
  }

  public String unsetInstanceField() {
    return sink(new ConstTerminalUnsetDto().getCode());
  }

  public String staticField() {
    return sink(ConstTerminalConsts.mutableCode);
  }

  public String staticFieldFromJdkCall() {
    return sink(ConstTerminalConsts.COMPUTED);
  }

  public String staticFieldFromOwnCall() {
    return sink(ConstTerminalConsts.OWN);
  }

  private String sink(String code) {
    return "sent:" + code;
  }
}
