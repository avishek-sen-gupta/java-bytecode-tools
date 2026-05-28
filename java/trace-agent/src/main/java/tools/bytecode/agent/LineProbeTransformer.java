package tools.bytecode.agent;

import java.lang.instrument.ClassFileTransformer;
import java.security.ProtectionDomain;
import java.util.Map;
import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

/**
 * ASM-based ClassFileTransformer. For each class in the whitelist, inserts a {@code
 * TraceCollector.record(classId, line)} call at every source-line boundary.
 */
public final class LineProbeTransformer implements ClassFileTransformer {

  private static final String COLLECTOR_INTERNAL = "tools/bytecode/agent/TraceCollector";
  private static final String RECORD_DESCRIPTOR = "(II)V";

  private final Map<String, Integer> internalNameToClassId;

  public LineProbeTransformer(Map<String, Integer> internalNameToClassId) {
    this.internalNameToClassId = internalNameToClassId;
  }

  @Override
  public byte[] transform(
      ClassLoader loader,
      String className,
      Class<?> classBeingRedefined,
      ProtectionDomain domain,
      byte[] classfileBuffer) {
    Integer classId = internalNameToClassId.get(className);
    if (classId == null) return null;

    ClassReader cr = new ClassReader(classfileBuffer);
    // COMPUTE_FRAMES recomputes stack map frames after probe insertion; COMPUTE_MAXS alone
    // leaves frames stale and causes VerifyError on Java 6+ class files.
    // Override getCommonSuperClass to avoid class-loading during frame computation.
    ClassWriter cw =
        new ClassWriter(cr, ClassWriter.COMPUTE_FRAMES) {
          @Override
          protected String getCommonSuperClass(String type1, String type2) {
            return "java/lang/Object";
          }
        };
    cr.accept(new ProbeClassVisitor(cw, classId), ClassReader.SKIP_FRAMES);
    return cw.toByteArray();
  }

  private static final class ProbeClassVisitor extends ClassVisitor {
    private final int classId;

    ProbeClassVisitor(ClassVisitor cv, int classId) {
      super(Opcodes.ASM9, cv);
      this.classId = classId;
    }

    @Override
    public MethodVisitor visitMethod(
        int access, String name, String descriptor, String signature, String[] exceptions) {
      MethodVisitor mv = super.visitMethod(access, name, descriptor, signature, exceptions);
      return new ProbeMethodVisitor(mv, classId);
    }
  }

  private static final class ProbeMethodVisitor extends MethodVisitor {
    private final int classId;

    ProbeMethodVisitor(MethodVisitor mv, int classId) {
      super(Opcodes.ASM9, mv);
      this.classId = classId;
    }

    @Override
    public void visitLineNumber(int line, Label start) {
      super.visitLineNumber(line, start);
      mv.visitLdcInsn(classId);
      mv.visitLdcInsn(line);
      mv.visitMethodInsn(
          Opcodes.INVOKESTATIC, COLLECTOR_INTERNAL, "record", RECORD_DESCRIPTOR, false);
    }
  }
}
