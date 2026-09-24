package org.mojo.tools.sourcecfg.cfg;

import java.util.List;
import javax.lang.model.type.TypeMirror;
import javax.lang.model.util.Elements;
import javax.lang.model.util.Types;
import org.mojo.tools.sourcecfg.AttributedSources;
import org.mojo.tools.sourcecfg.SignatureNamer;

/** The exception types the CFG reasons about, and how they relate. */
public final class ExceptionTypes {
  private static final String RUNTIME_EXCEPTION = "java.lang.RuntimeException";
  private static final String ERROR = "java.lang.Error";
  private static final String ASSERTION_ERROR = "java.lang.AssertionError";

  private final Types types;
  private final Elements elements;
  private final SignatureNamer namer;

  public ExceptionTypes(AttributedSources sources, SignatureNamer namer) {
    this.types = sources.types();
    this.elements = sources.elements();
    this.namer = namer;
  }

  /** What any executed call may raise without declaring it. */
  List<TypeMirror> unchecked() {
    return List.of(type(RUNTIME_EXCEPTION), type(ERROR));
  }

  TypeMirror assertionError() {
    return type(ASSERTION_ERROR);
  }

  boolean isSubtype(TypeMirror sub, TypeMirror sup) {
    return types.isSubtype(types.erasure(sub), types.erasure(sup));
  }

  String name(TypeMirror type) {
    return namer.typeName(type);
  }

  private TypeMirror type(String name) {
    return elements.getTypeElement(name).asType();
  }
}
