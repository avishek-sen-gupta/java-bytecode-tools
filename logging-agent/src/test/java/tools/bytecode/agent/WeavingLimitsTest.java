package tools.bytecode.agent;

import static org.junit.jupiter.api.Assertions.assertEquals;

import java.io.ByteArrayOutputStream;
import java.io.PrintStream;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import org.junit.jupiter.api.AfterEach;
import org.junit.jupiter.api.BeforeEach;
import org.junit.jupiter.api.Test;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;

/** Weaving of generated methods past the limits of the agent's old fixed encodings. */
class WeavingLimitsTest {

  private static final int LOCALS = 700;
  private static final int SUM_OF_SLOTS_500_TO_699 = 119_900;

  private PrintStream realErr;
  private ByteArrayOutputStream captured;

  @BeforeEach
  void setUp() {
    LoggingAgent.DEPTH.set(0);
    realErr = System.err;
    captured = new ByteArrayOutputStream();
    System.setErr(new PrintStream(captured, true, StandardCharsets.UTF_8));
  }

  @AfterEach
  void tearDown() {
    System.setErr(realErr);
    System.clearProperty("logging.agent.json");
    System.clearProperty("logging.agent.trace");
    LoggingAgent.DEPTH.set(0);
  }

  @Test
  void line_numbers_and_jump_targets_above_32767_are_recorded_exactly() throws Exception {
    System.setProperty("logging.agent.json", "true");
    System.setProperty("logging.agent.trace", "true");
    Class<?> generated = load("gen.LargeLines", largeLines(), Set.of(), new NoCallHook());

    generated.getMethod("pick", int.class).invoke(null, 0);

    assertEquals(
        List.of("trace l=40000", "branch l=40000 targetLine=40001", "trace l=40001"),
        events("trace", "branch").stream().map(WeavingLimitsTest::lineSummary).toList());
  }

  @Test
  void a_method_with_hundreds_of_locals_keeps_every_value_across_woven_call_probes()
      throws Exception {
    Class<?> generated =
        load("gen.ManyLocals", manyLocals(), Set.of("prepare"), new InterestedIn("sink"));

    assertEquals(SUM_OF_SLOTS_500_TO_699, generated.getMethod("run").invoke(null));
  }

  @Test
  void a_constructor_that_never_reaches_super_does_not_stop_the_class_being_woven()
      throws Exception {
    System.setProperty("logging.agent.json", "true");
    Class<?> generated = load("gen.NoSuper", noSuperConstructor(), Set.of(), new NoCallHook());

    generated.getMethod("answer").invoke(null);

    assertEquals(
        List.of("enter answer", "exit answer"),
        events("enter", "exit").stream()
            .map(e -> text(e, "t") + " " + text(e, "m"))
            .toList());
  }

