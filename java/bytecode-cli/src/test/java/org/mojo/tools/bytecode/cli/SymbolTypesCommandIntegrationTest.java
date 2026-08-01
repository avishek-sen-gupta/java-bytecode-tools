package org.mojo.tools.bytecode.cli;

import static org.junit.jupiter.api.Assertions.*;

import com.fasterxml.jackson.databind.DeserializationFeature;
import com.fasterxml.jackson.databind.JsonNode;
import com.fasterxml.jackson.databind.ObjectMapper;
import com.fasterxml.jackson.databind.PropertyNamingStrategies;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.List;
import java.util.stream.StreamSupport;
import org.junit.jupiter.api.Test;
import org.junit.jupiter.api.io.TempDir;
import org.mojo.tools.bytecode.cli.output.ClassSymbols;
import org.mojo.tools.bytecode.cli.output.MethodEntry;
import picocli.CommandLine;

class SymbolTypesCommandIntegrationTest {

  @TempDir Path tempDir;

  private static final String SAMPLE_SOURCE =
      """
      package com.example;

      import java.util.List;
      import java.util.ArrayList;

      public class OrderAction {

          public String execute(String orderId, int quantity) {
              String result = "processed";
              int total = quantity * 2;
              return result;
          }

          public static void helper(List<String> items) {
              String label = "items";
          }
      }
      """;

  private Path writeSourceFile(String source) throws Exception {
    Path sourceRoot = tempDir.resolve("src");
    Path pkgDir = sourceRoot.resolve("com/example");
    Files.createDirectories(pkgDir);
    Path sourceFile = pkgDir.resolve("OrderAction.java");
    Files.writeString(sourceFile, source);
    return sourceRoot;
  }

  private JsonNode runCommand(Path sourceRoot, String className) throws Exception {
    return runCommand(sourceRoot, className, 4);
  }

  private JsonNode runCommand(Path sourceRoot, String className, int tabSize) throws Exception {
    Path output = tempDir.resolve("output.json");
    SymbolTypesCommand cmd = new SymbolTypesCommand();
    CommandLine cli = new CommandLine(cmd);
    int exit =
        cli.execute(
            "--source-root", sourceRoot.toString(),
            "--class", className,
            "--tab-size", String.valueOf(tabSize),
            "--output", output.toString());
    assertEquals(0, exit, "SymbolTypesCommand should exit 0");
    ObjectMapper mapper = new ObjectMapper();
    return mapper.readTree(output.toFile());
  }

  @Test
  void classNameAppearsInOutput() throws Exception {
    Path sourceRoot = writeSourceFile(SAMPLE_SOURCE);
    JsonNode result = runCommand(sourceRoot, "com.example.OrderAction");
    assertEquals("com.example.OrderAction", result.get("class").asText());
  }

  @Test
  void methodsArePresent() throws Exception {
    Path sourceRoot = writeSourceFile(SAMPLE_SOURCE);
    JsonNode result = runCommand(sourceRoot, "com.example.OrderAction");
    JsonNode methods = result.get("methods");
    assertNotNull(methods);
    assertTrue(methods.isArray());
    assertEquals(2, methods.size());
  }

  @Test
  void parametersAppearWithCorrectTypes() throws Exception {
    Path sourceRoot = writeSourceFile(SAMPLE_SOURCE);
    JsonNode result = runCommand(sourceRoot, "com.example.OrderAction");

    JsonNode executeMethod = findMethod(result, "execute");
    assertNotNull(executeMethod, "Should find 'execute' method");

    JsonNode symbols = executeMethod.get("symbols");
    JsonNode orderIdSymbol = findSymbol(symbols, "orderId");
    assertNotNull(orderIdSymbol, "Should find 'orderId' parameter");
    assertEquals("java.lang.String", orderIdSymbol.get("type").asText());

    JsonNode quantitySymbol = findSymbol(symbols, "quantity");
    assertNotNull(quantitySymbol, "Should find 'quantity' parameter");
    assertEquals("int", quantitySymbol.get("type").asText());
  }

