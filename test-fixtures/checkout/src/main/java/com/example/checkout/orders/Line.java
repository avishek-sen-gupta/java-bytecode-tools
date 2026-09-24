package com.example.checkout.orders;

public class Line {
  private final String sku;
  private final int quantity;
  private final long price;
  private boolean backOrdered;

  public Line(String sku, int quantity, long price) {
    this.sku = sku;
    this.quantity = quantity;
    this.price = price;
  }

  public String sku() {
    return sku;
  }

  public int quantity() {
    return quantity;
  }

  public long price() {
    return price;
  }

  public boolean backOrdered() {
    return backOrdered;
  }

  public void markBackOrdered() {
    backOrdered = true;
  }
}
