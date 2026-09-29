package com.example.app;

/**
 * A field write whose receiver is built by an unrelated lookup carrying its own constant.
 *
 * <p>Slicing {@code pgm} must not report {@code "jndi/unrelated/HolderHome"}. This leak does not
 * travel through a CONST_PARAM edge, so making constants terminal does not remove it: the field read
 * genuinely depends on which object it read from, and only excluding base-only locals separates that
 * identity from the value.
 */
public class HeapReceiverFixture {

  public String run(String input) {
    write(input);
    return read();
  }

  void write(String input) {
    holder().pgm = input.trim();
  }

  String read() {
    return sink(holder().pgm);
  }

  String sink(String pgm) {
    return pgm + "!";
  }

  Holder holder() {
    return Registry.lookup("jndi/unrelated/HolderHome");
  }
}

class Holder {
  String pgm;
}

class Registry {
  static Holder lookup(String name) {
    return name.isEmpty() ? null : new Holder();
  }
}