  @Test
  void localVariablesAppearWithCorrectTypes() throws Exception {
    Path sourceRoot = writeSourceFile(SAMPLE_SOURCE);
    JsonNode result = runCommand(sourceRoot, "com.example.OrderAction");

    JsonNode executeMethod = findMethod(result, "execute");
    assertNotNull(executeMethod, "Should find 'execute' method");

    JsonNode symbols = executeMethod.get("symbols");
    JsonNode resultSymbol = findSymbol(symbols, "result");
    assertNotNull(resultSymbol, "Should find 'result' local variable");
    assertEquals("java.lang.String", resultSymbol.get("type").asText());

    JsonNode totalSymbol = findSymbol(symbols, "total");
    assertNotNull(totalSymbol, "Should find 'total' local variable");
    assertEquals("int", totalSymbol.get("type").asText());
  }

  @Test
  void thisAppearsForInstanceMethods() throws Exception {
    Path sourceRoot = writeSourceFile(SAMPLE_SOURCE);
    JsonNode result = runCommand(sourceRoot, "com.example.OrderAction");

    JsonNode executeMethod = findMethod(result, "execute");
    assertNotNull(executeMethod, "Should find 'execute' method");

    JsonNode symbols = executeMethod.get("symbols");
    JsonNode thisSymbol = findSymbol(symbols, "this");
    assertNotNull(thisSymbol, "Should find 'this' in instance method");
    // type should reflect the class
    String thisType = thisSymbol.get("type").asText();
    assertTrue(
        thisType.contains("OrderAction"), "this type should mention OrderAction, got: " + thisType);
  }

  @Test
  void thisDoesNotAppearForStaticMethods() throws Exception {
    Path sourceRoot = writeSourceFile(SAMPLE_SOURCE);
    JsonNode result = runCommand(sourceRoot, "com.example.OrderAction");

    JsonNode helperMethod = findMethod(result, "helper");
    assertNotNull(helperMethod, "Should find 'helper' method");

    JsonNode symbols = helperMethod.get("symbols");
    JsonNode thisSymbol = findSymbol(symbols, "this");
    assertNull(thisSymbol, "Static method should not have 'this'");
  }

  @Test
  void localVariableScopeDoesNotSpanFullMethod() throws Exception {
    Path sourceRoot = writeSourceFile(SAMPLE_SOURCE);
    JsonNode result = runCommand(sourceRoot, "com.example.OrderAction");

    JsonNode executeMethod = findMethod(result, "execute");
    assertNotNull(executeMethod);

    JsonNode symbols = executeMethod.get("symbols");

    // Parameters span full method body
    JsonNode orderIdSymbol = findSymbol(symbols, "orderId");
    assertNotNull(orderIdSymbol);
    JsonNode orderIdScope = orderIdSymbol.get("scope");

    // Local var 'total' is declared after 'result', so its start line should be >= orderId start
    JsonNode totalSymbol = findSymbol(symbols, "total");
    assertNotNull(totalSymbol);
    JsonNode totalScope = totalSymbol.get("scope");

    // total's start line must be >= orderId's start line (params start at method body open)
    int paramStartLine = orderIdScope.get(0).asInt();
    int localStartLine = totalScope.get(0).asInt();
    assertTrue(
        localStartLine > paramStartLine,
        "Local var scope should start strictly after parameter scope start");

    // Both should end at the same place (end of method block)
    int paramEndLine = orderIdScope.get(2).asInt();
    int localEndLine = totalScope.get(2).asInt();
    assertEquals(paramEndLine, localEndLine, "Local var and param should end at method block end");
  }

  @Test
  void scopeArrayHasFourElements() throws Exception {
    Path sourceRoot = writeSourceFile(SAMPLE_SOURCE);
    JsonNode result = runCommand(sourceRoot, "com.example.OrderAction");

    JsonNode executeMethod = findMethod(result, "execute");
    assertNotNull(executeMethod);

    JsonNode symbols = executeMethod.get("symbols");
    assertTrue(symbols.size() > 0);

    for (JsonNode symbol : symbols) {
      JsonNode scope = symbol.get("scope");
      assertNotNull(scope, "scope must be present");
      assertEquals(
          4, scope.size(), "scope must have 4 elements [startLine, startCol, endLine, endCol]");
    }
  }

