"""Tests for prolog_extract: JSON → intermediate model."""

from prolog_extract import (
    extract_cfg,
    extract_ddg,
    extract_combined,
    extract_ast_facts,
    parse_method_signature,
)
from prolog_model import (
    AssignExprStmt,
    AssignInvokeStmt,
    AstFacts,
    BranchExpr,
    CfgBlock,
    CfgEdge,
    CfgFacts,
    CfgTrap,
    ClassEntry,
    DataFlowEdge,
    EdgeType,
    ExprBinop,
    ExprCmpConst,
    ExprConst,
    ExprFieldRead,
    ExprVar,
    FieldEntry,
    FlowKind,
    HeapFlowEdge,
    IdentityStmt,
    InvokeStmt,
    InvokeType,
    InvokeKind,
    MethodEntry,
    ReturnExprStmt,
    ReturnVoidStmt,
    StmtInBlock,
    TypeArg,
    TypeKind,
    TypeNode,
)

# --- Fixtures ---

SIG_A = "<com.example.app.OrderService: java.lang.String processOrder(int)>"
SIG_B = "<com.example.app.OrderRepository: java.util.List findAll()>"


def _minimal_cfg_json():
    """Minimal CFG JSON with two blocks, one branch edge, one unconditional."""
    return {
        "trace": {
            "class": "com.example.app.OrderService",
            "method": "processOrder",
            "methodSignature": SIG_A,
            "lineStart": 10,
            "lineEnd": 20,
            "sourceLineCount": 11,
            "sourceTrace": [],
            "blocks": [
                {
                    "id": "B0",
                    "stmts": [{"line": 10}, {"line": 11}],
                },
                {
                    "id": "B1",
                    "stmts": [{"line": 12, "branch": "x > 0"}],
                    "branchCondition": "x > 0",
                },
                {
                    "id": "B2",
                    "stmts": [{"line": 14, "call": "java.io.PrintStream.println"}],
                },
            ],
            "edges": [
                {"fromBlock": "B0", "toBlock": "B1"},
                {"fromBlock": "B1", "toBlock": "B2", "label": "T"},
            ],
            "traps": [
                {
                    "handler": "B2",
                    "type": "java.lang.Exception",
                    "coveredBlocks": ["B0", "B1"],
                    "handlerBlocks": ["B2"],
                }
            ],
            "children": [],
        },
        "refIndex": {},
    }


def _cfg_with_children_json():
    """CFG JSON with a child method call (already expanded)."""
    return {
        "trace": {
            "class": "com.example.app.OrderService",
            "method": "processOrder",
            "methodSignature": SIG_A,
            "lineStart": 10,
            "lineEnd": 20,
            "sourceLineCount": 11,
            "sourceTrace": [],
            "blocks": [
                {"id": "B0", "stmts": [{"line": 10}]},
            ],
            "edges": [],
            "traps": [],
            "children": [
                {
                    "class": "com.example.app.OrderRepository",
                    "method": "findAll",
                    "methodSignature": SIG_B,
                    "lineStart": 30,
                    "lineEnd": 35,
                    "sourceLineCount": 6,
                    "sourceTrace": [],
                    "blocks": [
                        {"id": "B0", "stmts": [{"line": 30}]},
                    ],
                    "edges": [],
                    "traps": [],
                    "children": [],
                    "callSiteLine": 15,
                }
            ],
        },
        "refIndex": {},
    }


