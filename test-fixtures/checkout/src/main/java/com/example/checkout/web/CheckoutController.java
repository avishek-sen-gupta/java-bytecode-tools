package com.example.checkout.web;

import com.example.checkout.inventory.InventoryService;
import com.example.checkout.notify.Notifier;
import com.example.checkout.orders.Order;
import com.example.checkout.orders.OrderService;
import com.example.checkout.payments.PaymentDeclinedException;
import com.example.checkout.payments.PaymentService;
import com.example.checkout.pricing.Delivery;
import com.example.checkout.pricing.ShippingPolicy;

/** Entry point: a customer submits an order they have built up in their basket. */
public class CheckoutController {
  private final OrderService orders;
  private final InventoryService inventory;
  private final ShippingPolicy shipping;
  private final PaymentService payments;
  private final Notifier notifier;

  public CheckoutController(
      OrderService orders,
      InventoryService inventory,
      ShippingPolicy shipping,
      PaymentService payments,
      Notifier notifier) {
    this.orders = orders;
    this.inventory = inventory;
    this.shipping = shipping;
    this.payments = payments;
    this.notifier = notifier;
  }

  public String submit(String orderId, String cardToken) {
    Order order = orders.find(orderId);
    if (order == null) {
      return "NOT_FOUND";
    }
    int backOrdered = inventory.reserve(order);
    if (backOrdered > 0 && !order.acceptsBackOrder()) {
      inventory.release(order);
      return "OUT_OF_STOCK";
    }
    Delivery delivery = shipping.choose(order);
    try {
      payments.charge(order, cardToken, delivery);
    } catch (PaymentDeclinedException e) {
      inventory.release(order);
      return "PAYMENT_DECLINED";
    }
    orders.confirm(order);
    notifier.sendReceipt(order);
    return "CONFIRMED";
  }
}
