package tools.bytecode.agent;

import java.io.BufferedOutputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.PrintStream;
import java.lang.instrument.ClassFileTransformer;
import java.lang.instrument.Instrumentation;
import java.nio.charset.StandardCharsets;
import java.nio.file.Path;
import java.security.ProtectionDomain;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;

import org.objectweb.asm.ClassReader;
import org.objectweb.asm.ClassTooLargeException;
import org.objectweb.asm.MethodTooLargeException;
import org.objectweb.asm.ClassVisitor;
import org.objectweb.asm.ClassWriter;
import org.objectweb.asm.Label;
import org.objectweb.asm.MethodVisitor;
import org.objectweb.asm.Opcodes;
import org.objectweb.asm.Type;
import org.objectweb.asm.commons.AdviceAdapter;
import org.objectweb.asm.tree.AbstractInsnNode;
import org.objectweb.asm.tree.ClassNode;
import org.objectweb.asm.tree.JumpInsnNode;
import org.objectweb.asm.tree.LabelNode;
import org.objectweb.asm.tree.LineNumberNode;
import org.objectweb.asm.tree.LookupSwitchInsnNode;
import org.objectweb.asm.tree.MethodNode;
import org.objectweb.asm.tree.TableSwitchInsnNode;

/**
 * Java agent with four independent instrumentation modes:
 *
 * --- Mode 1: Call-site SQL logging (-Dlogging.agent.enabled=true) ---
 *
 * Instruments INVOKE* call sites within matching classes and logs the first
 * String argument of target methods. Works on mocks because it instruments
 * the caller, not the callee.
 *
 *   methods=prepareStatement,executeQuery
 *       Comma-separated method names whose single-String-arg call sites to log.
 *       Default: prepareStatement
 *
 * --- Mode 2: Line execution trace (-Dlogging.agent.trace=true) ---
 *
 * Inserts a log call at the start of every source line within matching classes.
 * Skipped line numbers reveal the branch not taken.
 *
 * Output format:
 *   [Trace] com.example.MyClass::myMethod:89 @D=1 T=1
 *
 * --- Mode 3: Branch decision trace (-Dlogging.agent.branch=true, implied by trace) ---
 *
 * Inserts a log call before every conditional jump, capturing runtime operand
 * values and computing TAKEN / NOT TAKEN. Switches (TABLESWITCH / LOOKUPSWITCH)
 * are not jump instructions and are handled separately: the runtime key is
 * captured and the selected arm resolved (-1 means the default label was taken).
 *
 * Output format:
 *   [Branch] com.example.MyClass::myMethod:111 IFEQ val=1 → NOT TAKEN @D=1 T=1
 *   [Branch] com.example.MyClass::myMethod:72 TABLESWITCH key=2 → ARM 1 @D=1 T=1
 *   [Branch] com.example.MyClass::myMethod:81 LOOKUPSWITCH key=22 → DEFAULT @D=1 T=1
 *
 * --- Mode 4: JSON output (-Dlogging.agent.json=true) ---
 *
 * Replaces Modes 2 & 3's human-readable text with newline-delimited JSON
 * objects, one per event. On stderr they are prefixed with "[J] " for easy
 * grep; see Mode 6 for why that prefix disappears when writing to a file.
 *
 * Add -Dlogging.agent.stack=true to include the Java call stack in every
 * JSON event (up to 12 frames).
 *
 * Trace event ("site" is a per-method probe ordinal in bytecode order, not a bytecode offset;
 * it tells apart several probes reporting one source line):
 *   [J] {"t":"trace","tid":1,"cls":"com.example.MyClass","m":"myMethod","l":89,"site":3,"depth":1,"stk":["..."]}
 *
 * Call event (emitted before every INVOKE* in an instrumented method; gated on trace mode, and
 * sharing the per-method "site" counter with trace events). The target triple is the call site's
 * *static* type, so it names the instruction rather than the method dispatched to; the callee's own
 * enter event carries the runtime class. Distinct from the Mode 1 "sql" event, which logs a String
 * argument of selected methods rather than a call identity:
 *   [J] {"t":"call","tid":1,"cls":"...","m":"...","l":88,"site":4,
 *        "targetOwner":"com/example/B","targetName":"record",
 *        "targetDesc":"(ILjava/lang/String;J)Ljava/lang/String;","depth":2}
 *   Human-readable: [Call] com.example.C::doWork:88 → com/example/B.record @D=2 T=1
 *
 * Branch event (single-int):
 *   [J] {"t":"branch","tid":1,"cls":"...","m":"...","l":111,"op":"IFEQ","val":1,"taken":false,"targetLine":118,"depth":1}
 *
 * Branch event (two-int comparison):
 *   [J] {"t":"branch","tid":1,"cls":"...","m":"...","l":58,"op":"IF_ICMPNE","lhs":10,"rhs":6,"taken":true,"targetLine":63,"depth":1}
 *
 * Branch event (null check):
 *   [J] {"t":"branch","tid":1,"cls":"...","m":"...","l":96,"op":"IFNONNULL","ref_null":false,"taken":true,"targetLine":104,"depth":1}
 *
 * Branch event (switch — "arm" is the index into the bytecode label array, -1 for default):
 *   [J] {"t":"branch","tid":1,"cls":"...","m":"...","l":72,"op":"TABLESWITCH","key":2,"arm":1,"targetLine":86,"depth":1}
 *   [J] {"t":"branch","tid":1,"cls":"...","m":"...","l":81,"op":"LOOKUPSWITCH","key":22,"arm":-1,"targetLine":95,"depth":1}
 *
 * "targetLine" is the source line control reaches when the jump is taken, or 0 when the target
 * carries no line information; for a switch it is the "default" label's line, the arms being
 * conveyed by "arm". It is a static property of the instruction — only "taken" varies between
 * executions — so no jump polarity has to be assumed downstream.
 *
 * "desc" is the JVM method descriptor of the enclosing method: it disambiguates overloads,
 * lambdas and synthetics that share a name.
 *
 * Class event (emitted once per instrumented class, at transform time — not woven into any method,
 * so it appears once however often the class is used; a class compiled without debug info has no
 * SourceFile attribute and produces none):
 *   [J] {"t":"class","tid":1,"cls":"com.example.MyClass","file":"MyClass.java"}
 *   Human-readable: [Class] com.example.MyClass MyClass.java T=1
 *
 * Thread event (emitted once per thread, before that thread's first event; the
 * only event without a source location, it names the thread that "tid" identifies):
 *   [J] {"t":"thread","tid":1,"name":"main"}
 *
 * Every JSON event carries "tid" right after "t": Thread.threadId(), unique for the JVM's lifetime
 * and never reused. Every text line ends " T=<tid>"; text mode has no thread line.
 *
 * Enter event:
 *   [J] {"t":"enter","tid":1,"cls":"com.example.MyClass","m":"myMethod","desc":"(I)Ljava/lang/String;","depth":1}
 *
 * Exit event:
 *   [J] {"t":"exit","tid":1,"cls":"com.example.MyClass","m":"myMethod","desc":"(I)Ljava/lang/String;","depth":1,"outcome":"return"}
 *   [J] {"t":"exit","tid":1,"cls":"com.example.MyClass","m":"myMethod","desc":"(I)Ljava/lang/String;","depth":1,"outcome":"throw","exc":"java.lang.IllegalStateException"}
 *   Every enter is matched by exactly one exit; an exception leaving the method produces the
 *   "throw" outcome.
 *
 * Throw event (emitted before every ATHROW — identifies the throw site; does not end the method,
 * the exit does):
 *   [J] {"t":"throw","tid":1,"cls":"com.example.MyClass","m":"myMethod","l":123,"desc":"(I)Ljava/lang/String;","depth":1}
 *   Human-readable: [Throw] com.example.MyClass::myMethod:123 @D=1 T=1
 *
 * SQL event:
 *   [J] {"t":"sql","tid":1,"method":"prepareStatement","sql":"SELECT ..."}
 *
 * --- Mode 6: File sink (-Dlogging.agent.output=<path>) ---
 *
 * Selects the destination; -Dlogging.agent.json still selects the format. The
 * two are orthogonal:
 *
 *   (neither)          → stderr, [Branch] ... text
 *   json               → stderr, [J] {"t":"branch","tid":1,...}
 *   output             → file,   [Branch] ... text
 *   output + json      → file,   {"t":"branch","tid":1,...}      ← valid NDJSON
 *
 * The "[J] " prefix is a property of the stderr sink, not of the event: stderr
 * is shared with the banner, instrumentation warnings and the traced app's own
 * output, so events need framing there to stay greppable. A file is the agent's
 * alone, so events are written bare and jq reads it with no grep/sed.
 *
 * Writes are buffered and flushed by a shutdown hook — a hard kill (SIGKILL,
 * Runtime.halt) loses the tail. An unopenable path throws and aborts the JVM;
 * there is deliberately no fallback to stderr.
 *
 * --- Mode 7: Call hook (-Dlogging.agent.hook=<fqcn>) ---
 *
 * Loads a user class from the system classpath and lets it observe selected call
 * sites. The class implements no interface and is resolved by method shape:
 *
 *   public boolean interestedIn(String owner, String name, String descriptor)
 *   public Map<String,String> onCall(String owner, String name, String descriptor, Object[] args)
 *
 * interestedIn runs once per INVOKE* instruction at transform time; onCall runs
 * only at the sites it accepted. args holds the resolved arguments, boxed, in
 * descriptor order — the receiver is excluded. An empty map emits nothing.
 *
 *   [J] {"t":"hook","tid":1,"cls":"...","m":"...","l":88,"depth":2,
 *        "target":"com/example/B.foo","h":{"rows":"3","sql":"SELECT ..."}}
 *   Human-readable: [Hook] com.example.C::doWork:88 target=com/example/B.foo rows=3 sql=SELECT ... T=1
 *
 * The hook class is loaded during premain and is therefore never itself
 * instrumented; the same applies to its transitive dependencies, so keep its
 * imports to the JDK.
 *
 * --- Required configuration ---
 *
 *   class_patterns=/path/to/patterns.json
 *       Path to the JSON config: class_patterns, opaque_call_patterns and
 *       method_patterns. REQUIRED — no default; premain throws without it.
 *       See docs/tools/logging-agent.md and logging-agent/example-patterns.json.
 *
 * --- Usage examples ---
 *
 *   # JSON trace + stack:
 *   java -javaagent:logging-agent.jar=class_patterns=patterns.json \
 *       -Dlogging.agent.json=true -Dlogging.agent.stack=true \
 *       -jar myapp.jar
 *
 *   # Human-readable combined trace:
 *   java -javaagent:logging-agent.jar=class_patterns=patterns.json \
 *       -Dlogging.agent.trace=true -Dlogging.agent.branch=true \
 *       -jar myapp.jar
 *
 * Add -Xbootclasspath/a:<the agent jar> when class_patterns matches a JDK
 * class: the woven probe calls back into this class, which the platform
 * classloader cannot see on the application classpath.
 */