def _minimal_ddg_json():
    """Minimal DDG JSON with two methods, local + param edges."""
    return {
        "metadata": {"root": SIG_A, "tool": "ddg-inter-cfg"},
        "calltree": {
            "nodes": [
                {
                    "id": SIG_A,
                    "class_name": "com.example.app.OrderService",
                    "method_name": "processOrder",
                },
                {
                    "id": SIG_B,
                    "class_name": "com.example.app.OrderRepository",
                    "method_name": "findAll",
                },
            ],
            "edges": [{"from": SIG_A, "to": SIG_B}],
        },
        "ddg": {
            "nodes": [
                {
                    "id": f"{SIG_A}#s0",
                    "method": SIG_A,
                    "stmt_id": "s0",
                    "stmt": "i0 := @parameter0: int",
                    "line": -1,
                    "kind": "IDENTITY",
                    "call": {},
                    "leftOp": {"kind": "local", "name": "i0", "type": "int"},
                    "rightOp": {"kind": "parameter_ref", "index": 0, "type": "int"},
                    "invokeExpr": None,
                    "returnOp": None,
                },
                {
                    "id": f"{SIG_A}#s1",
                    "method": SIG_A,
                    "stmt_id": "s1",
                    "stmt": "x = i0 + 1",
                    "line": 12,
                    "kind": "ASSIGN",
                    "call": {},
                    "leftOp": {"kind": "local", "name": "x", "type": "int"},
                    "rightOp": {
                        "kind": "add_expr",
                        "op1": {"kind": "local", "name": "i0", "type": "int"},
                        "op2": {"kind": "int_constant", "value": 1},
                    },
                    "invokeExpr": None,
                    "returnOp": None,
                },
                {
                    "id": f"{SIG_A}#s2",
                    "method": SIG_A,
                    "stmt_id": "s2",
                    "stmt": "virtualinvoke r0.<com.example.app.OrderRepository: java.util.List findAll()>()",
                    "line": 15,
                    "kind": "INVOKE",
                    "call": {"target": SIG_B},
                    "leftOp": None,
                    "rightOp": None,
                    "invokeExpr": {
                        "kind": "virtual_invoke_expr",
                        "method": "<com.example.app.OrderRepository: java.util.List findAll()>",
                        "base": {
                            "kind": "local",
                            "name": "r0",
                            "type": "com.example.app.OrderRepository",
                        },
                    },
                    "returnOp": None,
                },
                {
                    "id": f"{SIG_A}#s3",
                    "method": SIG_A,
                    "stmt_id": "s3",
                    "stmt": "return x",
                    "line": 20,
                    "kind": "RETURN",
                    "call": {},
                    "leftOp": None,
                    "rightOp": None,
                    "invokeExpr": None,
                    "returnOp": {"kind": "local", "name": "x", "type": "int"},
                },
                {
                    "id": f"{SIG_B}#s0",
                    "method": SIG_B,
                    "stmt_id": "s0",
                    "stmt": "r0 := @this: com.example.app.OrderRepository",
                    "line": -1,
                    "kind": "IDENTITY",
                    "call": {},
                    "leftOp": {
                        "kind": "local",
                        "name": "r0",
                        "type": "com.example.app.OrderRepository",
                    },
                    "rightOp": {
                        "kind": "this_ref",
                        "type": "com.example.app.OrderRepository",
                    },
                    "invokeExpr": None,
                    "returnOp": None,
                },
            ],
            "edges": [
                {
                    "from": f"{SIG_A}#s0",
                    "to": f"{SIG_A}#s1",
                    "edge_info": {"kind": "LOCAL"},
                },
                {
                    "from": f"{SIG_A}#s1",
                    "to": f"{SIG_A}#s3",
                    "edge_info": {"kind": "LOCAL"},
                },
                {
                    "from": f"{SIG_A}#s2",
                    "to": f"{SIG_B}#s0",
                    "edge_info": {"kind": "PARAM"},
                },
            ],
        },
    }


def _ddg_with_caughtexception_json():
    """DDG JSON with a @caughtexception identity lacking a type annotation."""
    return {
        "metadata": {"root": SIG_A, "tool": "ddg-inter-cfg"},
        "calltree": {
            "nodes": [
                {
                    "id": SIG_A,
                    "class_name": "com.example.app.OrderService",
                    "method_name": "processOrder",
                },
            ],
            "edges": [],
        },
        "ddg": {
            "nodes": [
                {
                    "id": f"{SIG_A}#s0",
                    "method": SIG_A,
                    "stmt_id": "s0",
                    "stmt": "$stack57 := @caughtexception",
                    "line": -1,
                    "kind": "IDENTITY",
                    "call": {},
                    "leftOp": {
                        "kind": "local",
                        "name": "$stack57",
                        "type": "java.lang.Exception",
                    },
                    "rightOp": {
                        "kind": "caught_exception_ref",
                        "type": "java.lang.Exception",
                    },
                    "invokeExpr": None,
                    "returnOp": None,
                },
            ],
            "edges": [],
        },
    }


