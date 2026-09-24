package com.example.checkout.orders;

import java.util.HashMap;
import java.util.Map;

public class OrderRepository {
  private final Map<String, Order> byId = new HashMap<>();

  public Order load(String id) {
    return byId.get(id);
  }

  public void save(Order order) {
    byId.put(order.id(), order);
  }
}