  @Test
  void unknownTypeDegradesToUnknown() throws Exception {
    // Source with a type that can't be resolved without jars
    String sourceWithUnresolved =
        """
        package com.example;

        public class OrderAction {
            public void process(com.external.UnknownType thing) {
                com.external.AnotherUnknown local = null;
            }
        }
        """;
    Path sourceRoot = writeSourceFile(sourceWithUnresolved);
    JsonNode result = runCommand(sourceRoot, "com.example.OrderAction");

    JsonNode processMethod = findMethod(result, "process");
    assertNotNull(processMethod, "Should find 'process' method");

    JsonNode symbols = processMethod.get("symbols");
    // Should not throw; unresolved types appear as "unknown"
    boolean hasUnknown =
        StreamSupport.stream(symbols.spliterator(), false)
            .map(s -> s.get("type").asText())
            .anyMatch("unknown"::equals);
    assertTrue(hasUnknown, "At least one symbol should degrade to 'unknown'");
  }

  private static final String FIELDS_SOURCE =
      """
      package com.example;

      public class WithFields {
          private String name;
          private int count;

          public String getName() {
              return name;
          }

          public int getCount() {
              return count;
          }

          public String getBoth() {
              return name + count;
          }

          public static int getStatic() {
              return 42;
          }
      }
      """;

  @Test
  void referencedFieldAppearsInSymbols() throws Exception {
    Path sourceRoot = writeNamedSourceFile(FIELDS_SOURCE, "com.example", "WithFields");
    JsonNode result = runCommand(sourceRoot, "com.example.WithFields");

    JsonNode getNameMethod = findMethod(result, "getName");
    assertNotNull(getNameMethod, "Should find 'getName' method");
    JsonNode symbols = getNameMethod.get("symbols");
    JsonNode nameField = findSymbol(symbols, "name");
    assertNotNull(nameField, "Should find referenced 'name' field in getName symbols");
    assertEquals("java.lang.String", nameField.get("type").asText());
  }

  @Test
  void unreferencedFieldDoesNotAppear() throws Exception {
    Path sourceRoot = writeNamedSourceFile(FIELDS_SOURCE, "com.example", "WithFields");
    JsonNode result = runCommand(sourceRoot, "com.example.WithFields");

    // getName() only references 'name', not 'count'
    JsonNode getNameMethod = findMethod(result, "getName");
    assertNotNull(getNameMethod);
    JsonNode symbols = getNameMethod.get("symbols");
    assertNull(
        findSymbol(symbols, "count"), "'count' is not referenced in getName, must not appear");
  }

  @Test
  void bothReferencedFieldsAppear() throws Exception {
    Path sourceRoot = writeNamedSourceFile(FIELDS_SOURCE, "com.example", "WithFields");
    JsonNode result = runCommand(sourceRoot, "com.example.WithFields");

    JsonNode getBothMethod = findMethod(result, "getBoth");
    assertNotNull(getBothMethod);
    JsonNode symbols = getBothMethod.get("symbols");
    assertNotNull(findSymbol(symbols, "name"), "'name' referenced in getBoth must appear");
    assertNotNull(findSymbol(symbols, "count"), "'count' referenced in getBoth must appear");
  }

  @Test
  void fieldScopeSpansMethodBody() throws Exception {
    Path sourceRoot = writeNamedSourceFile(FIELDS_SOURCE, "com.example", "WithFields");
    JsonNode result = runCommand(sourceRoot, "com.example.WithFields");

    JsonNode getNameMethod = findMethod(result, "getName");
    assertNotNull(getNameMethod);
    JsonNode symbols = getNameMethod.get("symbols");
    JsonNode nameField = findSymbol(symbols, "name");
    assertNotNull(nameField);
    assertEquals(4, nameField.get("scope").size(), "field scope must have 4 elements");
  }

