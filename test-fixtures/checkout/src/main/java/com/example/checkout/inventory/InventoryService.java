package com.example.checkout.inventory;

import com.example.checkout.orders.Line;
import com.example.checkout.orders.Order;

public class InventoryService {
  private final StockLedger stock;

  public InventoryService(StockLedger stock) {
    this.stock = stock;
  }

  /** Reserves every line it can; returns how many lines had to be back-ordered. */
  public int reserve(Order order) {
    int shortLines = 0;
    for (Line line : order.lines()) {
      if (stock.onHand(line.sku()) >= line.quantity()) {
        stock.take(line.sku(), line.quantity());
      } else {
        line.markBackOrdered();
        shortLines++;
      }
    }
    return shortLines;
  }

  public void release(Order order) {
    for (Line line : order.lines()) {
      if (!line.backOrdered()) {
        stock.put(line.sku(), line.quantity());
      }
    }
  }
}
