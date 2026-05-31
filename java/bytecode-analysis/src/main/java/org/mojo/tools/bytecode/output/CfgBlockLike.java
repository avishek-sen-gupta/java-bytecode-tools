package org.mojo.tools.bytecode.output;

import java.util.List;

public sealed interface CfgBlockLike permits RegularBlock, RefBlock {
  String id();

  String kind();

  List<CfgBlockStmt> stmts();
}
