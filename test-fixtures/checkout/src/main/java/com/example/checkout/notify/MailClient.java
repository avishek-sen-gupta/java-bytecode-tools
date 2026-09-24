package com.example.checkout.notify;

/** The e-mail provider. Provided by an outside vendor; no implementation lives in this codebase. */
public interface MailClient {
  void send(String to, String subject, String body);
}