  @Test
  void unreferencedFieldsAbsentFromStaticMethod() throws Exception {
    Path sourceRoot = writeNamedSourceFile(FIELDS_SOURCE, "com.example", "WithFields");
    JsonNode result = runCommand(sourceRoot, "com.example.WithFields");

    // getStatic() references no fields
    JsonNode staticMethod = findMethod(result, "getStatic");
    assertNotNull(staticMethod, "Should find 'getStatic' method");
    JsonNode symbols = staticMethod.get("symbols");
    assertNull(findSymbol(symbols, "name"), "'name' not referenced in getStatic, must not appear");
    assertNull(
        findSymbol(symbols, "count"), "'count' not referenced in getStatic, must not appear");
  }

  private static final String CALLS_SOURCE =
      """
      package com.example;

      public class CallsAction {
          public void process(String input) {
              int len = input.length();
              String upper = input.toUpperCase();
          }
      }
      """;

  private Path writeNamedSourceFile(String source, String pkg, String className) throws Exception {
    Path sourceRoot = tempDir.resolve("calls-src");
    Path pkgDir = sourceRoot.resolve(pkg.replace('.', '/'));
    Files.createDirectories(pkgDir);
    Files.writeString(pkgDir.resolve(className + ".java"), source);
    return sourceRoot;
  }

  @Test
  void callsListIsPresentPerMethod() throws Exception {
    Path sourceRoot = writeNamedSourceFile(CALLS_SOURCE, "com.example", "CallsAction");
    JsonNode result = runCommand(sourceRoot, "com.example.CallsAction");
    JsonNode processMethod = findMethod(result, "process");
    assertNotNull(processMethod);
    assertTrue(processMethod.has("calls"), "method entry must have 'calls' field");
    assertTrue(processMethod.get("calls").isArray());
  }

  @Test
  void resolvedCallHasDeclaringTypeAndSignature() throws Exception {
    Path sourceRoot = writeNamedSourceFile(CALLS_SOURCE, "com.example", "CallsAction");
    JsonNode result = runCommand(sourceRoot, "com.example.CallsAction");
    JsonNode calls = findMethod(result, "process").get("calls");
    JsonNode lengthCall =
        StreamSupport.stream(calls.spliterator(), false)
            .filter(c -> "length".equals(c.get("name").asText()))
            .findFirst()
            .orElse(null);
    assertNotNull(lengthCall, "Should find length() call");
    JsonNode resolved = lengthCall.get("resolved");
    assertNotNull(resolved, "length() should resolve");
    assertEquals("java.lang.String", resolved.get("declaring_type").asText());
    assertNotNull(resolved.get("signature"));
    assertNotNull(resolved.get("return_type"));
  }

  @Test
  void callEntryHasLineAndCol() throws Exception {
    Path sourceRoot = writeNamedSourceFile(CALLS_SOURCE, "com.example", "CallsAction");
    JsonNode result = runCommand(sourceRoot, "com.example.CallsAction");
    JsonNode calls = findMethod(result, "process").get("calls");
    for (JsonNode call : calls) {
      assertTrue(call.has("line"), "call must have line");
      assertTrue(call.has("col"), "call must have col");
      assertTrue(call.has("name"), "call must have name");
    }
  }

  @Test
  void unresolvedCallHasNullResolved() throws Exception {
    String src =
        """
        package com.example;
        public class UnresolvedAction {
            public void run(com.external.Foo foo) {
                foo.doSomething();
            }
        }
        """;
    Path sourceRoot = writeNamedSourceFile(src, "com.example", "UnresolvedAction");
    JsonNode result = runCommand(sourceRoot, "com.example.UnresolvedAction");
    JsonNode calls = findMethod(result, "run").get("calls");
    JsonNode call =
        StreamSupport.stream(calls.spliterator(), false)
            .filter(c -> "doSomething".equals(c.get("name").asText()))
            .findFirst()
            .orElse(null);
    assertNotNull(call, "Should find doSomething() call");
    assertFalse(call.has("resolved"), "Unresolved call must not have 'resolved' field");
  }

  private static final String SIBLING_REPOSITORY_SOURCE =
      """
      package com.example;

      public class OrderRepository {
          public String findById(int id) {
              return "order";
          }
      }
      """;

  private static final String SIBLING_SERVICE_SOURCE =
      """
      package com.example;

      public class OrderService {
          private final OrderRepository repo = new OrderRepository();

          public String process(int id) {
              return repo.findById(id);
          }
      }
      """;