  private static byte[] noSuperConstructor() {
    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES);
    cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "gen/NoSuper", null, "java/lang/Object", null);
    MethodVisitor init = cw.visitMethod(Opcodes.ACC_PUBLIC, "<init>", "()V", null, null);
    init.visitCode();
    init.visitTypeInsn(Opcodes.NEW, "java/lang/IllegalStateException");
    init.visitInsn(Opcodes.DUP);
    init.visitMethodInsn(
        Opcodes.INVOKESPECIAL, "java/lang/IllegalStateException", "<init>", "()V", false);
    init.visitInsn(Opcodes.ATHROW);
    init.visitMaxs(0, 0);
    init.visitEnd();
    MethodVisitor answer =
        cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "answer", "()I", null, null);
    answer.visitCode();
    answer.visitIntInsn(Opcodes.BIPUSH, 42);
    answer.visitInsn(Opcodes.IRETURN);
    answer.visitMaxs(0, 0);
    answer.visitEnd();
    cw.visitEnd();
    return cw.toByteArray();
  }

  /** Line 40000 is above the 32767 ceiling of SIPUSH. */
  private static byte[] largeLines() {
    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES);
    cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "gen/LargeLines", null, "java/lang/Object", null);
    cw.visitSource("LargeLines.java", null);
    MethodVisitor mv =
        cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "pick", "(I)I", null, null);
    mv.visitCode();
    Label start = new Label();
    Label zero = new Label();
    mv.visitLabel(start);
    mv.visitLineNumber(40_000, start);
    mv.visitVarInsn(Opcodes.ILOAD, 0);
    mv.visitJumpInsn(Opcodes.IFEQ, zero);
    mv.visitInsn(Opcodes.ICONST_1);
    mv.visitInsn(Opcodes.IRETURN);
    mv.visitLabel(zero);
    mv.visitLineNumber(40_001, zero);
    mv.visitInsn(Opcodes.ICONST_0);
    mv.visitInsn(Opcodes.IRETURN);
    mv.visitMaxs(0, 0);
    mv.visitEnd();
    cw.visitEnd();
    return cw.toByteArray();
  }

  /** 700 locals run past the old fixed scratch slots at 500 and 600. */
  private static byte[] manyLocals() {
    ClassWriter cw = new ClassWriter(ClassWriter.COMPUTE_FRAMES);
    cw.visit(Opcodes.V21, Opcodes.ACC_PUBLIC, "gen/ManyLocals", null, "java/lang/Object", null);
    emptyStatic(cw, "sink", "(IJ)V");
    emptyStatic(cw, "prepare", "(Ljava/lang/String;II)V");

    MethodVisitor mv =
        cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, "run", "()I", null, null);
    mv.visitCode();
    for (int slot = 0; slot < LOCALS; slot++) {
      mv.visitLdcInsn(slot);
      mv.visitVarInsn(Opcodes.ISTORE, slot);
    }
    mv.visitInsn(Opcodes.ICONST_1);
    mv.visitInsn(Opcodes.LCONST_1);
    mv.visitMethodInsn(Opcodes.INVOKESTATIC, "gen/ManyLocals", "sink", "(IJ)V", false);
    mv.visitLdcInsn("q");
    mv.visitInsn(Opcodes.ICONST_2);
    mv.visitInsn(Opcodes.ICONST_3);
    mv.visitMethodInsn(
        Opcodes.INVOKESTATIC, "gen/ManyLocals", "prepare", "(Ljava/lang/String;II)V", false);
    mv.visitInsn(Opcodes.ICONST_0);
    for (int slot = 500; slot < LOCALS; slot++) {
      mv.visitVarInsn(Opcodes.ILOAD, slot);
      mv.visitInsn(Opcodes.IADD);
    }
    mv.visitInsn(Opcodes.IRETURN);
    mv.visitMaxs(0, 0);
    mv.visitEnd();
    cw.visitEnd();
    return cw.toByteArray();
  }

  private static void emptyStatic(ClassWriter cw, String name, String desc) {
    MethodVisitor mv =
        cw.visitMethod(Opcodes.ACC_PUBLIC | Opcodes.ACC_STATIC, name, desc, null, null);
    mv.visitCode();
    mv.visitInsn(Opcodes.RETURN);
    mv.visitMaxs(0, 0);
    mv.visitEnd();
  }

  private record InterestedIn(String method) implements CallHookBinding {
    @Override
    public boolean interestedIn(String owner, String name, String descriptor) {
      return name.equals(method);
    }

    @Override
    public Map<String, String> onCall(
        String owner, String name, String descriptor, Object[] args) {
      return Map.of();
    }
  }

  private Class<?> load(String name, byte[] bytes, Set<String> methods, CallHookBinding hook)
      throws ClassNotFoundException {
    ClassLoader loader = getClass().getClassLoader();
    byte[] woven = LoggingAgent.instrument(loader, bytes, methods, hook);
    return new FixtureLoader(loader, name, woven).loadClass(name);
  }

  private List<String> events(String... types) {
    List<String> prefixes = Arrays.stream(types).map(t -> "[J] {\"t\":\"" + t + "\"").toList();
    String out = captured.toString(StandardCharsets.UTF_8);
    return Arrays.stream(out.split("\\R"))
        .filter(l -> prefixes.stream().anyMatch(l::startsWith))
        .map(l -> l.substring("[J] ".length()))
        .toList();
  }

  private static String lineSummary(String event) {
    String type = text(event, "t");
    String line = " l=" + number(event, "l");
    return type.equals("branch")
        ? type + line + " targetLine=" + number(event, "targetLine")
        : type + line;
  }

  private static String text(String event, String field) {
    Matcher m = Pattern.compile("\"" + field + "\":\"([^\"]*)\"").matcher(event);
    return m.find() ? m.group(1) : "";
  }

  private static String number(String event, String field) {
    Matcher m = Pattern.compile("\"" + field + "\":(-?\\d+)").matcher(event);
    return m.find() ? m.group(1) : "";
  }
}
