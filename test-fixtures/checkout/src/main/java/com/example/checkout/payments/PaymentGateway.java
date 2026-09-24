package com.example.checkout.payments;

/** The card processor. Provided by an outside vendor; no implementation lives in this codebase. */
public interface PaymentGateway {
  Receipt charge(String cardToken, long amountInPence);
}
