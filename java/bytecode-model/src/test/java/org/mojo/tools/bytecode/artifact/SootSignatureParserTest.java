package org.mojo.tools.bytecode.artifact;

import static org.junit.jupiter.api.Assertions.*;

import java.util.List;
import org.junit.jupiter.api.Test;

class SootSignatureParserTest {

  @Test
  void parses_erased_param_types() {
    List<String> params =
        SootSignatureParser.erasedParamTypes("<com.example.Foo: void bar(int, java.lang.String)>");
    assertEquals(List.of("int", "java.lang.String"), params);
  }

  @Test
  void parses_empty_param_types() {
    List<String> params = SootSignatureParser.erasedParamTypes("<com.example.Foo: void bar()>");
    assertEquals(List.of(), params);
  }

  @Test
  void parses_single_param_type() {
    List<String> params =
        SootSignatureParser.erasedParamTypes(
            "<com.example.Foo: java.util.List getItems(java.lang.String)>");
    assertEquals(List.of("java.lang.String"), params);
  }

  @Test
  void parses_erased_return_type() {
    String ret = SootSignatureParser.erasedReturnType("<com.example.Foo: java.util.List bar(int)>");
    assertEquals("java.util.List", ret);
  }

  @Test
  void parses_void_return_type() {
    String ret = SootSignatureParser.erasedReturnType("<com.example.Foo: void bar()>");
    assertEquals("void", ret);
  }

  @Test
  void handles_malformed_signature_gracefully() {
    assertEquals(List.of(), SootSignatureParser.erasedParamTypes("not-a-sig"));
    assertEquals("void", SootSignatureParser.erasedReturnType("not-a-sig"));
  }
}
