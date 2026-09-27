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

  /**
   * Whether the class file was found AND parsed. Byte-presence is not enough: a truncated file, or
   * a major version ASM does not know, has bytes and answers nothing, and counting it as read would
   * leave the one number meant to expose a broken classpath sitting at zero.
   */
  public static boolean isReadable(String binaryName, ClassFileIndex index) {
    return new ClassFileType(binaryName, index).readable;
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
    String preferred = preferredCandidate(property);
    if (!preferred.isEmpty()) return resolve(preferred, noArgMethods.get(preferred));
    for (String supertype : supertypes) {
      // A platform supertype is not missing, but nor is it invisible: skipping it outright hid
      // every member a bean inherits from the JDK, while still reporting a fully searched
      // hierarchy -- which let NO_SUCH_MEMBER, the one fatal code, be claimed about a member that
      // plainly exists. The platform can load it, so reflection answers for it.
      Class<?> platform = platformClass(supertype);
      ResolvedMember found =
          platform != null
              ? ReflectedType.of(platform).member(property)
              : new ClassFileType(supertype, index).memberIn(property, seen);
      if (found.present()) return found;
    }
    return ResolvedMember.NONE;
  }

  private boolean everySupertypeReadable(Set<String> seen) {
    if (!seen.add(binaryName)) return true;
    for (String supertype : supertypes) {
      if (platformClass(supertype) != null) continue;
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
  private static Class<?> platformClass(String binaryName) {
    try {
      return Class.forName(binaryName, false, ClassLoader.getPlatformClassLoader());
    } catch (ClassNotFoundException | LinkageError e) {
      return null;
    }
  }

  private static final String BOOLEAN_DESCRIPTOR_RETURN = "()Z";

  /**
   * The same rule Introspector applies: a boolean's {@code isX} wins over {@code getX}, otherwise
   * {@code getX} does, and a bare method name is the last resort. Getting this order wrong names a
   * method the container never calls.
   */
  private String preferredCandidate(String property) {
    if (property.isEmpty()) return "";
    String capitalised = Character.toUpperCase(property.charAt(0)) + property.substring(1);
    String getter = "get" + capitalised;
    String booleanGetter = "is" + capitalised;
    MethodEntry asBoolean = noArgMethods.get(booleanGetter);
    if (asBoolean != null && asBoolean.descriptor().equals(BOOLEAN_DESCRIPTOR_RETURN)) {
      return booleanGetter;
    }
    if (noArgMethods.containsKey(getter)) return getter;
    if (asBoolean != null) return booleanGetter;
    return noArgMethods.containsKey(property) ? property : "";
  }

  private ResolvedMember resolve(String methodName, MethodEntry entry) {
    Type returnType = Type.getReturnType(entry.descriptor());
    boolean isVoid = returnType.getSort() == Type.VOID;
    boolean isArray = returnType.getSort() == Type.ARRAY;
    // An array's name must read as Class.getName() does -- [Lcom.example.Foo; -- or the two paths
    // emit two spellings of one type into a documented output field.
    String returnTypeName =
        isVoid
            ? VOID_RETURN
            : isArray ? returnType.getDescriptor().replace('/', '.') : returnType.getClassName();
    String elementTypeName =
        isArray
            ? returnType.getElementType().getClassName()
            : elementTypeOf(returnType, entry.signature());
    return new ResolvedMember(
        binaryName,
        methodName,
        returnTypeName,
        isVoid ? OpaqueType.UNKNOWN : ClassFileType.of(returnTypeName, index),
        elementTypeName,
        elementTypeName.isEmpty() ? OpaqueType.UNKNOWN : ClassFileType.of(elementTypeName, index));
  }

  /**
   * The element type of a generic return type, chosen by the RAW type exactly as the reflective
   * path chooses it. Only TOP-LEVEL arguments count: taking the last one at any depth made
   * List&lt;Map&lt;String,Foo&gt;&gt; report Foo, and the walk then emitted an edge to a method no
   * execution path reaches.
   */
  private static String elementTypeOf(Type rawReturnType, String signature) {
    if (signature == null) return "";
    Class<?> raw = platformClass(rawReturnType.getClassName());
    if (raw == null) return "";
    int wanted = GenericTypeResolver.elementArgumentIndex(raw);
    if (wanted < 0) return "";

    List<String> topLevel = new ArrayList<>();
    new SignatureReader(signature)
        .accept(
            new SignatureVisitor(ASM_API) {
              @Override
              public SignatureVisitor visitReturnType() {
                return new SignatureVisitor(ASM_API) {
                  @Override
                  public SignatureVisitor visitTypeArgument(char wildcard) {
                    // One collector per argument, and it does not descend: ASM's default visitor
                    // returns `this`, which is what flattened nested arguments into one list.
                    return new SignatureVisitor(ASM_API) {
                      private boolean taken = false;

                      @Override
                      public void visitClassType(String name) {
                        if (taken) return;
                        taken = true;
                        topLevel.add(name.replace('/', '.'));
                      }
                    };
                  }
                };
              }
            });
    return topLevel.size() > wanted ? topLevel.get(wanted) : "";
  }
}
