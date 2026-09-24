package com.example.checkout.notify;

import com.example.checkout.orders.Order;
import java.util.ArrayList;
import java.util.List;

public class Notifier {
  private final MailClient mail;
  private final List<String> sent = new ArrayList<>();

  public Notifier(MailClient mail) {
    this.mail = mail;
  }

  public void sendReceipt(Order order) {
    String body = "Thank you. Your order " + order.id() + " is confirmed.";
    try {
      mail.send(order.customer().email(), "Your order", body);
    } finally {
      sent.add(order.id());
    }
  }
}