public class LoggingAgent {

    // System property keys
    private static final String PROP_ENABLED     = "logging.agent.enabled";
    private static final String PROP_JSON        = "logging.agent.json";
    private static final String PROP_TRACE       = "logging.agent.trace";
    private static final String PROP_BRANCH      = "logging.agent.branch";
    private static final String PROP_STACK       = "logging.agent.stack";
    private static final String PROP_OUTPUT      = "logging.agent.output";
    private static final String PROP_JFR         = "logging.agent.jfr";
    private static final String PROP_JFR_OUTPUT  = "logging.agent.jfr.output";
    private static final String PROP_JFR_JSON    = "logging.agent.jfr.json.output";
    private static final String PROP_HOOK        = "logging.agent.hook";
    private static final String DEFAULT_JFR_FILE = "jfr-exceptions.jfr";
    private static final String DEFAULT_JFR_JSON = "jfr-throws.json";

    // JSON event type values
    private static final String T_ENTER  = "enter";
    private static final String T_EXIT   = "exit";
    private static final String T_THROW  = "throw";
    private static final String T_TRACE  = "trace";
    private static final String T_BRANCH = "branch";
    private static final String T_SQL    = "sql";
    private static final String T_HOOK   = "hook";
    private static final String T_CLASS  = "class";
    private static final String T_CALL   = "call";
    private static final String T_THREAD = "thread";

    // JSON field names
    private static final String F_CLS      = "cls";
    private static final String F_M        = "m";
    private static final String F_L        = "l";
    private static final String F_DEPTH    = "depth";
    private static final String F_OP       = "op";
    private static final String F_VAL      = "val";
    private static final String F_LHS      = "lhs";
    private static final String F_RHS      = "rhs";
    private static final String F_TAKEN    = "taken";
    private static final String F_REF_NULL = "ref_null";
    private static final String F_KEY      = "key";
    private static final String F_ARM      = "arm";
    private static final String F_METHOD   = "method";
    private static final String F_SQL      = "sql";
    private static final String F_STK      = "stk";
    private static final String F_SUBJECT  = "subject";
    private static final String F_DESC     = "desc";
    private static final String F_TARGET   = "target";
    private static final String F_H        = "h";
    private static final String F_FILE     = "file";
    private static final String F_SITE     = "site";
    private static final String F_TID      = "tid";
    private static final String F_NAME     = "name";
    private static final String F_OUTCOME  = "outcome";
    private static final String F_EXC      = "exc";
    private static final String OUTCOME_RETURN = "return";
    private static final String OUTCOME_THROW  = "throw";
    private static final String F_TARGET_OWNER = "targetOwner";
    private static final String F_TARGET_NAME  = "targetName";
    private static final String F_TARGET_DESC  = "targetDesc";
    private static final String F_TARGET_LINE  = "targetLine";

    /** Per-thread call depth counter: incremented on method entry, decremented on exit. */
    static final ThreadLocal<Integer> DEPTH = ThreadLocal.withInitial(() -> 0);

    /** Per-thread flag: whether this thread's "thread" event has been written. */
    static final ThreadLocal<Boolean> ANNOUNCED = ThreadLocal.withInitial(() -> false);

    private static long tid() {
        return Thread.currentThread().threadId();
    }

    /** One text-mode event line, tagged with the emitting thread. */
    private static void text(String line) {
        out().println(line + " T=" + tid());
    }

    /**
     * The active call hook. Replaced in premain when -Dlogging.agent.hook is set; otherwise inert.
     * Static because woven bytecode reaches it only through the static onCallHook dispatcher.
     */
    static volatile CallHookBinding HOOK = new NoCallHook();

    /** Cache: className → subject simple name (empty string if no @SubjectClass). */
    private static final Map<String, String> SUBJECT_CACHE = new ConcurrentHashMap<>();

    /** Cache: comma-joined lookupswitch key list → parsed keys. Parsed once per distinct switch. */
    private static final Map<String, int[]> SWITCH_KEYS = new ConcurrentHashMap<>();

    /**
     * Resolves the @SubjectClass annotation on a class by pure reflection.
     * No compile-time import of the annotation — works across module boundaries.
     * Returns the subject's simple class name, or "" if not annotated.
     */
    private static String resolveSubjectClass(String className) {
        return SUBJECT_CACHE.computeIfAbsent(className, cls -> {
            try {
                ClassLoader cl = Thread.currentThread().getContextClassLoader();
                Class<?> clazz = Class.forName(cls, false, cl != null ? cl : ClassLoader.getSystemClassLoader());
                for (java.lang.annotation.Annotation ann : clazz.getAnnotations()) {
                    if (ann.annotationType().getSimpleName().equals("SubjectClass")) {
                        java.lang.reflect.Method valueMethod =
                                ann.annotationType().getMethod("value");
                        Class<?> subject = (Class<?>) valueMethod.invoke(ann);
                        return subject.getSimpleName();
                    }
                }
            } catch (Exception ignored) {}
            return "";
        });
    }

    /** Re-entrancy guard: prevents recursive log calls (e.g. agent logging → instrumented write()). */
    private static final ThreadLocal<Boolean> IN_LOG = ThreadLocal.withInitial(() -> false);

    // -------------------------------------------------------------------------
    // Event sink
    //
    // Destination (-Dlogging.agent.output) is orthogonal to format
    // (-Dlogging.agent.json). The "[J] " prefix belongs to the stderr sink, not
    // to the event: stderr is shared with the startup banner, instrumentation
    // warnings and the traced application's own output, so events need framing
    // to stay greppable. A file is the agent's alone, so events are written bare
    // and the result is valid NDJSON.
    //
    // Diagnostics ([LoggingAgent] ...) always go to System.err directly and are
    // deliberately not routed through this sink.
    // -------------------------------------------------------------------------

