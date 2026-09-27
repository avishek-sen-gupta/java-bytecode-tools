package org.mojo.tools.bytecode.el;

/**
 * A type the EL walk can ask for members, however it was obtained: by reflection, or by reading a
 * class file the JVM would refuse to link.
 */
public interface TypeModel {

  String name();

  /** The member bound by an EL property name, or {@link ResolvedMember#NONE}. */
  ResolvedMember member(String property);

  /**
   * False when part of this type's hierarchy could not be read. An absent member on an incomplete
   * type is unknown rather than missing, and the caller must not claim it does not exist.
   */
  boolean complete();
}