  @Test
  void typesDeclaredInSiblingSourceFilesResolve() throws Exception {
    writeNamedSourceFile(SIBLING_REPOSITORY_SOURCE, "com.example", "OrderRepository");
    Path sourceRoot = writeNamedSourceFile(SIBLING_SERVICE_SOURCE, "com.example", "OrderService");
    JsonNode result = runCommand(sourceRoot, "com.example.OrderService");
    JsonNode process = findMethod(result, "process");

    assertEquals(
        "com.example.OrderRepository",
        findSymbol(process.get("symbols"), "repo").get("type").asText(),
        "field typed by a sibling source file must resolve, not degrade to 'unknown'");

    JsonNode resolved =
        StreamSupport.stream(process.get("calls").spliterator(), false)
            .filter(c -> "findById".equals(c.get("name").asText()))
            .findFirst()
            .orElseThrow()
            .get("resolved");
    assertNotNull(resolved, "call into a sibling source file must resolve");
    assertEquals("com.example.OrderRepository", resolved.get("declaring_type").asText());
    assertEquals("findById(int)", resolved.get("signature").asText());
    assertEquals("java.lang.String", resolved.get("return_type").asText());
  }

  private static final String USE_SITES_SOURCE =
      """
      package com.example;

      public class UseSites {
          private String label;

          public String render(int count) {
              String prefix = label;
              return prefix + count + label;
          }
      }
      """;

  private List<List<Integer>> occurrencesOf(JsonNode symbols, String name) {
    JsonNode node = findSymbol(symbols, name).get("occurrences");
    return StreamSupport.stream(node.spliterator(), false)
        .map(o -> List.of(o.get(0).asInt(), o.get(1).asInt()))
        .toList();
  }

  @Test
  void occurrencesRecordEveryUseSiteOfFieldsParamsAndLocals() throws Exception {
    Path sourceRoot = writeNamedSourceFile(USE_SITES_SOURCE, "com.example", "UseSites");
    JsonNode symbols =
        findMethod(runCommand(sourceRoot, "com.example.UseSites"), "render").get("symbols");

    assertEquals(List.of(List.of(7, 25), List.of(8, 33)), occurrencesOf(symbols, "label"));
    assertEquals(List.of(List.of(8, 16)), occurrencesOf(symbols, "prefix"));
    assertEquals(List.of(List.of(8, 25)), occurrencesOf(symbols, "count"));
  }

  private static final String SHADOWING_SOURCE =
      """
      package com.example;

      public class Shadowed {
          private String name;

          public String local() {
              String name = "local";
              return name;
          }

          public String field() {
              return name;
          }
      }
      """;

  @Test
  void aLocalShadowingAFieldDoesNotCountAsAUseOfThatField() throws Exception {
    Path sourceRoot = writeNamedSourceFile(SHADOWING_SOURCE, "com.example", "Shadowed");
    JsonNode result = runCommand(sourceRoot, "com.example.Shadowed");

    JsonNode shadowing = findMethod(result, "local").get("symbols");
    assertEquals(
        List.of(List.of(8, 16)),
        occurrencesOf(shadowing, "name"),
        "the use at line 8 belongs to the local, which is the only symbol named 'name' here");
    assertEquals(
        1,
        StreamSupport.stream(shadowing.spliterator(), false)
            .filter(s -> "name".equals(s.get("name").asText()))
            .count(),
        "the shadowed field must not appear as a second 'name' symbol");

    assertEquals(
        List.of(List.of(12, 16)),
        occurrencesOf(findMethod(result, "field").get("symbols"), "name"),
        "the unshadowed use in field() belongs to the field");
  }

  // Source indented with tabs (2 tabs = class body + method body)
  private static final String TAB_INDENTED_SOURCE =
      "package com.example;\n"
          + "public class TabAction {\n"
          + "\tpublic void run() {\n"
          + "\t\tint x = \"hi\".length();\n"
          + "\t}\n"
          + "}\n";