    /** The file sink. Only meaningful while FILE_SINK is true; read it via out(). */
    private static volatile PrintStream SINK = System.err;

    /** True while a file sink is open, i.e. while JSON events are written unframed. */
    private static volatile boolean FILE_SINK = false;

    /**
     * The current event destination. System.err is resolved on every call, not captured once:
     * applications (and tests) replace it at runtime via System.setErr, and events must follow.
     */
    private static PrintStream out() {
        return FILE_SINK ? SINK : System.err;
    }

    /**
     * Redirects events to path. Buffered, so a hard kill (SIGKILL, Runtime.halt) loses the tail —
     * the line probe fires on every executed source line, and a syscall per line is too costly.
     * Deliberately undefended: an unopenable path throws out of premain and aborts the JVM.
     */
    static void openSink(Path path) throws IOException {
        SINK = new PrintStream(
                new BufferedOutputStream(new FileOutputStream(path.toFile())), false, StandardCharsets.UTF_8);
        FILE_SINK = true;
    }

    /** Flushes and closes any file sink, restoring stderr. Idempotent. */
    static void closeSink() {
        if (!FILE_SINK) return;
        PrintStream sink = SINK;
        FILE_SINK = false;
        SINK = System.err;
        sink.close();
    }

    /**
     * Decides whether a call site carries an invoke probe, and rejects a contradictory config.
     *
     * <p>An owner listed in BOTH class_patterns and opaque_call_patterns asks for two records of
     * one call: the callee's own enter, and a probe at the call site. That is a config mistake
     * rather than a preference -- opaque means "I cannot step into this" -- so it is fatal rather
     * than silently doubled.
     */
    static final class CallProbePolicy {
        private final TracePatterns patterns;

        CallProbePolicy(TracePatterns patterns) {
            this.patterns = patterns;
        }

        boolean probe(String owner) {
            if (!patterns.matchesOpaqueCall(owner)) {
                return false;
            }
            if (patterns.matchesClass(owner)) {
                abortOverlap(owner);
            }
            return true;
        }
    }

    /**
     * Aborts the JVM when an owner is claimed by both class_patterns and opaque_call_patterns.
     *
     * <p>Fatal for the same reason MethodTooLarge is: continuing would produce a trace that looks
     * complete and is not what was asked for. Note the signal is the call site's declared owner,
     * which is not always where the method lives -- a call to a method inherited from an
     * uninstrumented supertype looks instrumented here and is not. Exclude such an owner from
     * opaque_call_patterns explicitly if that is the case.
     */
    private static void abortOverlap(String owner) {
        String dotted = owner.replace('/', '.');
        System.err.println();
        System.err.println("[LoggingAgent] FATAL: " + dotted
                + " matches both class_patterns and opaque_call_patterns.");
        System.err.println("[LoggingAgent] An instrumented callee already reports its own enter, so "
                + "a call probe there records the same call twice.");
        System.err.println("[LoggingAgent] Remove " + dotted + " from one of the two lists. If the "
                + "call is to a method inherited from a class you are NOT");
        System.err.println("[LoggingAgent] instrumenting, narrow class_patterns so this owner no "
                + "longer matches it.");
        System.err.flush();
        Runtime.getRuntime().halt(1);
    }

    /**
     * Aborts the JVM when instrumentation pushes a method past the 64K bytecode limit.
     *
     * <p>Deliberately fatal. A transformer that throws is ignored by the JVM and the class loads
     * untransformed, so the run would continue and produce a trace with a silent hole in it --
     * every enter, line and branch of that class missing, with nothing in the output to say so.
     * A partial trace that looks complete is worse than no trace.
     *
     * <p>The fix is to narrow instrumentation: fewer classes in class_patterns, or an
     * opaque_call_patterns list so only calls worth recording carry a probe.
     */
    private static void abortTooLarge(String className, String method) {
        System.err.println();
        System.err.println("[LoggingAgent] FATAL: instrumenting " + className.replace('/', '.')
                + " pushed " + method + " past the 64K bytecode limit.");
        System.err.println("[LoggingAgent] Loading it untransformed would leave a silent hole in "
                + "the trace, so the JVM is being stopped instead.");
        System.err.println("[LoggingAgent] Note the -D flags gate OUTPUT, not weaving: line and "
                + "branch probes are woven either way, so turning");
        System.err.println("[LoggingAgent] trace off does not shrink the method. Two things do:");
        System.err.println("[LoggingAgent]   - opaque_call_patterns, so only calls you cannot step "
                + "into carry a probe (helps a call-heavy method)");
        System.err.println("[LoggingAgent]   - class_patterns, so this class is not instrumented at "
                + "all (the only option for a method that is simply very long)");
        Runtime.getRuntime().halt(1);
    }

    public static void premain(String agentArgs, Instrumentation inst) throws Exception {
        String classPatternsPath = null;

        if (agentArgs != null && !agentArgs.isEmpty()) {
            for (String kv : agentArgs.split(";")) {
                String[] parts = kv.split("=", 2);
                if (parts.length != 2) continue;
                if (parts[0].trim().equals("class_patterns")) {
                    classPatternsPath = parts[1].trim();
                }
            }
        }
        if (classPatternsPath == null || classPatternsPath.isEmpty()) {
            System.err.println("[LoggingAgent] ERROR: no class-patterns config provided — cannot instrument.");
            System.err.println("[LoggingAgent] Set via agent arg: -javaagent:logging-agent.jar=class_patterns=/path/to/patterns.json");
            throw new IllegalStateException("logging-agent: class-patterns config is required");
        }

        final TracePatterns tracePatterns = TracePatterns.fromJson(Path.of(classPatternsPath));
        final CallProbePolicy policy = new CallProbePolicy(tracePatterns);
        final Set<String> methods = new HashSet<>(tracePatterns.methods());

        System.err.println("[LoggingAgent] loaded — call-site methods: " + methods
                + " | class-patterns: " + classPatternsPath + " (" + tracePatterns.classPatternCount() + " pattern(s))");
        System.err.println("[LoggingAgent] -Dlogging.agent.enabled=true        → SQL logging");
        System.err.println("[LoggingAgent] -Dlogging.agent.trace=true           → line execution trace");
        System.err.println("[LoggingAgent] -Dlogging.agent.branch=true          → branch decision trace with runtime values (implied by trace)");
        System.err.println("[LoggingAgent] -Dlogging.agent.json=true            → JSON output (replaces text for trace+branch)");
        System.err.println("[LoggingAgent] -Dlogging.agent.stack=true           → include call stack in JSON events");
        System.err.println("[LoggingAgent] -Dlogging.agent.output=<path>        → write events to a file instead of stderr (NDJSON when combined with json)");
        System.err.println("[LoggingAgent] -Dlogging.agent.hook=<fqcn>          → user call hook (see docs/tools/logging-agent.md)");
        System.err.println("[LoggingAgent] -Dlogging.agent.jfr=true             → JFR exception recording (all throws including implicit NPEs)");
        System.err.println("[LoggingAgent]   -Dlogging.agent.jfr.output         → JFR binary output path (default: jfr-exceptions.jfr)");
        System.err.println("[LoggingAgent]   -Dlogging.agent.jfr.json.output    → JSON output path (default: jfr-throws.json)");

        // Event sink: redirect events off stderr when a path is configured.
        String outputPath = System.getProperty(PROP_OUTPUT, "");
        if (!outputPath.isEmpty()) {
            openSink(Path.of(outputPath));
            Runtime.getRuntime().addShutdownHook(new Thread(LoggingAgent::closeSink));
            System.err.println("[LoggingAgent] events → " + outputPath);
        }

        // Mode 5: JFR exception recording
        if (Boolean.getBoolean(PROP_JFR)) {
            Path jfrFile = Path.of(System.getProperty(PROP_JFR_OUTPUT, DEFAULT_JFR_FILE));
            Path jsonFile = Path.of(System.getProperty(PROP_JFR_JSON, DEFAULT_JFR_JSON));
            try {
                JfrExceptionRecorder.start(jfrFile, jsonFile, tracePatterns);
                Runtime.getRuntime().addShutdownHook(new Thread(() -> {
                    try {
                        JfrExceptionRecorder.stopAndWrite();
                        System.err.println("[LoggingAgent] JFR recording written to " + jsonFile);
                    } catch (Exception e) {
                        System.err.println("[LoggingAgent] JFR stopAndWrite failed: " + e.getMessage());
                    }
                }));
                System.err.println("[LoggingAgent] JFR recording started → " + jfrFile + " (JSON: " + jsonFile + ")");
            } catch (Exception e) {
                System.err.println("[LoggingAgent] JFR start failed: " + e.getMessage());
            }
        }

        String hookClass = System.getProperty(PROP_HOOK, "");
        final CallHookBinding hook = hookClass.isEmpty()
                ? new NoCallHook()
                : new ReflectiveCallHook(hookClass);
        if (!hookClass.isEmpty()) {
            HOOK = hook;
            System.err.println("[LoggingAgent] call hook → " + hookClass);
        }

        inst.addTransformer(new ClassFileTransformer() {
            @Override
            public byte[] transform(ClassLoader loader, String className,
                                    Class<?> classBeingRedefined,
                                    ProtectionDomain protectionDomain,
                                    byte[] classfileBuffer) {
                if (className == null) return null;
                if (!tracePatterns.matchesClass(className)) return null;
                if (className.startsWith("tools/bytecode/agent/")) return null;

                try {
                    return instrument(loader, classfileBuffer, methods, hook, policy::probe);
                } catch (MethodTooLargeException e) {
                    abortTooLarge(className, e.getMethodName() + e.getDescriptor());
                    return null;
                } catch (ClassTooLargeException e) {
                    abortTooLarge(className, "<the class as a whole>");
                    return null;
                } catch (ArrayIndexOutOfBoundsException e) {
                    // Bytecode too large or malformed; skip gracefully
                    System.err.println("[LoggingAgent] skipped " + className + " (bytecode too large)");
                    return null;
                } catch (ClassFormatError e) {
                    // ASM version mismatch or classloader issue; skip
                    System.err.println("[LoggingAgent] skipped " + className + " (classloader mismatch)");
                    return null;
                } catch (Throwable t) {
                    System.err.println("[LoggingAgent] failed to instrument " + className
                            + ": " + t.getClass().getSimpleName() + ": " + t.getMessage());
                    return null;
                }
            }
        });
    }

