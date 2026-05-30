package org.mojo.tools.bytecode.cli.output;

import com.fasterxml.jackson.annotation.JsonProperty;
import java.util.List;

public record ClassSymbols(@JsonProperty("class") String className, List<MethodEntry> methods) {}
