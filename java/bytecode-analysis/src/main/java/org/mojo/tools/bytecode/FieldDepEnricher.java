package org.mojo.tools.bytecode;

import java.util.List;
import java.util.Set;
import java.util.function.Function;
import java.util.regex.Matcher;
import java.util.regex.Pattern;
import java.util.stream.Stream;
import org.mojo.tools.bytecode.artifact.DdgEdge;
import org.mojo.tools.bytecode.artifact.DdgGraph;
import org.mojo.tools.bytecode.artifact.DdgNode;
import org.mojo.tools.bytecode.artifact.HeapEdge;
import sootup.core.jimple.basic.Local;
import sootup.core.model.SootMethod;

public class FieldDepEnricher {

  @FunctionalInterface
  public interface AliasCheck {
    boolean test(SootMethod methodA, Local localA, SootMethod methodB, Local localB);
  }

  // Read:  "$count = receiver.<com.example.A: int f>"
  private static final Pattern FIELD_READ =
      Pattern.compile("^([\\w$][\\w$]*) = ([\\w$][\\w$]*)\\.<(.+)>$");

  // Write: "receiver.<com.example.A: int f> = val"
  private static final Pattern FIELD_WRITE =
      Pattern.compile("^([\\w$][\\w$]*)\\.(<.+>) = ([\\w$][\\w$]*)$");

  private final AliasCheck aliasCheck;
  private final Function<String, SootMethod> methodLookup;

  public FieldDepEnricher(AliasCheck aliasCheck, Function<String, SootMethod> methodLookup) {
    this.aliasCheck = aliasCheck;
    this.methodLookup = methodLookup;
  }

  public DdgGraph enrich(DdgGraph ddg, Set<String> inScopeMethodSigs) {
    List<DdgEdge> heapEdges =
        ddg.nodes().stream()
            .filter(readNode -> inScopeMethodSigs.contains(readNode.method()))
            .flatMap(readNode -> matchFieldRead(readNode, ddg, inScopeMethodSigs))
            .toList();

    List<DdgEdge> allEdges = Stream.concat(ddg.edges().stream(), heapEdges.stream()).toList();
    return new DdgGraph(ddg.nodes(), allEdges);
  }

  private Stream<DdgEdge> matchFieldRead(
      DdgNode readNode, DdgGraph ddg, Set<String> inScopeMethodSigs) {
    Matcher readMatcher = FIELD_READ.matcher(readNode.stmt());
    if (!readMatcher.matches()) return Stream.empty();

    String readReceiver = readMatcher.group(2);
    String fieldSig = "<" + readMatcher.group(3) + ">";

    SootMethod readMethod = methodLookup.apply(readNode.method());
    Local readLocal = resolveLocal(readMethod, readReceiver);

    return ddg.nodes().stream()
        .filter(writeNode -> inScopeMethodSigs.contains(writeNode.method()))
        .flatMap(
            writeNode -> {
              Matcher writeMatcher = FIELD_WRITE.matcher(writeNode.stmt());
              if (!writeMatcher.matches()) return Stream.empty();
              if (!fieldSig.equals(writeMatcher.group(2))) return Stream.empty();

              SootMethod writeMethod = methodLookup.apply(writeNode.method());
              Local writeLocal = resolveLocal(writeMethod, writeMatcher.group(1));

              if (!aliasCheck.test(writeMethod, writeLocal, readMethod, readLocal))
                return Stream.empty();
              return Stream.of(new DdgEdge(writeNode.id(), readNode.id(), new HeapEdge(fieldSig)));
            });
  }

  private static Local resolveLocal(SootMethod method, String name) {
    if (method == null || !method.hasBody()) return null;
    return method.getBody().getLocals().stream()
        .filter(l -> l.getName().equals(name))
        .findFirst()
        .orElse(null);
  }
}
