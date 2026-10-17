package org.mojo.tools.bytecode.el;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.Files;
import java.nio.file.Path;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import picocli.CommandLine;

class ElPrecomputeTest {

  private static final ObjectMapper MAPPER = new ObjectMapper();

  @Test
  void run_emitsFullSchema(@TempDir Path tmp) throws Exception {
    // Bean registry JSON (UnifiedBeans format)
    String registry =
        """
        {"beans":{"orderBean":{"fqcn":"%s","scope":"session","framework":"jsf",
        "wiring":{},"metadata":{"entry_points":[]}}}}
        """
            .formatted(ELMethodResolverChainTest.OrderBean.class.getName());
    Path regFile = tmp.resolve("beans.json");
    Files.writeString(regFile, registry);

    // JSP dir
    Path views = tmp.resolve("views");
    Files.createDirectories(views);
    Files.writeString(
        views.resolve("Order.xhtml"), "<h:commandButton action=\"#{orderBean.submit}\" />");
    Files.writeString(
        views.resolve("Display.xhtml"), "<h:outputText value=\"#{orderBean.name}\" />");
    Files.writeString(
        views.resolve("Broken.xhtml"), "<h:outputText value=\"#{unknownBean.action}\" />");

    Path out = tmp.resolve("el.json");
    new CommandLine(new ElPrecompute())
        .execute(
            "--bean-registry", regFile.toString(),
            "--jsps", views.toString(),
            "--output", out.toString());

    JsonNode root = MAPPER.readTree(out.toFile());

    // metadata
    assertTrue(root.has("metadata"));
    assertEquals("el-precompute", root.get("metadata").get("tool").asText());
    assertTrue(root.get("metadata").get("total_occurrences").asInt() >= 3);

    // resolutions contains all three expressions
    JsonNode res = root.get("resolutions");
    assertTrue(res.has("#{orderBean.submit}"));
    assertTrue(res.has("#{orderBean.name}"));
    assertTrue(res.has("#{unknownBean.action}"));

    // submit is action
    assertEquals("action", res.get("#{orderBean.submit}").get("kind").asText());
    assertNotNull(res.get("#{orderBean.submit}").get("terminal"));
    assertEquals(1, res.get("#{orderBean.submit}").get("chain").size());

    // name is value
    assertEquals("value", res.get("#{orderBean.name}").get("kind").asText());

    // unknownBean is unresolved
    assertEquals("unresolved", res.get("#{unknownBean.action}").get("kind").asText());
    assertTrue(res.get("#{unknownBean.action}").get("terminal").isNull());

    // every resolution carries a machine-readable code, and the counts break down by it
    assertEquals(
        "unknown_bean", res.get("#{unknownBean.action}").get("unresolved_reason").asText());
    assertEquals("none", res.get("#{orderBean.name}").get("unresolved_reason").asText());
    assertEquals(1, root.get("metadata").get("unresolved_by_reason").get("unknown_bean").asInt());

    // the bean numbers are the only signal that a --classpath did not contain the application
    assertEquals(1, root.get("metadata").get("bean_count").asInt());
    assertEquals(1, root.get("metadata").get("beans_reflected").asInt());
    assertEquals(0, root.get("metadata").get("beans_read_from_class_file").asInt());
    assertEquals(0, root.get("metadata").get("beans_unreadable").asInt());

    // occurrences flat list
    JsonNode occ = root.get("occurrences");
    assertTrue(occ.isArray());
    assertTrue(occ.size() >= 3);
  }

