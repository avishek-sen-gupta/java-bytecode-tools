package com.example.app;

/** Calls an interface with no implementor, the shape a runtime-generated mapper takes. */
public class BwUnimplementedCaller {
  private final BwUnimplemented target;

  public BwUnimplementedCaller(BwUnimplemented target) {
    this.target = target;
  }

  public String save(String value) {
    return target.persist(value);
  }
}
