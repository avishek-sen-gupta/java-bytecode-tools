package org.mojo.tools.sourcecfg;

import static org.junit.jupiter.api.Assertions.assertEquals;
import static org.junit.jupiter.api.Assertions.assertThrows;
import static org.junit.jupiter.api.Assertions.assertTrue;

import com.sun.source.tree.BlockTree;
import com.sun.source.tree.VariableTree;
import com.sun.source.util.TreePath;
import java.util.List;
import java.util.Set;
import org.junit.jupiter.api.BeforeAll;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.TestInstance;

@TestInstance(TestInstance.Lifecycle.PER_CLASS)
class DeclarationIndexTest {
  private DeclarationIndex index;

  @BeforeAll
  void compile() {
    AttributedSources sources = new FixtureCompiler().compile("index");
    index = new DeclarationIndex(sources, new SignatureNamer(sources));
  }

  private List<String> preludeOf(String signature) {
    return index.bySignature().get(signature).prelude().stream().map(this::describe).toList();
  }

  private String describe(TreePath member) {
    return switch (member.getLeaf()) {
      case VariableTree v -> v.getName().toString();
      case BlockTree b -> b.isStatic() ? "static-block" : "block";
      default -> member.getLeaf().getKind().toString();
    };
  }

  @Test
  void indexesEveryBodyBearingMethodConstructorAndClassInitializer() {
    assertEquals(
        Set.of(
            "<demo.Base: void <init>()>",
            "<demo.Base: void hook()>",
            "<demo.Over: void <clinit>()>",
            "<demo.Over: void <init>()>",
            "<demo.Over: void <init>(int)>",
            "<demo.Over: void go(int)>",
            "<demo.Over: void go(java.lang.String)>",
            "<demo.Plain: void <init>()>",
            "<demo.Plain: void only()>"),
        index.bySignature().keySet());
  }

  @Test
  void preludesHoldInitializersInSourceOrderSkippingConstantsAndDelegation() {
    assertEquals(
        DeclarationKind.CLASS_INITIALIZER,
        index.bySignature().get("<demo.Over: void <clinit>()>").kind());
    assertEquals(List.of("n", "static-block"), preludeOf("<demo.Over: void <clinit>()>"));
    assertEquals(
        DeclarationKind.CONSTRUCTOR, index.bySignature().get("<demo.Over: void <init>()>").kind());
    assertEquals(List.of("f"), preludeOf("<demo.Over: void <init>()>"));
    assertEquals(List.of(), preludeOf("<demo.Over: void <init>(int)>"));
    assertEquals(List.of(), preludeOf("<demo.Over: void go(int)>"));
  }

  @Test
  void resolvesRootsBySignatureOrClassAndMethod() {
    assertEquals(
        "<demo.Over: void go(int)>", index.root("<demo.Over: void go(int)>").signature().value());
    assertEquals("<demo.Plain: void only()>", index.root("demo.Plain#only").signature().value());
    assertEquals(DeclarationKind.CLASS_INITIALIZER, index.root("demo.Over#<clinit>").kind());
  }

  @Test
  void overloadedRootListsEveryCandidate() {
    RootSpecException e = assertThrows(RootSpecException.class, () -> index.root("demo.Over#go"));
    assertTrue(e.getMessage().contains("<demo.Over: void go(int)>"), e.getMessage());
    assertTrue(e.getMessage().contains("<demo.Over: void go(java.lang.String)>"), e.getMessage());
  }

  @Test
  void classesJavacNeverEnteredAreReportedNotIndexed() {
    AttributedSources duplicated = new FixtureCompiler().compileAllowingErrors("duplicate");
    DeclarationIndex withDuplicate =
        new DeclarationIndex(duplicated, new SignatureNamer(duplicated));

    assertTrue(
        duplicated.errors().get(0).contains("duplicate class: demo.Base"),
        duplicated.errors().get(0));
    assertEquals(
        Set.of(
            "<demo.Base: void <init>()>",
            "<demo.Base: java.lang.Object getBean(java.lang.String)>",
            "<demo.Page: void <init>()>",
            "<demo.Page: java.lang.String action()>"),
        withDuplicate.bySignature().keySet());
    assertEquals(1, withDuplicate.unenteredClasses().size());
    assertTrue(
        withDuplicate.unenteredClasses().get(0).startsWith("demo.Base ("),
        withDuplicate.unenteredClasses().get(0));
    assertTrue(
        withDuplicate.unenteredClasses().get(0).endsWith("two/demo/Base.java)"),
        withDuplicate.unenteredClasses().get(0));
  }

  @Test
  void abstractMethodIsNotARoot() {
    RootSpecException e = assertThrows(RootSpecException.class, () -> index.root("demo.Base#run"));
    assertTrue(e.getMessage().contains("no method with source"), e.getMessage());
    assertThrows(RootSpecException.class, () -> index.root("demo.Nope#x"));
    assertThrows(RootSpecException.class, () -> index.root("<demo.Base: void run()>"));
  }
}
