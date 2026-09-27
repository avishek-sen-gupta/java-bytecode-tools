package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import java.io.IOException;
import java.io.InputStream;
import java.nio.file.Path;
import java.util.List;
import java.util.Map;
import java.util.Set;
import org.junit.jupiter.api.Test;

/**
 * A real application classpath is routinely incomplete. A bean compiled against a library whose jar
 * is absent still loads, yet every reflective member lookup on it throws a LinkageError. That is an
 * Error, not an Exception, so before this was handled it escaped every catch between the resolver
 * and main, and killed the whole run.
 */
class MissingDependencyTest {

  /** A type the loader below refuses to supply, standing in for a jar nobody passed. */
  public static class AbsentType {
    public String getLabel() {
      return "";
    }
  }

  /** Loads fine; none of its members can be reflected once AbsentType is unavailable. */
  public static class NeedsAbsentType {
    public String getName() {
      return "clean";
    }

    public AbsentType getThing() {
      return null;
    }

    public List<AbsentType> getThings() {
      return List.of();
    }
  }

  public static class Unaffected {
    public String getTitle() {
      return "fine";
    }
  }

  /**
   * Defines the named classes itself so they are linked against this loader, and refuses one type
   * outright. Delegating them to the parent instead would resolve everything and prove nothing.
   */
  static final class BlockingLoader extends ClassLoader {
    private final String blocked;
    private final Set<String> defineHere;

    BlockingLoader(String blocked, Set<String> defineHere) {
      super(BlockingLoader.class.getClassLoader());
      this.blocked = blocked;
      this.defineHere = defineHere;
    }

    @Override
    protected Class<?> loadClass(String name, boolean resolve) throws ClassNotFoundException {
      if (name.equals(blocked)) {
        throw new ClassNotFoundException(name + " is deliberately absent");
      }
      if (!defineHere.contains(name)) return super.loadClass(name, resolve);
      Class<?> already = findLoadedClass(name);
      if (already != null) return already;
      try (InputStream in = getParent().getResourceAsStream(name.replace('.', '/') + ".class")) {
        byte[] bytes = in.readAllBytes();
        Class<?> defined = defineClass(name, bytes, 0, bytes.length);
        if (resolve) resolveClass(defined);
        return defined;
      } catch (IOException e) {
        throw new ClassNotFoundException(name, e);
      }
    }
  }

  private Map<String, TypeModel> registryMissingADependency() throws Exception {
    BlockingLoader loader =
        new BlockingLoader(
            AbsentType.class.getName(),
            Set.of(NeedsAbsentType.class.getName(), Unaffected.class.getName()));
    return Map.of(
        "broken", ReflectedType.of(Class.forName(NeedsAbsentType.class.getName(), false, loader)),
        "fine", ReflectedType.of(Class.forName(Unaffected.class.getName(), false, loader)));
  }

  @Test
  void aMissingDependencyIsReported_notThrown() throws Exception {
    ElResolution r =
        new ELMethodResolver(registryMissingADependency()).resolveChain("#{broken.thing}");
    assertEquals(ElKind.UNRESOLVED, r.kind());
    assertEquals(UnresolvedReason.UNRESOLVABLE_CLASS, r.reason());
  }

  // Was asserting that a clean getter is lost with the rest. Reflection still cannot hand over
  // the member list, but the class file can, so getName() is recovered rather than reported.
  @Test
  void aCleanMemberIsRecoveredFromTheClassFile() throws Exception {
    try (ClassFileIndex index = ClassFileIndex.over(Path.of("target", "test-classes").toString())) {
      TypeModel rescuing =
          RescuingType.of(
              ReflectedType.of(
                  Class.forName(
                      NeedsAbsentType.class.getName(),
                      false,
                      new BlockingLoader(
                          AbsentType.class.getName(), Set.of(NeedsAbsentType.class.getName())))),
              ClassFileType.of(NeedsAbsentType.class.getName(), index));
      ElResolution r =
          new ELMethodResolver(Map.of("broken", rescuing)).resolveChain("#{broken.name}");
      assertEquals(ElKind.VALUE, r.kind());
      assertEquals("getName", r.terminal().methodName());
    }
  }

  @Test
  void anIndexedChainThroughTheBrokenBeanIsReported_notThrown() throws Exception {
    ElResolution r =
        new ELMethodResolver(registryMissingADependency())
            .resolveChain("#{broken.things[0].label}");
    assertEquals(UnresolvedReason.UNRESOLVABLE_CLASS, r.reason());
  }

  @Test
  void aBranchOfATernaryIsReported_notThrown() throws Exception {
    ElResolution r =
        new ELMethodResolver(registryMissingADependency())
            .resolveChain("#{true ? broken.thing : fine.title}");
    assertEquals(ElKind.CONDITIONAL, r.kind());
    var cond = assertInstanceOf(ConditionalStep.class, r.chain().get(0));
    assertEquals(UnresolvedReason.UNRESOLVABLE_CLASS, cond.trueBranch().reason());
    assertEquals("getTitle", cond.falseBranch().terminal().methodName());
  }

  @Test
  void anotherBeanOnTheSameClasspathStillResolves() throws Exception {
    // The point of tolerating this at all: one unusable bean must not cost the others.
    ElResolution r =
        new ELMethodResolver(registryMissingADependency()).resolveChain("#{fine.title}");
    assertEquals(ElKind.VALUE, r.kind());
    assertEquals("getTitle", r.terminal().methodName());
  }
}
