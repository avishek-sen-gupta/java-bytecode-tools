package org.mojo.tools.bytecode.el;

import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.signature.SignatureReader;
import org.objectweb.asm.signature.SignatureVisitor;

/**
 * A type read from its class file rather than loaded.
 *
 * <p>A class file names its members as strings: a descriptor states a return type without anything
 * having to load it. That is what lets a bean whose supertype is absent still answer for the
 * members it declares itself.
 */
public final class ClassFileType implements TypeModel {

  private static final String VOID_RETURN = "void";
  private static final int ASM_API = Opcodes.ASM9;

  private record MethodEntry(String descriptor, String signature) {}

  private final String binaryName;
  private final ClassFileIndex index;
  private final Map<String, MethodEntry> noArgMethods = new LinkedHashMap<>();
  private final List<String> supertypes = new ArrayList<>();
  private final boolean readable;

  private ClassFileType(String binaryName, ClassFileIndex index) {
    this.binaryName = binaryName;
    this.index = index;
    this.readable = read();
  }

  public static TypeModel of(String binaryName, ClassFileIndex index) {
    return new ClassFileType(binaryName, index);
  }

  private boolean read() {
    byte[] bytes = index.bytesFor(binaryName);
    if (bytes.length == 0) return false;
    try {
      new ClassReader(bytes)
          .accept(
              new ClassVisitor(ASM_API) {
                @Override
                public void visit(
                    int version,
                    int access,
                    String name,
                    String signature,
                    String superName,
                    String[] interfaces) {
                  if (superName != null) supertypes.add(superName.replace('/', '.'));
                  for (String each : interfaces) supertypes.add(each.replace('/', '.'));
                }

                @Override
                public MethodVisitor visitMethod(
                    int access,
                    String name,
                    String descriptor,
                    String signature,
                    String[] exceptions) {
                  if (descriptor.startsWith("()") && (access & Opcodes.ACC_PUBLIC) != 0) {
                    noArgMethods.putIfAbsent(name, new MethodEntry(descriptor, signature));
                  }
                  return null;
                }
              },
              ClassReader.SKIP_CODE | ClassReader.SKIP_DEBUG | ClassReader.SKIP_FRAMES);
      return true;
    } catch (RuntimeException e) {
      // ASM refuses a major version it does not know. An unreadable class file is opaque, never an
      // error thrown out of the walk -- which is the failure this whole line of work removes.
      return false;
    }
  }

  @Override
  public String name() {
    return binaryName;
  }

  @Override
  public boolean complete() {
    return readable && everySupertypeReadable(new LinkedHashSet<>());
  }

  @Override
  public ResolvedMember member(String property) {
    return memberIn(property, new LinkedHashSet<>());
  }

  private ResolvedMember memberIn(String property, Set<String> seen) {
    if (!readable || !seen.add(binaryName)) return ResolvedMember.NONE;
    for (String candidate : candidateNames(property)) {
      MethodEntry entry = noArgMethods.get(candidate);
      if (entry != null) return resolve(candidate, entry);
    }
    for (String supertype : supertypes) {
      if (providedByThePlatform(supertype)) continue;
      ResolvedMember found = new ClassFileType(supertype, index).memberIn(property, seen);
      if (found.present()) return found;
    }
    return ResolvedMember.NONE;
  }

  private boolean everySupertypeReadable(Set<String> seen) {
    if (!seen.add(binaryName)) return true;
    for (String supertype : supertypes) {
      if (providedByThePlatform(supertype)) continue;
      ClassFileType parent = new ClassFileType(supertype, index);
      if (!parent.readable || !parent.everySupertypeReadable(seen)) return false;
    }
    return true;
  }

  /**
   * Every class extends java.lang.Object, which no application classpath holds. A supertype the
   * platform can load is not a missing one: treating it as missing would make every type
   * incomplete, and NO_SUCH_MEMBER could then never be claimed about anything.
   */
  private static boolean providedByThePlatform(String binaryName) {
    try {
      Class.forName(binaryName, false, ClassLoader.getPlatformClassLoader());
      return true;
    } catch (ClassNotFoundException | LinkageError e) {
      return false;
    }
  }

  /** The same get/is/bare-name rule the reflective path applies, so the two agree. */
  private static List<String> candidateNames(String property) {
    if (property.isEmpty()) return List.of();
    String capitalised = Character.toUpperCase(property.charAt(0)) + property.substring(1);
    return List.of("get" + capitalised, "is" + capitalised, property);
  }

  private ResolvedMember resolve(String methodName, MethodEntry entry) {
    Type returnType = Type.getReturnType(entry.descriptor());
    boolean isVoid = returnType.getSort() == Type.VOID;
    String returnTypeName = isVoid ? VOID_RETURN : returnType.getClassName();
    String elementTypeName = elementTypeOf(entry.signature());
    return new ResolvedMember(
        binaryName,
        methodName,
        returnTypeName,
        isVoid ? OpaqueType.UNKNOWN : ClassFileType.of(returnTypeName, index),
        elementTypeName,
        elementTypeName.isEmpty() ? OpaqueType.UNKNOWN : ClassFileType.of(elementTypeName, index));
  }

  /** The last type argument of a generic return type: List&lt;T&gt;'s T, Map&lt;K,V&gt;'s V. */
  private static String elementTypeOf(String signature) {
    if (signature == null) return "";
    List<String> arguments = new ArrayList<>();
    new SignatureReader(signature)
        .accept(
            new SignatureVisitor(ASM_API) {
              @Override
              public SignatureVisitor visitReturnType() {
                return new SignatureVisitor(ASM_API) {
                  @Override
                  public SignatureVisitor visitTypeArgument(char wildcard) {
                    return new SignatureVisitor(ASM_API) {
                      @Override
                      public void visitClassType(String name) {
                        arguments.add(name.replace('/', '.'));
                      }
                    };
                  }
                };
              }
            });
    return arguments.isEmpty() ? "" : arguments.get(arguments.size() - 1);
  }
}