    /** Throws TypeNotPresentException when loader cannot resolve a merged type; caller skips. */
    static byte[] instrument(ClassLoader loader, byte[] classfileBuffer,
                             Set<String> methods, CallHookBinding hook) {
        return instrument(loader, classfileBuffer, methods, hook, owner -> true);
    }

    static byte[] instrument(ClassLoader loader, byte[] classfileBuffer,
                             Set<String> methods, CallHookBinding hook,
                             java.util.function.Predicate<String> opaque) {
        ClassReader cr = new ClassReader(classfileBuffer);
        ClassWriter cw = new FrameComputingClassWriter(loader);
        Map<String, List<Integer>> targets = jumpTargetLines(classfileBuffer);
        cr.accept(
                new LoggingClassVisitor(cw, methods, hook, targets, opaque),
                ClassReader.SKIP_FRAMES);
        return cw.toByteArray();
    }

    // -------------------------------------------------------------------------
    // Runtime log methods (called from instrumented bytecode)
    // -------------------------------------------------------------------------

    /** Mode 1: SQL call-site logging. */
    public static void logCallSite(String method, String arg, String location, int line) {
        guarded(() -> {
            int d = DEPTH.get();
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_SQL, location, line).str(F_METHOD, method).str(F_SQL, arg).num(F_DEPTH, d).stack().emit();
            } else if (Boolean.getBoolean(PROP_ENABLED)) {
                text("[SQL] " + location + ":" + line + " " + method + " \u2192 " + arg + " @D=" + d);
            }
        });
    }

    /**
     * Call-hook probe: woven at call sites the hook accepted at transform time. The args array holds
     * the resolved arguments only, boxed, in descriptor order — the receiver is excluded, so
     * args[i] is parameter i.
     *
     * <p>An exception thrown by the hook propagates into the traced application. A hook that
     * silently swallowed failures would let conclusions be drawn from a stream with unmarked holes.
     */
    public static void onCallHook(String owner, String name, String descriptor,
                                  Object[] args, String location, int line) {
        guarded(() -> {
            Map<String, String> fields = HOOK.onCall(owner, name, descriptor, args);
            if (fields.isEmpty()) return;
            String target = owner + "." + name;
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_HOOK, location, line)
                        .num(F_DEPTH, DEPTH.get())
                        .str(F_TARGET, target)
                        .obj(F_H, fields)
                        .emit();
            } else {
                text("[Hook] " + location + ":" + line + " target=" + target
                        + " " + flatten(fields));
            }
        });
    }

    /** Hook fields as "k=v k=v", keys sorted to match the JSON form. */
    private static String flatten(Map<String, String> fields) {
        return new java.util.TreeSet<>(fields.keySet()).stream()
                .map(k -> k + "=" + fields.get(k))
                .collect(java.util.stream.Collectors.joining(" "));
    }

    /**
     * Emitted once per instrumented class, at transform time rather than from woven bytecode —
     * the SourceFile attribute is a property of the class, not of any execution of it. Consumers
     * use this to locate the source without searching source roots for a matching file name.
     */
    public static void logClass(String cls, String file) {
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                new JsonEvent(T_CLASS).str(F_CLS, cls).str(F_FILE, file).emit();
            } else if (isTraceOrBranchEnabled()) {
                text("[Class] " + cls + " " + file);
            }
        });
    }

    /** Mode enter: emitted at method entry. Increments depth before logging. */
    public static void logEnter(String location, String desc) {
        int d = DEPTH.get() + 1;
        DEPTH.set(d);
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                int sep = location.indexOf("::");
                String cls = sep >= 0 ? location.substring(0, sep) : location;
                String mth = sep >= 0 ? location.substring(sep + 2) : "";
                JsonEvent ev = new JsonEvent(T_ENTER)
                        .str(F_CLS, cls)
                        .str(F_M, mth)
                        .str(F_DESC, desc)
                        .num(F_DEPTH, d);
                String subject = resolveSubjectClass(cls);
                if (!subject.isEmpty()) {
                    ev.str(F_SUBJECT, subject);
                }
                ev.emit();
            } else if (isTraceOrBranchEnabled()) {
                text("[Enter] " + location + " @D=" + d);
            }
        });
    }

    /** Emitted before every ATHROW: the throw site and its line. Depth is left to the exit. */
    public static void logThrow(String location, int line, String desc) {
        int d = DEPTH.get();
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_THROW, location, line).str(F_DESC, desc).num(F_DEPTH, d).stack().emit();
            } else if (isTraceOrBranchEnabled()) {
                text("[Throw] " + location + ":" + line + " @D=" + d);
            }
        });
    }

    /** Emitted before every *RETURN. Decrements depth after logging. */
    public static void logExit(String location, String desc) {
        int d = DEPTH.get();
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                exitEvent(location, desc, d).str(F_OUTCOME, OUTCOME_RETURN).emit();
            } else if (isTraceOrBranchEnabled()) {
                text("[Exit] " + location + " @D=" + d);
            }
        });
        DEPTH.set(Math.max(0, d - 1));
    }

    /** Emitted by the catch-all handler as an exception leaves an entered method; it then rethrows. */
    public static void logUnwind(Throwable thrown, String location, String desc) {
        int d = DEPTH.get();
        String exc = thrown.getClass().getName();
        guarded(() -> {
            if (Boolean.getBoolean(PROP_JSON)) {
                exitEvent(location, desc, d).str(F_OUTCOME, OUTCOME_THROW).str(F_EXC, exc).emit();
            } else if (isTraceOrBranchEnabled()) {
                text("[Exit] " + location + " threw " + exc + " @D=" + d);
            }
        });
        DEPTH.set(Math.max(0, d - 1));
    }

    private static JsonEvent exitEvent(String location, String desc, int d) {
        int sep = location.indexOf("::");
        return new JsonEvent(T_EXIT)
                .str(F_CLS, sep >= 0 ? location.substring(0, sep)  : location)
                .str(F_M,   sep >= 0 ? location.substring(sep + 2) : "")
                .str(F_DESC, desc)
                .num(F_DEPTH, d);
    }

    /** Mode 2: line execution trace. */
    public static void logLine(String location, int line, int site) {
        if (!isTraceEnabled()) return;
        guarded(() -> {
            int d = DEPTH.get();
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_TRACE, location, line)
                        .num(F_SITE, site)
                        .num(F_DEPTH, d).stack().emit();
            } else if (Boolean.getBoolean(PROP_TRACE)) {
                text("[Trace] " + location + ":" + line + " @D=" + d);
            }
        });
    }

    /**
     * Emitted before every INVOKE* in an instrumented method, naming the static call target.
     * Makes caller→callee linkage observed rather than reconstructed from "the last line seen
     * before the callee's enter" — an inference that cannot order the two calls in f(g(x)).
     *
     * <p>The target is the call site's static triple, so it identifies the *instruction*, not the
     * dispatched method. The callee's own enter event carries the runtime class.
     *
     * <p>Distinct from logCallSite (Mode 1), which logs a String argument of selected methods.
     */
    public static void logInvoke(String location, int line, int site, String targetOwner,
                                 String targetName, String targetDesc) {
        if (!isTraceEnabled()) return;
        guarded(() -> {
            int d = DEPTH.get();
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_CALL, location, line)
                        .num(F_SITE, site)
                        .str(F_TARGET_OWNER, targetOwner)
                        .str(F_TARGET_NAME, targetName)
                        .str(F_TARGET_DESC, targetDesc)
                        .num(F_DEPTH, d).emit();
            } else if (Boolean.getBoolean(PROP_TRACE)) {
                text("[Call] " + location + ":" + line + " → "
                        + targetOwner + "." + targetName + " @D=" + d);
            }
        });
    }

    /** Mode 3a: single-int conditional jump (IFEQ, IFNE, IFLT, IFGE, IFGT, IFLE). */
    public static void logBranch(int val, String location, int line, String opcode, int targetLine, int site) {
        if (!isBranchEnabled()) return;
        guarded(() -> {
            boolean taken = evalSingleInt(opcode, val);
            int d = DEPTH.get();
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_BRANCH, location, line).num(F_SITE, site).str(F_OP, opcode).num(F_VAL, val).bool(F_TAKEN, taken).num(F_TARGET_LINE, targetLine).num(F_DEPTH, d).stack().emit();
            } else if (isBranchEnabled()) {
                text("[Branch] " + location + ":" + line
                        + " " + opcode + " val=" + val + " \u2192 " + (taken ? "TAKEN" : "NOT TAKEN") + " @D=" + d);
            }
        });
    }

    /** Mode 3b: null-check jump (IFNULL, IFNONNULL). */
    public static void logNullBranch(Object ref, String location, int line, String opcode, int targetLine, int site) {
        if (!isBranchEnabled()) return;
        guarded(() -> {
            boolean isNull = ref == null;
            boolean taken  = opcode.equals("IFNULL") ? isNull : !isNull;
            int d = DEPTH.get();
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_BRANCH, location, line).num(F_SITE, site).str(F_OP, opcode).bool(F_REF_NULL, isNull).bool(F_TAKEN, taken).num(F_TARGET_LINE, targetLine).num(F_DEPTH, d).stack().emit();
            } else if (isBranchEnabled()) {
                text("[Branch] " + location + ":" + line
                        + " " + opcode + " ref=" + (isNull ? "null" : "non-null")
                        + " \u2192 " + (taken ? "TAKEN" : "NOT TAKEN") + " @D=" + d);
            }
        });
    }

    /** Mode 3d: reference comparison jump (IF_ACMPEQ, IF_ACMPNE). */
    public static void logRefCmpBranch(Object lhs, Object rhs, String location, int line, String opcode, int targetLine, int site) {
        if (!isBranchEnabled()) return;
        guarded(() -> {
            boolean taken = opcode.equals("IF_ACMPEQ") ? (lhs == rhs) : (lhs != rhs);
            int d = DEPTH.get();
            String lhsStr = refOperand(lhs);
            String rhsStr = refOperand(rhs);
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_BRANCH, location, line).num(F_SITE, site).str(F_OP, opcode).str("lhs_ref", lhsStr).str("rhs_ref", rhsStr).bool(F_TAKEN, taken).num(F_TARGET_LINE, targetLine).num(F_DEPTH, d).stack().emit();
            } else if (isBranchEnabled()) {
                text("[Branch] " + location + ":" + line
                        + " " + opcode + " lhs=" + lhsStr + " rhs=" + rhsStr
                        + " \u2192 " + (taken ? "TAKEN" : "NOT TAKEN") + " @D=" + d);
            }
        });
    }

    private static String refOperand(Object o) {
        if (o == null) return "null";
        String identity = o.getClass().getSimpleName() + "@" + System.identityHashCode(o);
        String value = valueWithoutApplicationCode(o);
        return value.isEmpty() ? identity : identity + "=" + value;
    }

    /** An application toString() can query, mutate or throw, so only JDK value types are rendered. */
    private static String valueWithoutApplicationCode(Object o) {
        if (o instanceof String s) return s.length() > 80 ? s.substring(0, 80) + "..." : s;
        if (o instanceof Number n && n.getClass().getName().startsWith("java.")) return n.toString();
        if (o instanceof Character || o instanceof Boolean) return o.toString();
        if (o instanceof Enum<?> e) return e.name();
        if (o instanceof Class<?> c) return c.getName();
        return "";
    }

    /** Mode 3c: two-int comparison jump (IF_ICMPEQ, IF_ICMPNE, etc.). */
    public static void logCmpBranch(int lhs, int rhs, String location, int line, String opcode, int targetLine, int site) {
        if (!isBranchEnabled()) return;
        guarded(() -> {
            boolean taken = evalCmp(opcode, lhs, rhs);
            int d = DEPTH.get();
            if (Boolean.getBoolean(PROP_JSON)) {
                jsonEvent(T_BRANCH, location, line).num(F_SITE, site).str(F_OP, opcode).num(F_LHS, lhs).num(F_RHS, rhs).bool(F_TAKEN, taken).num(F_TARGET_LINE, targetLine).num(F_DEPTH, d).stack().emit();
            } else if (isBranchEnabled()) {
                text("[Branch] " + location + ":" + line
                        + " " + opcode + " lhs=" + lhs + " rhs=" + rhs
                        + " \u2192 " + (taken ? "TAKEN" : "NOT TAKEN") + " @D=" + d);
            }
        });
    }

    /**
     * Mode 3e: tableswitch — contiguous case labels [min..max].
     * arm is the index into the switch's label array (key - min), or -1 when the default was taken.
     */
    public static void logTableSwitch(int key, String location, int line, int min, int max, int targetLine, int site) {
        if (!isBranchEnabled()) return;
        guarded(() -> {
            int arm = (key >= min && key <= max) ? key - min : -1;
            emitSwitch("TABLESWITCH", key, arm, location, line, targetLine, site);
        });
    }

    /**
     * Mode 3f: lookupswitch — sparse case labels, comma-joined at instrumentation time.
     * arm is the index of key within keyList, or -1 when the default was taken.
     */
    public static void logLookupSwitch(int key, String location, int line, String keyList, int targetLine, int site) {
        if (!isBranchEnabled()) return;
        guarded(() -> {
            int[] keys = SWITCH_KEYS.computeIfAbsent(keyList, LoggingAgent::parseKeys);
            emitSwitch("LOOKUPSWITCH", key, indexOf(keys, key), location, line, targetLine, site);
        });
    }

    /**
     * Index of key in keys, or -1. Kept as an allocation-free loop rather than a stream: this runs
     * on every execution of every instrumented switch, inside the traced program's own threads.
     */
    private static int indexOf(int[] keys, int key) {
        for (int i = 0; i < keys.length; i++) {
            if (keys[i] == key) return i;
        }
        return -1;
    }

    private static void emitSwitch(String opcode, int key, int arm, String location, int line, int targetLine, int site) {
        int d = DEPTH.get();
        if (Boolean.getBoolean(PROP_JSON)) {
            jsonEvent(T_BRANCH, location, line).num(F_SITE, site).str(F_OP, opcode).num(F_KEY, key).num(F_ARM, arm).num(F_TARGET_LINE, targetLine).num(F_DEPTH, d).stack().emit();
        } else if (isBranchEnabled()) {
            text("[Branch] " + location + ":" + line
                    + " " + opcode + " key=" + key
                    + " → " + (arm < 0 ? "DEFAULT" : "ARM " + arm) + " @D=" + d);
        }
    }

    /** Parses a comma-joined key list. Called once per distinct switch, behind SWITCH_KEYS. */
    private static int[] parseKeys(String keyList) {
        if (keyList.isEmpty()) return new int[0];
        return java.util.Arrays.stream(keyList.split(",")).mapToInt(Integer::parseInt).toArray();
    }

    // -------------------------------------------------------------------------
    // Helpers
    // -------------------------------------------------------------------------

    /** Start a JSON event pre-populated with cls/m/l fields split from "Cls::method". */
    private static JsonEvent jsonEvent(String type, String location, int line) {
        int sep = location.indexOf("::");
        String cls = sep >= 0 ? location.substring(0, sep)  : location;
        String mth = sep >= 0 ? location.substring(sep + 2) : "";
        return new JsonEvent(type).str(F_CLS, cls).str(F_M, mth).num(F_L, line);
    }

    private static void guarded(Runnable action) {
        if (IN_LOG.get()) return;
        IN_LOG.set(true);
        try { action.run(); }
        finally { IN_LOG.set(false); }
    }

    private static boolean isTraceEnabled()         { return Boolean.getBoolean(PROP_TRACE);  }

    /**
     * Branch outcomes are part of an execution trace, so trace mode turns them on.
     *
     * A construct whose arms share a source line -- `if (c) { f(); }` -- cannot be resolved from
     * line events alone, so requiring a second flag made an incomplete capture the default and left
     * consumers unable to tell "did not run" from "was not recorded". Nothing is implied in the
     * other direction, and a run with no flags stays silent.
     */
    private static boolean isBranchEnabled()        { return Boolean.getBoolean(PROP_BRANCH) || isTraceEnabled(); }
    private static boolean isTraceOrBranchEnabled() { return isTraceEnabled() || isBranchEnabled(); }

    private static boolean evalSingleInt(String opcode, int val) {
        switch (opcode) {
            case "IFEQ": return val == 0;
            case "IFNE": return val != 0;
            case "IFLT": return val <  0;
            case "IFGE": return val >= 0;
            case "IFGT": return val >  0;
            case "IFLE": return val <= 0;
            default:     return false;
        }
    }

    private static boolean evalCmp(String opcode, int lhs, int rhs) {
        switch (opcode) {
            case "IF_ICMPEQ": return lhs == rhs;
            case "IF_ICMPNE": return lhs != rhs;
            case "IF_ICMPLT": return lhs <  rhs;
            case "IF_ICMPGE": return lhs >= rhs;
            case "IF_ICMPGT": return lhs >  rhs;
            case "IF_ICMPLE": return lhs <= rhs;
            default:          return false;
        }
    }

    /**
     * Fluent JSON event builder — no external dependencies.
     * Usage: new JsonEvent("enter").str("cls", cls).str("m", m).num("depth", d).emit()
     */
    static final class JsonEvent {
        private final StringBuilder sb;

        JsonEvent(String type) {
            sb = new StringBuilder("{\"t\":").append(jsonStr(type))
                    .append(",").append(jsonStr(F_TID)).append(":").append(tid());
        }

        JsonEvent str(String key, String value) {
            return field(key, jsonStr(value));
        }

        JsonEvent num(String key, int value) {
            return field(key, Integer.toString(value));
        }

        JsonEvent bool(String key, boolean value) {
            return field(key, Boolean.toString(value));
        }

        /** A nested object of hook-supplied fields, keys sorted so output is deterministic. */
        JsonEvent obj(String key, Map<String, String> fields) {
            sb.append(",").append(jsonStr(key)).append(":{");
            String separator = "";
            for (String k : new java.util.TreeSet<>(fields.keySet())) {
                sb.append(separator).append(jsonStr(k)).append(":").append(jsonStr(fields.get(k)));
                separator = ",";
            }
            sb.append("}");
            return this;
        }

        /** Appends a "stk":[...] field if -Dlogging.agent.stack=true. */
        JsonEvent stack() {
            if (!Boolean.getBoolean(PROP_STACK)) return this;
            sb.append(",").append(jsonStr(F_STK)).append(":[");
            StackTraceElement[] raw = Thread.currentThread().getStackTrace();
            int count = 0;
            boolean pastAgent = false;
            for (StackTraceElement el : raw) {
                String cls = el.getClassName();
                if (!pastAgent) {
                    if (cls.equals("java.lang.Thread")) continue;
                    if (cls.startsWith("tools.bytecode.agent.")) continue;
                    pastAgent = true;
                }
                if (count > 0) sb.append(",");
                sb.append(jsonStr(cls + "." + el.getMethodName()
                        + "(" + el.getFileName() + ":" + el.getLineNumber() + ")"));
                if (++count >= 12) break;
            }
            sb.append("]");
            return this;
        }

        /** Bare NDJSON to a file sink; "[J] "-framed on the shared stderr stream. */
        void emit() {
            announceThread();
            write(sb + "}");
        }

        /** The first event a thread emits is preceded by its "thread" event, written from that thread. */
        private static void announceThread() {
            if (ANNOUNCED.get()) return;
            ANNOUNCED.set(true);
            write(new JsonEvent(T_THREAD).str(F_NAME, Thread.currentThread().getName()).sb + "}");
        }

        private static void write(String json) {
            out().println(FILE_SINK ? json : "[J] " + json);
        }

        private JsonEvent field(String key, String rawValue) {
            sb.append(",").append(jsonStr(key)).append(":").append(rawValue);
            return this;
        }
    }

    /** Minimal JSON string escaping (no external dependencies). */
    static String jsonStr(String s) {
        if (s == null) return "null";
        StringBuilder sb = new StringBuilder("\"");
        for (int i = 0; i < s.length(); i++) {
            char c = s.charAt(i);
            if      (c == '"')  sb.append("\\\"");
            else if (c == '\\') sb.append("\\\\");
            else if (c == '\n') sb.append("\\n");
            else if (c == '\r') sb.append("\\r");
            else if (c == '\t') sb.append("\\t");
            else if (c < 0x20) sb.append(String.format("\\u%04x", (int) c));
            else sb.append(c);
        }
        sb.append('"');
        return sb.toString();
    }

    // -------------------------------------------------------------------------
    // ASM instrumentation
    // -------------------------------------------------------------------------

    /**
     * Source line each jump reaches when taken, per method, in instruction order.
     *
     * <p>A jump's target label is a forward reference during a streaming visit, so its line is not
     * yet known when the probe is woven. This reads the same class bytes through ASM's tree API
     * first; the weaving pass then visits jumps in identical order, so an index into this list
     * identifies each one.
     *
     * <p>GOTO and JSR are JumpInsnNodes too and are counted here even though they get no probe:
     * the weaving pass advances its index for every jump instruction, so both sequences match.
     */
    static Map<String, List<Integer>> jumpTargetLines(byte[] classfileBuffer) {
        ClassNode node = new ClassNode();
        new ClassReader(classfileBuffer).accept(node, ClassReader.SKIP_FRAMES);
        Map<String, List<Integer>> byMethod = new HashMap<>();
        for (MethodNode m : node.methods) {
            List<Integer> targets = new ArrayList<>();
            for (AbstractInsnNode insn : m.instructions) {
                if (insn instanceof JumpInsnNode jump) {
                    targets.add(lineOf(jump.label));
                } else if (insn instanceof TableSwitchInsnNode table) {
                    targets.add(lineOf(table.dflt));
                } else if (insn instanceof LookupSwitchInsnNode lookup) {
                    targets.add(lineOf(lookup.dflt));
                }
            }
            byMethod.put(m.name + m.desc, targets);
        }
        return byMethod;
    }

    /**
     * The source line a label belongs to; 0 when the method carries no line information.
     *
     * A LineNumberNode follows the LabelNode it annotates, so a target that opens a line is found
     * by looking forward -- but only as far as the first real instruction. Past that, the target
     * sits inside a range that an earlier entry opened, and the answer lies backwards.
     *
     * Getting this wrong is not obviously wrong: `if (s == null || !s.startsWith("<")) return "";`
     * puts its first jump on the `return`, mid-range, and a forward-only search named the
     * following line -- a real line of the same method, and so a plausible wrong answer.
     */
    private static int lineOf(LabelNode label) {
        for (AbstractInsnNode insn = label; insn != null; insn = insn.getNext()) {
            if (insn instanceof LineNumberNode line) {
                return line.line;
            }
            if (insn.getOpcode() >= 0) {
                break;
            }
        }
        for (AbstractInsnNode insn = label; insn != null; insn = insn.getPrevious()) {
            if (insn instanceof LineNumberNode line) {
                return line.line;
            }
        }
        return 0;
    }

    static class LoggingClassVisitor extends ClassVisitor {
        private final Set<String> targetMethods;
        private final CallHookBinding hook;
        private final Map<String, List<Integer>> jumpTargets;
        private String className;

        private final java.util.function.Predicate<String> opaque;

        LoggingClassVisitor(ClassWriter cw, Set<String> targetMethods, CallHookBinding hook,
                            Map<String, List<Integer>> jumpTargets) {
            this(cw, targetMethods, hook, jumpTargets, owner -> true);
        }

        LoggingClassVisitor(ClassWriter cw, Set<String> targetMethods, CallHookBinding hook,
                            Map<String, List<Integer>> jumpTargets,
                            java.util.function.Predicate<String> opaque) {
            super(Opcodes.ASM9, cw);
            this.targetMethods = targetMethods;
            this.hook = hook;
            this.jumpTargets = jumpTargets;
            this.opaque = opaque;
        }

        @Override
        public void visit(int version, int access, String name, String signature,
                          String superName, String[] interfaces) {
            this.className = name.replace('/', '.');
            super.visit(version, access, name, signature, superName, interfaces);
        }

        @Override
        public void visitSource(String source, String debug) {
            if (source != null && !source.isEmpty()) {
                logClass(className, source);
            }
            super.visitSource(source, debug);
        }

        @Override
        public MethodVisitor visitMethod(int access, String name, String descriptor,
                                         String signature, String[] exceptions) {
            MethodVisitor mv = super.visitMethod(access, name, descriptor, signature, exceptions);
            if (mv == null) return null;
            // Skip enter/exit instrumentation for synthetic/bridge methods and static initializers.
            boolean doEnterExit = !name.equals("<clinit>")
                    && (access & (Opcodes.ACC_SYNTHETIC | Opcodes.ACC_BRIDGE)) == 0;
            return new LoggingMethodVisitor(
                    mv, access, targetMethods, className, name, descriptor, doEnterExit, hook,
                    jumpTargets.getOrDefault(name + descriptor, List.of()), opaque);
        }
    }

    static class LoggingMethodVisitor extends AdviceAdapter {
        private static final String AGENT_CLASS            = "tools/bytecode/agent/LoggingAgent";
        private static final String LOG_CALL_DESC          = "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;I)V";
        private static final String LOG_LINE_DESC          = "(Ljava/lang/String;II)V";
        private static final String LOG_INVOKE_DESC =
                "(Ljava/lang/String;IILjava/lang/String;Ljava/lang/String;Ljava/lang/String;)V";
        private static final String LOG_BRANCH_DESC        = "(ILjava/lang/String;ILjava/lang/String;II)V";
        private static final String LOG_NULL_BRANCH_DESC   = "(Ljava/lang/Object;Ljava/lang/String;ILjava/lang/String;II)V";
        private static final String LOG_CMP_BRANCH_DESC    = "(IILjava/lang/String;ILjava/lang/String;II)V";
        private static final String LOG_REF_CMP_BRANCH_DESC = "(Ljava/lang/Object;Ljava/lang/Object;Ljava/lang/String;ILjava/lang/String;II)V";
        private static final String LOG_ENTER_EXIT_DESC    = "(Ljava/lang/String;Ljava/lang/String;)V";
        private static final String LOG_UNWIND_DESC        = "(Ljava/lang/Throwable;Ljava/lang/String;Ljava/lang/String;)V";
        private static final String LOG_THROW_DESC         = "(Ljava/lang/String;ILjava/lang/String;)V";
        private static final String LOG_TABLE_SWITCH_DESC  = "(ILjava/lang/String;IIIII)V";
        // logLookupSwitch(int key, String location, int line, String keyList) — same shape as logBranch.
        private static final String LOG_LOOKUP_SWITCH_DESC  = LOG_BRANCH_DESC;
        private static final String HOOK_CALL_DESC =
                "(Ljava/lang/String;Ljava/lang/String;Ljava/lang/String;[Ljava/lang/Object;Ljava/lang/String;I)V";

        private final Set<String> targetMethods;
        private final String locationLabel;
        private final boolean doEnterExit;
        private final CallHookBinding hook;
        private final Label bodyStart = new Label();
        private boolean enterWoven = false;
        private int currentLine = 0;

        /**
         * Per-method probe ordinal. Distinguishes several probes reporting the same source line —
         * a short-circuit condition emits one per operand. Bytecode order, not source order: javac
         * emits a for-loop's condition after its body.
         */
        private int nextSite = 0;

        /** Target lines of this method's jumps, in the order the analysis pass walked them. */
        private final List<Integer> jumpTargets;

        private int nextJump = 0;

        private final java.util.function.Predicate<String> opaque;

        LoggingMethodVisitor(MethodVisitor mv, int access, Set<String> targetMethods,
                             String className, String methodName, String methodDesc,
                             boolean doEnterExit, CallHookBinding hook,
                             List<Integer> jumpTargets,
                             java.util.function.Predicate<String> opaque) {
            super(Opcodes.ASM9, mv, access, methodName, methodDesc);
            this.targetMethods = targetMethods;
            this.locationLabel = className + "::" + methodName;
            this.doEnterExit   = doEnterExit;
            this.hook          = hook;
            this.jumpTargets   = jumpTargets;
            this.opaque        = opaque;
        }

        /**
         * Target line of the jump currently being visited; 0 when none was captured.
         *
         * <p>Must be called exactly once per jump instruction, probed or not — GOTO and JSR are
         * counted by the analysis pass, so skipping them here would slide every later index onto a
         * different instruction.
         */
        private int takeJumpTarget() {
            return nextJump < jumpTargets.size() ? jumpTargets.get(nextJump++) : 0;
        }

        /** Runs at method top, or after super(...)/this(...) in a constructor, where the catch-all range starts. */
        @Override
        protected void onMethodEnter() {
            if (!doEnterExit) return;
            mv.visitLdcInsn(locationLabel);
            mv.visitLdcInsn(methodDesc);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logEnter",
                    LOG_ENTER_EXIT_DESC, false);
            mv.visitLabel(bodyStart);
            enterWoven = true;
        }

        /** Appended after the method's own handlers, so it sees only what the method does not catch. */
        @Override
        public void visitMaxs(int maxStack, int maxLocals) {
            if (enterWoven) {
                Label handler = new Label();
                mv.visitTryCatchBlock(bodyStart, handler, handler, null);
                mv.visitLabel(handler);
                mv.visitInsn(Opcodes.DUP);
                mv.visitLdcInsn(locationLabel);
                mv.visitLdcInsn(methodDesc);
                mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logUnwind",
                        LOG_UNWIND_DESC, false);
                mv.visitInsn(Opcodes.ATHROW);
            }
            super.visitMaxs(maxStack, maxLocals);
        }

        /** Emit logExit before every RETURN opcode; logThrow (with line) before ATHROW. */
        @Override
        public void visitInsn(int opcode) {
            if (doEnterExit) {
                switch (opcode) {
                    case Opcodes.RETURN:
                    case Opcodes.IRETURN:
                    case Opcodes.LRETURN:
                    case Opcodes.FRETURN:
                    case Opcodes.DRETURN:
                    case Opcodes.ARETURN:
                        mv.visitLdcInsn(locationLabel);
                        mv.visitLdcInsn(methodDesc);
                        mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logExit",
                                LOG_ENTER_EXIT_DESC, false);
                        break;
                    case Opcodes.ATHROW:
                        mv.visitLdcInsn(locationLabel);
                        push(currentLine);
                        mv.visitLdcInsn(methodDesc);
                        mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logThrow",
                                LOG_THROW_DESC, false);
                        break;
                    default:
                        break;
                }
            }
            super.visitInsn(opcode);
        }

        @Override
        public void visitLineNumber(int line, Label start) {
            currentLine = line;
            mv.visitLdcInsn(locationLabel);
            push(line);
            push(nextSite++);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logLine", LOG_LINE_DESC, false);
            super.visitLineNumber(line, start);
        }

        @Override
        public void visitJumpInsn(int opcode, Label label) {
            int targetLine = takeJumpTarget();
            int site = nextSite++;
            switch (opcode) {
                case Opcodes.IFEQ: case Opcodes.IFNE:
                case Opcodes.IFLT: case Opcodes.IFGE:
                case Opcodes.IFGT: case Opcodes.IFLE:
                    mv.visitInsn(Opcodes.DUP);
                    mv.visitLdcInsn(locationLabel);
                    push(currentLine);
                    mv.visitLdcInsn(opcodeName(opcode));
                    push(targetLine);
                    push(site);
                    mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logBranch",
                            LOG_BRANCH_DESC, false);
                    break;

                case Opcodes.IFNULL: case Opcodes.IFNONNULL:
                    mv.visitInsn(Opcodes.DUP);
                    mv.visitLdcInsn(locationLabel);
                    push(currentLine);
                    mv.visitLdcInsn(opcodeName(opcode));
                    push(targetLine);
                    push(site);
                    mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logNullBranch",
                            LOG_NULL_BRANCH_DESC, false);
                    break;

                case Opcodes.IF_ICMPEQ: case Opcodes.IF_ICMPNE:
                case Opcodes.IF_ICMPLT: case Opcodes.IF_ICMPGE:
                case Opcodes.IF_ICMPGT: case Opcodes.IF_ICMPLE:
                    mv.visitInsn(Opcodes.DUP2);
                    mv.visitLdcInsn(locationLabel);
                    push(currentLine);
                    mv.visitLdcInsn(opcodeName(opcode));
                    push(targetLine);
                    push(site);
                    mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logCmpBranch",
                            LOG_CMP_BRANCH_DESC, false);
                    break;

                case Opcodes.IF_ACMPEQ: case Opcodes.IF_ACMPNE:
                    mv.visitInsn(Opcodes.DUP2);
                    mv.visitLdcInsn(locationLabel);
                    push(currentLine);
                    mv.visitLdcInsn(opcodeName(opcode));
                    push(targetLine);
                    push(site);
                    mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logRefCmpBranch",
                            LOG_REF_CMP_BRANCH_DESC, false);
                    break;

                default:
                    break;
            }
            super.visitJumpInsn(opcode, label);
        }

        /**
         * TABLESWITCH is not a jump instruction, so it never reaches visitJumpInsn.
         * DUPs the switch key and passes the arm bounds so the probe can resolve which arm ran.
         */
        @Override
        public void visitTableSwitchInsn(int min, int max, Label dflt, Label... labels) {
            mv.visitInsn(Opcodes.DUP);
            mv.visitLdcInsn(locationLabel);
            push(currentLine);
            push(min);
            push(max);
            push(takeJumpTarget());
            push(nextSite++);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logTableSwitch",
                    LOG_TABLE_SWITCH_DESC, false);
            super.visitTableSwitchInsn(min, max, dflt, labels);
        }

        /** As above, but the arms are sparse: the key list travels as one comma-joined constant. */
        @Override
        public void visitLookupSwitchInsn(Label dflt, int[] keys, Label[] labels) {
            mv.visitInsn(Opcodes.DUP);
            mv.visitLdcInsn(locationLabel);
            push(currentLine);
            mv.visitLdcInsn(joinKeys(keys));
            push(takeJumpTarget());
            push(nextSite++);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logLookupSwitch",
                    LOG_LOOKUP_SWITCH_DESC, false);
            super.visitLookupSwitchInsn(dflt, keys, labels);
        }

        /** Runs at instrumentation time only, so a stream is fine here. */
        private static String joinKeys(int[] keys) {
            return java.util.Arrays.stream(keys)
                    .mapToObj(Integer::toString)
                    .collect(java.util.stream.Collectors.joining(","));
        }

        @Override
        public void visitMethodInsn(int opcode, String owner, String name,
                                     String descriptor, boolean isInterface) {
            if (hook.interestedIn(owner, name, descriptor)) {
                weaveHookCapture(owner, name, descriptor);
            }
            // Only calls the run cannot step into are worth a probe: an instrumented callee
            // reports its own enter. Skipping the rest is what keeps a call-heavy method under
            // the 64K bytecode limit.
            if (opaque.test(owner)) {
                mv.visitLdcInsn(locationLabel);
                push(currentLine);
                push(nextSite++);
                mv.visitLdcInsn(owner);
                mv.visitLdcInsn(name);
                mv.visitLdcInsn(descriptor);
                mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logInvoke",
                        LOG_INVOKE_DESC, false);
            }
            if (targetMethods.contains(name) && descriptor.startsWith("(Ljava/lang/String;")) {
                if (descriptor.startsWith("(Ljava/lang/String;)")) {
                    mv.visitInsn(Opcodes.DUP);
                    mv.visitLdcInsn(name);
                    mv.visitInsn(Opcodes.SWAP);
                    mv.visitLdcInsn(locationLabel);
                    push(currentLine);
                    mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logCallSite",
                            LOG_CALL_DESC, false);
                } else {
                    Type[] argTypes = Type.getArgumentTypes(descriptor);
                    int[] extras = new int[argTypes.length];
                    for (int i = argTypes.length - 1; i >= 1; i--) {
                        extras[i] = newLocal(argTypes[i]);
                        storeLocal(extras[i]);
                    }
                    mv.visitInsn(Opcodes.DUP);
                    mv.visitLdcInsn(name);
                    mv.visitInsn(Opcodes.SWAP);
                    mv.visitLdcInsn(locationLabel);
                    push(currentLine);
                    mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "logCallSite",
                            LOG_CALL_DESC, false);
                    for (int i = 1; i < argTypes.length; i++) {
                        loadLocal(extras[i]);
                    }
                }
            }
            super.visitMethodInsn(opcode, owner, name, descriptor, isInterface);
        }

        /**
         * Captures the call's arguments without disturbing the call itself: the args are popped into
         * scratch locals, boxed into an Object[], handed to the probe, then reloaded in order so the
         * operand stack is exactly as it was. The receiver sits below the args and is never touched.
         */
        private void weaveHookCapture(String owner, String name, String descriptor) {
            Type[] argTypes = Type.getArgumentTypes(descriptor);
            int[] slots = new int[argTypes.length];

            for (int i = argTypes.length - 1; i >= 0; i--) {
                slots[i] = newLocal(argTypes[i]);
                storeLocal(slots[i]);
            }

            mv.visitLdcInsn(owner);
            mv.visitLdcInsn(name);
            mv.visitLdcInsn(descriptor);
            push(argTypes.length);
            mv.visitTypeInsn(Opcodes.ANEWARRAY, "java/lang/Object");
            for (int i = 0; i < argTypes.length; i++) {
                mv.visitInsn(Opcodes.DUP);
                push(i);
                loadLocal(slots[i]);
                valueOf(argTypes[i]);
                mv.visitInsn(Opcodes.AASTORE);
            }
            mv.visitLdcInsn(locationLabel);
            push(currentLine);
            mv.visitMethodInsn(Opcodes.INVOKESTATIC, AGENT_CLASS, "onCallHook",
                    HOOK_CALL_DESC, false);

            for (int i = 0; i < argTypes.length; i++) {
                loadLocal(slots[i]);
            }
        }

        private static String opcodeName(int opcode) {
            switch (opcode) {
                case Opcodes.IFEQ:      return "IFEQ";
                case Opcodes.IFNE:      return "IFNE";
                case Opcodes.IFLT:      return "IFLT";
                case Opcodes.IFGE:      return "IFGE";
                case Opcodes.IFGT:      return "IFGT";
                case Opcodes.IFLE:      return "IFLE";
                case Opcodes.IFNULL:    return "IFNULL";
                case Opcodes.IFNONNULL: return "IFNONNULL";
                case Opcodes.IF_ICMPEQ: return "IF_ICMPEQ";
                case Opcodes.IF_ICMPNE: return "IF_ICMPNE";
                case Opcodes.IF_ICMPLT: return "IF_ICMPLT";
                case Opcodes.IF_ICMPGE: return "IF_ICMPGE";
                case Opcodes.IF_ICMPGT: return "IF_ICMPGT";
                case Opcodes.IF_ICMPLE: return "IF_ICMPLE";
                case Opcodes.IF_ACMPEQ: return "IF_ACMPEQ";
                case Opcodes.IF_ACMPNE: return "IF_ACMPNE";
                default:               return "OPCODE_" + opcode;
            }
        }
    }
}