  @Test
  void conditional_has_null_terminal_and_not_counted_as_resolved(@TempDir Path tmp)
      throws Exception {
    String registry =
        """
        {"beans":{"orderBean":{"fqcn":"%s","scope":"session","framework":"jsf",
        "wiring":{},"metadata":{"entry_points":[]}}}}
        """
            .formatted(ELMethodResolverChainTest.OrderBean.class.getName());
    Path regFile = tmp.resolve("beans.json");
    Files.writeString(regFile, registry);

    Path views = tmp.resolve("views");
    Files.createDirectories(views);
    // Ternary → CONDITIONAL kind
    Files.writeString(
        views.resolve("Cond.xhtml"),
        "<h:commandButton rendered=\"#{true ? orderBean.submit : orderBean.name}\" />");

    Path out = tmp.resolve("el.json");
    new CommandLine(new ElPrecompute())
        .execute(
            "--bean-registry",
            regFile.toString(),
            "--jsps",
            views.toString(),
            "--output",
            out.toString());

    JsonNode root = MAPPER.readTree(out.toFile());
    JsonNode res = root.get("resolutions");

    // Find the ternary expression key
    String condExpr = "#{true ? orderBean.submit : orderBean.name}";
    assertTrue(res.has(condExpr), "conditional expression must appear in resolutions");
    assertEquals("conditional", res.get(condExpr).get("kind").asText());
    assertTrue(
        res.get(condExpr).get("terminal").isNull(),
        "conditional terminal must be null — terminals live in branch chains");
    // resolved=0, conditional=1, unresolved=0 — three distinct buckets
    assertEquals(
        0, root.get("metadata").get("resolved").asInt(), "conditional must not inflate resolved");
    assertEquals(1, root.get("metadata").get("conditional").asInt(), "conditional count must be 1");
    assertEquals(
        0,
        root.get("metadata").get("unresolved").asInt(),
        "conditional must not inflate unresolved");
  }

  @Test
  void outputParent_ofBareFilename_isTheWorkingDirectory() {
    assertEquals(
        Path.of("").toAbsolutePath(),
        ElPrecompute.outputParent(Path.of("el.json")),
        "a bare filename's parent is the working directory, not null");
  }

  @Test
  void outputParent_ofNestedPath_isThatDirectory(@TempDir Path tmp) {
    Path nested = tmp.resolve("a/b/el.json");
    assertEquals(tmp.resolve("a/b"), ElPrecompute.outputParent(nested));
  }

  public static class InitialisingBean {
    static {
      System.setProperty("el.test.static.initialiser.ran", "true");
    }

    public String getName() {
      return "";
    }
  }

  public static class GuardedBean {
    public String getLabel() {
      return "";
    }
  }

  public static class GuardedBeanBeanInfo extends java.beans.SimpleBeanInfo {
    public GuardedBeanBeanInfo() {
      System.setProperty("el.test.bean.info.ran", "true");
      throw new IllegalStateException("application BeanInfo ran");
    }
  }

  @Test
  void resolving_beans_runs_none_of_their_code(@TempDir Path tmp) throws Exception {
    String registry =
        """
        {"beans":{
          "initBean":{"fqcn":"%s","scope":"request","framework":"jsf","wiring":{},
                      "metadata":{"entry_points":[]}},
          "guardedBean":{"fqcn":"%s","scope":"request","framework":"jsf","wiring":{},
                         "metadata":{"entry_points":[]}}}}
        """
            .formatted(InitialisingBean.class.getName(), GuardedBean.class.getName());
    Path regFile = tmp.resolve("beans.json");
    Files.writeString(regFile, registry);
    Path views = tmp.resolve("views");
    Files.createDirectories(views);
    Files.writeString(
        views.resolve("Page.xhtml"),
        "<h:outputText value=\"#{initBean.name}\" /><h:outputText value=\"#{guardedBean.label}\""
            + " />");
    Path out = tmp.resolve("el.json");

    new CommandLine(new ElPrecompute())
        .execute(
            "--bean-registry", regFile.toString(),
            "--jsps", views.toString(),
            "--output", out.toString());

    JsonNode root = MAPPER.readTree(out.toFile());
    assertNull(System.getProperty("el.test.static.initialiser.ran"));
    assertNull(System.getProperty("el.test.bean.info.ran"));
    assertEquals(2, root.get("metadata").get("beans_reflected").asInt());
    assertEquals(
        InitialisingBean.class.getName() + ".getName", terminalOf(root, "#{initBean.name}"));
    assertEquals(
        GuardedBean.class.getName() + ".getLabel", terminalOf(root, "#{guardedBean.label}"));
  }

  private static String terminalOf(JsonNode root, String expression) {
    JsonNode terminal = root.get("resolutions").get(expression).get("terminal");
    return terminal.get("declaring_class").asText() + "." + terminal.get("method_name").asText();
  }
}