def _ddg_with_heap_json():
    """DDG JSON with a HEAP edge."""
    return {
        "metadata": {"root": SIG_A, "tool": "ddg-inter-cfg"},
        "calltree": {
            "nodes": [
                {
                    "id": SIG_A,
                    "class_name": "com.example.app.OrderService",
                    "method_name": "processOrder",
                },
            ],
            "edges": [],
        },
        "ddg": {
            "nodes": [
                {
                    "id": f"{SIG_A}#s0",
                    "method": SIG_A,
                    "stmt_id": "s0",
                    "stmt": "this.<com.example.app.OrderService: int count> = 1",
                    "line": 10,
                    "kind": "ASSIGN",
                    "call": {},
                    "leftOp": {
                        "kind": "local",
                        "name": "this",
                        "type": "com.example.app.OrderService",
                    },
                    "rightOp": {"kind": "int_constant", "value": 1},
                    "invokeExpr": None,
                    "returnOp": None,
                },
                {
                    "id": f"{SIG_A}#s1",
                    "method": SIG_A,
                    "stmt_id": "s1",
                    "stmt": "x = this.<com.example.app.OrderService: int count>",
                    "line": 11,
                    "kind": "ASSIGN",
                    "call": {},
                    "leftOp": {"kind": "local", "name": "x", "type": "int"},
                    "rightOp": {
                        "kind": "local",
                        "name": "this",
                        "type": "com.example.app.OrderService",
                    },
                    "invokeExpr": None,
                    "returnOp": None,
                },
            ],
            "edges": [
                {
                    "from": f"{SIG_A}#s0",
                    "to": f"{SIG_A}#s1",
                    "edge_info": {
                        "kind": "HEAP",
                        "field": "<com.example.app.OrderService: int count>",
                    },
                },
            ],
        },
    }


# --- parse_method_signature ---


class TestParseMethodSignature:
    def test_full_signature(self):
        result = parse_method_signature(SIG_A)
        assert result["class"] == "com.example.app.OrderService"
        assert result["method"] == "processOrder"
        assert result["return_type"] == "java.lang.String"
        assert result["param_types"] == ("int",)

    def test_void_no_params(self):
        sig = "<com.example.Svc: void handle()>"
        result = parse_method_signature(sig)
        assert result["return_type"] == "void"
        assert result["param_types"] == ()

    def test_multiple_params(self):
        sig = "<com.example.Svc: void process(int, java.lang.String, boolean)>"
        result = parse_method_signature(sig)
        assert result["param_types"] == ("int", "java.lang.String", "boolean")


# --- extract_cfg ---


class TestExtractCfg:
    def test_extracts_blocks(self):
        result = extract_cfg(_minimal_cfg_json())
        block_ids = [b.block_id for b in result.cfg.blocks]
        assert "B0" in block_ids
        assert "B1" in block_ids
        assert "B2" in block_ids

    def test_extracts_edges(self):
        result = extract_cfg(_minimal_cfg_json())
        edges = result.cfg.edges
        unconditional = [e for e in edges if e.edge_type == EdgeType.UNCONDITIONAL]
        true_edges = [e for e in edges if e.edge_type == EdgeType.TRUE]
        assert len(unconditional) == 1
        assert len(true_edges) == 1
        assert unconditional[0].from_block == "B0"
        assert unconditional[0].to_block == "B1"

    def test_extracts_traps(self):
        result = extract_cfg(_minimal_cfg_json())
        traps = result.cfg.traps
        assert len(traps) == 1
        assert traps[0].exception_type == "java.lang.Exception"
        assert "B0" in traps[0].covered_blocks

    def test_registers_root_method(self):
        result = extract_cfg(_minimal_cfg_json())
        method_sigs = {m.signature for m in result.registry.methods}
        assert SIG_A in method_sigs

    def test_registers_classes(self):
        result = extract_cfg(_minimal_cfg_json())
        class_fqcns = {c.fqcn for c in result.registry.classes}
        assert "com.example.app.OrderService" in class_fqcns

    def test_marks_entry_point(self):
        result = extract_cfg(_minimal_cfg_json())
        entry_method_ids = result.registry.entry_points
        assert len(entry_method_ids) == 1

    def test_children_with_ref_expand(self):
        result = extract_cfg(_cfg_with_children_json())
        method_sigs = {m.signature for m in result.registry.methods}
        assert SIG_A in method_sigs
        assert SIG_B in method_sigs

    def test_calls_from_children(self):
        result = extract_cfg(_cfg_with_children_json())
        call_targets = {c.callee_method_id for c in result.calls}
        # There should be a calls fact for the child
        assert len(result.calls) >= 1