  @Test
  void tabSizeAffectsCallColumn() throws Exception {
    Path sourceRoot = writeNamedSourceFile(TAB_INDENTED_SOURCE, "com.example", "TabAction");

    // tabSize=1 (default JavaParser behaviour): each tab counts as 1
    JsonNode result1 = runCommand(sourceRoot, "com.example.TabAction", 1);
    int colWithTabSize1 = findMethod(result1, "run").get("calls").get(0).get("col").asInt();

    // tabSize=4: each tab counts as 4
    JsonNode result4 = runCommand(sourceRoot, "com.example.TabAction", 4);
    int colWithTabSize4 = findMethod(result4, "run").get("calls").get(0).get("col").asInt();

    // 2 tabs × (4−1) = 6 extra columns
    assertEquals(
        6,
        colWithTabSize4 - colWithTabSize1,
        "tabSize=4 should shift column by 2×(4−1)=6 vs tabSize=1");
  }

  private static final String CHAINED_CALLS_SOURCE =
      """
      package com.example;
      public class ChainedAction {
          public void run() {
              int len = "hello".toUpperCase().length();
          }
      }
      """;

  @Test
  void chainedCallsHaveDistinctColumns() throws Exception {
    Path sourceRoot = writeNamedSourceFile(CHAINED_CALLS_SOURCE, "com.example", "ChainedAction");
    JsonNode result = runCommand(sourceRoot, "com.example.ChainedAction");
    JsonNode calls = findMethod(result, "run").get("calls");

    JsonNode upperCall =
        StreamSupport.stream(calls.spliterator(), false)
            .filter(c -> "toUpperCase".equals(c.get("name").asText()))
            .findFirst()
            .orElse(null);
    JsonNode lengthCall =
        StreamSupport.stream(calls.spliterator(), false)
            .filter(c -> "length".equals(c.get("name").asText()))
            .findFirst()
            .orElse(null);

    assertNotNull(upperCall, "Should find toUpperCase() call");
    assertNotNull(lengthCall, "Should find length() call");
    assertEquals(
        upperCall.get("line").asInt(),
        lengthCall.get("line").asInt(),
        "Both chained calls are on the same line");
    assertNotEquals(
        upperCall.get("col").asInt(),
        lengthCall.get("col").asInt(),
        "Chained calls on the same line must have distinct columns");
    assertTrue(
        lengthCall.get("col").asInt() > upperCall.get("col").asInt(),
        "length() appears after toUpperCase() so its column must be greater");
  }

  @Test
  void run_produces_typed_ClassSymbols() throws Exception {
    Path sourceRoot = writeSourceFile(SAMPLE_SOURCE);
    Path outputFile = tempDir.resolve("typed-output.json");
    SymbolTypesCommand cmd = new SymbolTypesCommand();
    CommandLine cli = new CommandLine(cmd);
    int exit =
        cli.execute(
            "--source-root", sourceRoot.toString(),
            "--class", "com.example.OrderAction",
            "--output", outputFile.toString());
    assertEquals(0, exit, "SymbolTypesCommand should exit 0");

    ObjectMapper mapper =
        new ObjectMapper()
            .setPropertyNamingStrategy(PropertyNamingStrategies.SNAKE_CASE)
            .configure(DeserializationFeature.FAIL_ON_UNKNOWN_PROPERTIES, false);
    ClassSymbols result = mapper.readValue(outputFile.toFile(), ClassSymbols.class);

    assertEquals("com.example.OrderAction", result.className());
    assertFalse(result.methods().isEmpty(), "methods list must not be empty");
    MethodEntry first = result.methods().get(0);
    assertFalse(first.method().isBlank(), "method name must not be blank");
  }

  private JsonNode findMethod(JsonNode result, String methodName) {
    JsonNode methods = result.get("methods");
    return StreamSupport.stream(methods.spliterator(), false)
        .filter(m -> methodName.equals(m.get("method").asText()))
        .findFirst()
        .orElse(null);
  }

  private JsonNode findSymbol(JsonNode symbols, String name) {
    return StreamSupport.stream(symbols.spliterator(), false)
        .filter(s -> name.equals(s.get("name").asText()))
        .findFirst()
        .orElse(null);
  }
}
