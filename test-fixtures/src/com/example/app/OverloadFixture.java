package com.example.app;

/**
 * Fixture for CHA entry-point seeding: {@code process(int)} and {@code process(String)} are
 * overloads of the SAME name, but each calls a DIFFERENT, DISJOINT chain of helpers. Seeding CHA
 * from one overload's exact signature must reach only that overload's chain, never the sibling's
 * -- if seeding ever matched by NAME instead of full signature, both chains would show up in a
 * graph rooted at either overload.
 */
public class OverloadFixture {

  public String process(int id) {
    return viaInt(id);
  }

  public String process(String name) {
    return viaString(name);
  }

  private String viaInt(int id) {
    return viaIntDeeper(id);
  }

  private String viaIntDeeper(int id) {
    return "int:" + id;
  }

  private String viaString(String name) {
    return viaStringDeeper(name);
  }

  private String viaStringDeeper(String name) {
    return "str:" + name;
  }
}
