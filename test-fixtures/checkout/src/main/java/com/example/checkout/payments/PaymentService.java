package com.example.checkout.payments;

import com.example.checkout.orders.Order;
import com.example.checkout.pricing.Delivery;

public class PaymentService {
  private final PaymentGateway gateway;

  public PaymentService(PaymentGateway gateway) {
    this.gateway = gateway;
  }

  public void charge(Order order, String cardToken, Delivery delivery)
      throws PaymentDeclinedException {
    long amount = order.total() + delivery.fee();
    if (amount <= 0) {
      throw new IllegalArgumentException("nothing to charge for order " + order.id());
    }
    Receipt receipt = gateway.charge(cardToken, amount);
    if (!receipt.approved()) {
      throw new PaymentDeclinedException(receipt.reason());
    }
    order.recordPayment(receipt.reference());
  }
}
