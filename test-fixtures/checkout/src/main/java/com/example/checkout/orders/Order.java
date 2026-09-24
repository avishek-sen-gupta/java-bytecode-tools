package com.example.checkout.orders;

import com.example.checkout.pricing.DeliveryOption;
import java.util.List;

public class Order {
  private final String id;
  private final Customer customer;
  private final List<Line> lines;
  private final DeliveryOption deliveryOption;
  private final boolean acceptsBackOrder;
  private final boolean manualOverride;
  private String status = "NEW";
  private String paymentReference = "";

  public Order(
      String id,
      Customer customer,
      List<Line> lines,
      DeliveryOption deliveryOption,
      boolean acceptsBackOrder,
      boolean manualOverride) {
    this.id = id;
    this.customer = customer;
    this.lines = lines;
    this.deliveryOption = deliveryOption;
    this.acceptsBackOrder = acceptsBackOrder;
    this.manualOverride = manualOverride;
  }

  public String id() {
    return id;
  }

  public Customer customer() {
    return customer;
  }

  public List<Line> lines() {
    return lines;
  }

  public DeliveryOption deliveryOption() {
    return deliveryOption;
  }

  public boolean acceptsBackOrder() {
    return acceptsBackOrder;
  }

  public boolean hasManualOverride() {
    return manualOverride;
  }

  public long total() {
    return lines.stream().mapToLong(Line::price).sum();
  }

  public void markConfirmed() {
    status = "CONFIRMED";
  }

  public void recordPayment(String reference) {
    paymentReference = reference;
  }
}
