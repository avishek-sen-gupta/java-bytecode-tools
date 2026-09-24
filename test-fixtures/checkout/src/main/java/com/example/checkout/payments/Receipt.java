package com.example.checkout.payments;

public class Receipt {
  private final boolean approved;
  private final String reference;
  private final String reason;

  public Receipt(boolean approved, String reference, String reason) {
    this.approved = approved;
    this.reference = reference;
    this.reason = reason;
  }

  public boolean approved() {
    return approved;
  }

  public String reference() {
    return reference;
  }

  public String reason() {
    return reason;
  }
}
