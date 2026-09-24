package com.example.checkout.pricing;

import com.example.checkout.orders.Order;

public class ShippingPolicy {
  private static final long FREE_STANDARD_THRESHOLD = 5000;
  private static final long GOLD_EXPRESS_THRESHOLD = 20000;

  public Delivery choose(Order order) {
    switch (order.deliveryOption()) {
      case STANDARD:
        if (order.customer().isGold() && order.total() > GOLD_EXPRESS_THRESHOLD
            || order.hasManualOverride()) {
          return Delivery.EXPRESS_FREE;
        }
        return order.total() > FREE_STANDARD_THRESHOLD ? Delivery.STANDARD_FREE : Delivery.STANDARD;
      case NEXT_DAY:
        return Delivery.NEXT_DAY;
      default:
        return Delivery.COLLECT;
    }
  }
}
