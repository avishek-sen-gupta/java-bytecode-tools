package org.mojo.tools.bytecode.cli.output;

import java.util.List;

public record MethodEntry(String method, List<SymbolEntry> symbols, List<CallEntry> calls) {}
