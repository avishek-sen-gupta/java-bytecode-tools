package com.example.pay;

@javax.ejb.Remote(com.example.api.PayService.class)
public class PayBean implements com.example.api.PayService {
  static final int VERSION = 2;

  public void pay() {}
}
