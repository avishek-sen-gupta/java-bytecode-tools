package com.example.web;

import com.example.api.AuditService;
import com.example.api.InvService;
import com.example.api.JkService;
import com.example.api.LegacyService;
import com.example.api.OrderService;
import com.example.api.PayService;
import com.example.api.ShipService;

public class Ctl {
  void go(
      OrderService o,
      PayService p,
      ShipService s,
      AuditService a,
      InvService i,
      JkService j,
      LegacyService l) {
    o.place();
    p.pay();
    s.ship();
    a.audit();
    i.count();
    j.run();
    l.old();
    com.example.plain.Dep.use();
    org.thirdparty.Lib.call();
  }
}