# --- extract_ddg ---


class TestExtractDdg:
    def test_extracts_identity_stmts(self):
        result = extract_ddg(_minimal_ddg_json())
        identities = [s for s in result.ddg.statements if isinstance(s, IdentityStmt)]
        assert len(identities) >= 1
        assert identities[0].var == "i0" or identities[0].var == "r0"

    def test_extracts_local_dataflow(self):
        result = extract_ddg(_minimal_ddg_json())
        local_flows = [e for e in result.ddg.dataflow_edges if e.kind == FlowKind.LOCAL]
        assert len(local_flows) == 2

    def test_extracts_param_dataflow(self):
        result = extract_ddg(_minimal_ddg_json())
        param_flows = [e for e in result.ddg.dataflow_edges if e.kind == FlowKind.PARAM]
        assert len(param_flows) == 1

    def test_extracts_heap_flow(self):
        result = extract_ddg(_ddg_with_heap_json())
        heap_flows = result.ddg.heap_flow_edges
        assert len(heap_flows) == 1

    def test_registers_methods_from_calltree(self):
        result = extract_ddg(_minimal_ddg_json())
        method_sigs = {m.signature for m in result.registry.methods}
        assert SIG_A in method_sigs
        assert SIG_B in method_sigs

    def test_registers_field_from_heap_edge(self):
        result = extract_ddg(_ddg_with_heap_json())
        field_sigs = {f.signature for f in result.registry.fields}
        assert "<com.example.app.OrderService: int count>" in field_sigs

    def test_return_stmt_extracted(self):
        result = extract_ddg(_minimal_ddg_json())
        returns = [s for s in result.ddg.statements if isinstance(s, ReturnExprStmt)]
        assert len(returns) >= 1

    def test_invoke_stmt_extracted(self):
        result = extract_ddg(_minimal_ddg_json())
        invokes = [s for s in result.ddg.statements if isinstance(s, InvokeStmt)]
        assert len(invokes) >= 1

    def test_caughtexception_without_type(self):
        result = extract_ddg(_ddg_with_caughtexception_json())
        identities = [s for s in result.ddg.statements if isinstance(s, IdentityStmt)]
        assert len(identities) == 1
        assert identities[0].var == "$stack57"
        assert identities[0].param_index == -2


# --- extract_combined ---


class TestExtractCombined:
    def test_merges_registries(self):
        cfg_json = _cfg_with_children_json()
        ddg_json = _minimal_ddg_json()
        result = extract_combined(cfg_json, ddg_json)
        method_sigs = {m.signature for m in result.registry.methods}
        assert SIG_A in method_sigs
        assert SIG_B in method_sigs

    def test_has_both_cfg_and_ddg(self):
        cfg_json = _minimal_cfg_json()
        ddg_json = _minimal_ddg_json()
        result = extract_combined(cfg_json, ddg_json)
        assert len(result.cfg.blocks) > 0
        assert len(result.ddg.statements) > 0

    def test_entry_point_set(self):
        cfg_json = _minimal_cfg_json()
        ddg_json = _minimal_ddg_json()
        result = extract_combined(cfg_json, ddg_json)
        assert len(result.registry.entry_points) == 1

    def test_does_not_mutate_input(self):
        import copy

        cfg_json = _minimal_cfg_json()
        ddg_json = _minimal_ddg_json()
        cfg_copy = copy.deepcopy(cfg_json)
        ddg_copy = copy.deepcopy(ddg_json)
        extract_combined(cfg_json, ddg_json)
        assert cfg_json == cfg_copy
        assert ddg_json == ddg_copy


# --- Type Tree Extraction ---


