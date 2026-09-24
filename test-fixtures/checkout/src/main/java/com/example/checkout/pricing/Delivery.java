package com.example.checkout.pricing;

public enum Delivery {
  STANDARD(495),
  STANDARD_FREE(0),
  EXPRESS_FREE(0),
  NEXT_DAY(695),
  COLLECT(0);

  private final long fee;

  Delivery(long fee) {
    this.fee = fee;
  }

  public long fee() {
    return fee;
  }
}
