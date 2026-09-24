package com.example.checkout.orders;

public class Customer {
  private final String email;
  private final String tier;

  public Customer(String email, String tier) {
    this.email = email;
    this.tier = tier;
  }

  public String email() {
    return email;
  }

  public boolean isGold() {
    return "GOLD".equals(tier);
  }
}
