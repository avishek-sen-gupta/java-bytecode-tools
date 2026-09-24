package com.example.checkout.orders;

public class OrderService {
  private final OrderRepository repository;

  public OrderService(OrderRepository repository) {
    this.repository = repository;
  }

  public Order find(String id) {
    if (id == null || id.isBlank()) {
      return null;
    }
    return repository.load(id.trim());
  }

  public void confirm(Order order) {
    order.markConfirmed();
    repository.save(order);
  }
}
