package com.example.checkout.payments;

public class PaymentDeclinedException extends Exception {
  public PaymentDeclinedException(String reason) {
    super(reason);
  }
}
