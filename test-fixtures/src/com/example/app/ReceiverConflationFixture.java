package com.example.app;

/**
 * A passthrough argument travelling down a delegate chain, alongside a receiver built by an
 * unrelated lookup that carries a string constant of its own.
 *
 * <p>The shape that makes a backward slice of {@code pgm} report two candidate constants instead of
 * one. {@code "PGM001"} is the answer; {@code "ejb/example/service/RemoteHome"} belongs to the
 * receiver {@code remote}, several frames away, and has nothing to do with the traced argument. Both
 * arrive as CONST_PARAM edges, so nothing in the slice distinguishes them.
 *
 * <p>{@code load} must assign the call's result: the RETURN edge into an ASSIGN_INVOKE node is what
 * lets the backward walk re-descend into {@code getData}'s body and reach the receiver's chain.
 */
public class ReceiverConflationFixture {

  public String load(String input) {
    Delegate d = new Delegate();
    return d.getData("PGM001", input);
  }
}

class Delegate {

  String getData(String programName, String input) {
    Remote remote = getRemoteBean();
    return remote.fetch(programName, input);
  }

  Remote getRemoteBean() {
    return ServiceLocator.getInstance().create("ejb/example/service/RemoteHome");
  }
}

class Remote {

  String fetch(String programName, String input) {
    return dao(programName, input);
  }

  String dao(String pgm, String in) {
    return pgm + ":" + in;
  }
}

class ServiceLocator {

  private static final ServiceLocator INSTANCE = new ServiceLocator();

  static ServiceLocator getInstance() {
    return INSTANCE;
  }

  Remote create(String jndiName) {
    return jndiName.isEmpty() ? null : new Remote();
  }
}