def _ddg_with_type_trees_json():
    """DDG JSON with structured type trees in calltree nodes."""
    return {
        "metadata": {"root": SIG_A, "tool": "ddg-inter-cfg"},
        "calltree": {
            "nodes": [
                {
                    "id": SIG_A,
                    "class_name": "com.example.app.OrderService",
                    "method_name": "processOrder",
                    "return_type": {
                        "kind": "parameterized",
                        "raw_type": "java.util.List",
                        "args": [{"kind": "class", "fqcn": "java.lang.String"}],
                    },
                    "param_types": [{"kind": "class", "fqcn": "int"}],
                },
                {
                    "id": SIG_B,
                    "class_name": "com.example.app.OrderRepository",
                    "method_name": "findAll",
                    "return_type": {
                        "kind": "parameterized",
                        "raw_type": "java.util.List",
                        "args": [{"kind": "class", "fqcn": "java.lang.String"}],
                    },
                    "param_types": [],
                },
            ],
            "edges": [{"from": SIG_A, "to": SIG_B}],
        },
        "ddg": {
            "nodes": [
                {
                    "id": f"{SIG_A}#s0",
                    "method": SIG_A,
                    "stmt_id": "s0",
                    "stmt": "i0 := @parameter0: int",
                    "line": -1,
                    "kind": "IDENTITY",
                    "call": {},
                },
                {
                    "id": f"{SIG_A}#s1",
                    "method": SIG_A,
                    "stmt_id": "s1",
                    "stmt": "return x",
                    "line": 20,
                    "kind": "RETURN",
                    "call": {},
                },
            ],
            "edges": [
                {
                    "from": f"{SIG_A}#s0",
                    "to": f"{SIG_A}#s1",
                    "edge_info": {"kind": "LOCAL"},
                },
            ],
        },
        "field_types": {},
    }


class TestTypeTreeExtraction:
    def test_extracts_type_nodes_from_calltree(self):
        result = extract_ddg(_ddg_with_type_trees_json())
        type_kinds = {t.kind for t in result.registry.types}
        assert TypeKind.PARAMETERIZED in type_kinds
        assert TypeKind.CLASS in type_kinds

    def test_extracts_type_args_for_parameterized(self):
        result = extract_ddg(_ddg_with_type_trees_json())
        # List<String> should have one type_arg
        parameterized_types = [
            t for t in result.registry.types if t.kind == TypeKind.PARAMETERIZED
        ]
        assert len(parameterized_types) >= 1
        list_type = [t for t in parameterized_types if t.raw_name == "java.util.List"]
        assert len(list_type) == 1
        # type_arg linking List to String
        list_args = [
            a for a in result.registry.type_args if a.parent_type_id == list_type[0].id
        ]
        assert len(list_args) == 1
        assert list_args[0].index == 0
        # The child should be a class type for String
        string_types = [
            t
            for t in result.registry.types
            if t.raw_name == "java.lang.String" and t.kind == TypeKind.CLASS
        ]
        assert len(string_types) == 1
        assert list_args[0].child_type_id == string_types[0].id

    def test_deduplicates_identical_type_trees(self):
        """Both methods return List<String> — should share the same type nodes."""
        result = extract_ddg(_ddg_with_type_trees_json())
        list_types = [
            t
            for t in result.registry.types
            if t.raw_name == "java.util.List" and t.kind == TypeKind.PARAMETERIZED
        ]
        # Only one List<String> type node despite two methods returning it
        assert len(list_types) == 1

    def test_method_return_type_id_references_type_node(self):
        result = extract_ddg(_ddg_with_type_trees_json())
        type_ids = {t.id for t in result.registry.types}
        for method in result.registry.methods:
            assert method.return_type_id in type_ids

    def test_method_param_type_ids_reference_type_nodes(self):
        result = extract_ddg(_ddg_with_type_trees_json())
        type_ids = {t.id for t in result.registry.types}
        for method in result.registry.methods:
            for pid in method.param_type_ids:
                assert pid in type_ids

    def test_erased_fallback_when_no_type_trees(self):
        """Calltree nodes without type trees should produce leaf class type nodes."""
        result = extract_ddg(_minimal_ddg_json())
        # Methods should still have return_type_id and param_type_ids
        type_ids = {t.id for t in result.registry.types}
        for method in result.registry.methods:
            assert method.return_type_id in type_ids
            for pid in method.param_type_ids:
                assert pid in type_ids
        # All fallback types should be CLASS kind (erased)
        assert all(t.kind == TypeKind.CLASS for t in result.registry.types)

    def test_field_type_id_references_type_node(self):
        """Fields from heap edges should get type IDs from field_types map or erased fallback."""
        ddg = _ddg_with_heap_json()
        # Add field_types to the DDG JSON
        ddg["field_types"] = {
            "<com.example.app.OrderService: int count>": {
                "kind": "class",
                "fqcn": "int",
            }
        }
        result = extract_ddg(ddg)
        type_ids = {t.id for t in result.registry.types}
        for field in result.registry.fields:
            assert field.field_type_id in type_ids


# --- AST Tests ---


