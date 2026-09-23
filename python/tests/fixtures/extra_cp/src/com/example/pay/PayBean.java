package com.example.pay;

@javax.ejb.Remote(com.example.api.PayService.class)
public class PayBean implements com.example.api.PayService {
  public void pay() {}
}
