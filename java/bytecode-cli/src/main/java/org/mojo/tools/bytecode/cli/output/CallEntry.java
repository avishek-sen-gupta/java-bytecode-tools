package org.mojo.tools.bytecode.cli.output;

public record CallEntry(int line, int col, String name, ResolvedCall resolved) {}