def _minimal_ast_json():
    """Minimal AST JSON with one class, one method, one for_loop."""
    return {
        "classes": [
            {
                "class_name": "com.example.Foo",
                "source_file": "Foo.java",
                "scoped_by_calltree": True,
                "nodes": [
                    {
                        "id": "n0",
                        "kind": "class",
                        "parent": "",
                        "start_line": 1,
                        "end_line": 20,
                        "text": "",
                        "children": ["n1"],
                    },
                    {
                        "id": "n1",
                        "kind": "method_declaration",
                        "parent": "n0",
                        "start_line": 3,
                        "end_line": 18,
                        "text": "",
                        "children": ["n2"],
                    },
                    {
                        "id": "n2",
                        "kind": "for_loop",
                        "parent": "n1",
                        "start_line": 5,
                        "end_line": 10,
                        "text": "int i = 0; i < 10; i++",
                        "children": [],
                    },
                ],
                "declarations": {
                    "fields": [{"name": "count", "type": "int", "line": 2}],
                    "methods": [
                        {
                            "name": "process",
                            "return_type": "void",
                            "start_line": 3,
                            "end_line": 18,
                            "params": [
                                {"index": 0, "name": "x", "type": "int", "line": 3}
                            ],
                        },
                    ],
                    "local_vars": [
                        {"method": "process", "name": "i", "type": "int", "line": 5}
                    ],
                },
                "imports": [{"name": "java.util.List", "static": False}],
            },
        ],
        "metadata": {
            "source_dir": "/src",
            "calltree_classes": 1,
            "transitive_classes": 0,
            "total_classes": 1,
            "tool": "ast-emit",
            "version": "0.1.0",
        },
    }


class TestExtractAstFacts:
    def test_produces_ast_facts(self):
        result = extract_ast_facts(_minimal_ast_json())
        assert isinstance(result, AstFacts)

    def test_node_facts_assigned_a_prefix_ids(self):
        result = extract_ast_facts(_minimal_ast_json())
        node_ids = [n.node_id for n in result.nodes]
        assert all(nid.startswith("a") for nid in node_ids)

    def test_three_nodes(self):
        result = extract_ast_facts(_minimal_ast_json())
        assert len(result.nodes) == 3

    def test_node_kinds(self):
        result = extract_ast_facts(_minimal_ast_json())
        kinds = [n.kind for n in result.nodes]
        assert "class" in kinds
        assert "method_declaration" in kinds
        assert "for_loop" in kinds

    def test_node_text_for_loop(self):
        result = extract_ast_facts(_minimal_ast_json())
        texts = {t.text for t in result.node_texts}
        assert "int i = 0; i < 10; i++" in texts

    def test_child_facts(self):
        result = extract_ast_facts(_minimal_ast_json())
        assert len(result.children) == 2  # class→method, method→for

    def test_field_decl(self):
        result = extract_ast_facts(_minimal_ast_json())
        assert len(result.field_decls) == 1
        assert result.field_decls[0].field_name == "count"

    def test_method_decl(self):
        result = extract_ast_facts(_minimal_ast_json())
        assert len(result.method_decls) == 1
        assert result.method_decls[0].name == "process"

    def test_param_decl(self):
        result = extract_ast_facts(_minimal_ast_json())
        assert len(result.param_decls) == 1
        assert result.param_decls[0].param_name == "x"

    def test_local_var_decl(self):
        result = extract_ast_facts(_minimal_ast_json())
        assert len(result.local_var_decls) == 1
        assert result.local_var_decls[0].var_name == "i"

    def test_import_fact(self):
        result = extract_ast_facts(_minimal_ast_json())
        assert len(result.imports) == 1
        assert result.imports[0].imported_name == "java.util.List"
        assert result.imports[0].is_static is False

    def test_parent_remapped_to_a_ids(self):
        result = extract_ast_facts(_minimal_ast_json())
        method_node = [n for n in result.nodes if n.kind == "method_declaration"][0]
        class_node = [n for n in result.nodes if n.kind == "class"][0]
        assert method_node.parent_id == class_node.node_id


class TestExtractCombinedWithAst:
    def test_backward_compatible_without_ast(self):
        """extract_combined still works when ast_json is not provided."""
        result = extract_combined(_minimal_cfg_json(), _minimal_ddg_json())
        assert len(result.ast.nodes) == 0  # empty AST facts
