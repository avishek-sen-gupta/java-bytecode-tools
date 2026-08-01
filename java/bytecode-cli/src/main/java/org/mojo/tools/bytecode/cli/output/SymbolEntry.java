package org.mojo.tools.bytecode.cli.output;

import java.util.List;

public record SymbolEntry(
    String name, String type, List<Integer> scope, List<List<Integer>> occurrences) {}
