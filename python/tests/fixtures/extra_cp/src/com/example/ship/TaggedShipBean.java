package com.example.ship;

@Meta(
    kind = java.lang.annotation.ElementType.TYPE,
    inner = @Inner(Object.class),
    names = {"a", "b"},
    n = 3,
    c = 'x')
@javax.ejb.Remote({com.example.api.ShipService.class})
public class TaggedShipBean implements com.example.api.ShipService {
  public void ship() {}
}
