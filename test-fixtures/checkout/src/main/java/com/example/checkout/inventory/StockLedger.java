package com.example.checkout.inventory;

import java.util.HashMap;
import java.util.Map;

public class StockLedger {
  private final Map<String, Integer> onHand = new HashMap<>();

  public int onHand(String sku) {
    return onHand.getOrDefault(sku, 0);
  }

  public void take(String sku, int quantity) {
    onHand.merge(sku, -quantity, Integer::sum);
  }

  public void put(String sku, int quantity) {
    onHand.merge(sku, quantity, Integer::sum);
  }
}
