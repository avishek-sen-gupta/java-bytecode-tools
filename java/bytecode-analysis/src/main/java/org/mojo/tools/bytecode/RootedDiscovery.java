package org.mojo.tools.bytecode;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Deque;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Optional;
import java.util.Set;
import java.util.function.Function;
import sootup.core.model.SootMethod;

/** Discovers the methods reachable from a single entry point, touching nothing else. */
public class RootedDiscovery {

  /** The DFS result, plus the resolved {@link SootMethod} for every discovered signature. */
  public record Discovered(DiscoveryResult discovery, Map<String, SootMethod> sigToMethod) {}

  private final CalleeClassifier classifier;
  private final Function<String, List<ForwardTracer.CallSite>> calleeProvider;

  public RootedDiscovery(
      CalleeClassifier classifier, Function<String, List<ForwardTracer.CallSite>> calleeProvider) {
    this.classifier = classifier;
    this.calleeProvider = calleeProvider;
  }

  /**
   * Walk the call graph forward from {@code rootSig}.
   *
   * <p>Iterative, not recursive: legacy call chains run deep and a recursive walk risks
   * StackOverflowError.
   *
   * <p>{@link Classification#CYCLE} is deliberately never produced. Termination comes from the
   * {@code visited} set, not from cycle detection. Whole-program cfg-index never emits {@code
   * cycle} either, so producing it here would make a rooted index differ from a pruned
   * whole-program one -- and several Python consumers treat a {@code cycle} child as a leaf and
   * skip it.
   */
  public Discovered discoverFrom(String rootSig, SootMethod rootMethod) {
    Map<String, SootMethod> sigToMethod = new LinkedHashMap<>();
    Map<String, List<DiscoveryResult.CalleeEntry>> calleeMap = new LinkedHashMap<>();
    Set<String> visited = new LinkedHashSet<>();

    Deque<String> stack = new ArrayDeque<>();
    sigToMethod.put(rootSig, rootMethod);
    stack.push(rootSig);

    while (!stack.isEmpty()) {
      String sig = stack.pop();
      if (!visited.add(sig)) continue;

      List<DiscoveryResult.CalleeEntry> entries = new ArrayList<>();
      for (ForwardTracer.CallSite site : calleeProvider.apply(sig)) {
        Optional<SootMethod> callee = classifier.resolve(site.signature());
        entries.add(
            new DiscoveryResult.CalleeEntry(
                site.signature(), classifier.classify(callee), site.line(), site.stmtId()));
        if (callee.isPresent() && !visited.contains(site.signature())) {
          sigToMethod.put(site.signature(), callee.get());
          stack.push(site.signature());
        }
      }
      calleeMap.put(sig, entries);
    }

    return new Discovered(new DiscoveryResult(visited, calleeMap), sigToMethod);
  }
}
