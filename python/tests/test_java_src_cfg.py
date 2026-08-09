"""Tests for java_src_cfg: tree-sitter-based intraprocedural CFG builder."""

from collections import Counter

import pytest
import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

from org.mojo.tools.java_src_cfg import (
    CfgBlock,
    CfgConstruct,
    CfgEdge,
    MethodCfg,
    _BuildContext,
    _Builder,
    _block_children,
    _build_condition,
    _build_stmts,
    _body_stmts,
    _find_all_methods,
    _find_method,
    _stmt_text,
    build_method_cfg,
    cfg_to_json,
    find_method_overload_lines,
    find_method_param_types,
)

# ── helpers ───────────────────────────────────────────────────────────────────

JAVA_LANGUAGE = Language(tsjava.language())


def _parse(src: str):
    return Parser(JAVA_LANGUAGE).parse(src.encode())


# ── _Builder ──────────────────────────────────────────────────────────────────


class TestBuilder:
    def test_new_block_increments_id(self):
        b = _Builder()
        assert b.new_block() == "B0"
        assert b.new_block() == "B1"

    def test_add_stmt_appears_in_block(self):
        b = _Builder()
        bid = b.new_block()
        b.add_stmt(bid, 5, "foo()")
        cfg = b.to_cfg("C", "m")
        assert cfg.blocks[0].stmts == ({"line": 5, "endLine": 5, "text": "foo()"},)

    def test_add_edge_unlabelled(self):
        b = _Builder()
        b0, b1 = b.new_block(), b.new_block()
        b.add_edge(b0, b1)
        cfg = b.to_cfg("C", "m")
        assert CfgEdge(b0, b1, "") in cfg.edges

    def test_add_edge_labelled(self):
        b = _Builder()
        b0, b1 = b.new_block(), b.new_block()
        b.add_edge(b0, b1, "T")
        cfg = b.to_cfg("C", "m")
        assert CfgEdge(b0, b1, "T") in cfg.edges

    def test_to_cfg_preserves_class_method(self):
        b = _Builder()
        cfg = b.to_cfg("com.example.Foo", "bar")
        assert cfg.class_name == "com.example.Foo"
        assert cfg.method_name == "bar"

    def test_empty_builder_has_no_blocks_or_edges(self):
        b = _Builder()
        cfg = b.to_cfg("C", "m")
        assert cfg.blocks == ()
        assert cfg.edges == ()

    def test_reserve_block_not_in_order(self):
        b = _Builder()
        bid = b.reserve_block()
        cfg = b.to_cfg("C", "m")
        assert bid == "B0"
        assert len(cfg.blocks) == 0  # reserved block not yet in order

    def test_register_block_adds_after_existing_blocks(self):
        b = _Builder()
        b1 = b.new_block()
        reserved = b.reserve_block()
        b.register_block(reserved)
        cfg = b.to_cfg("C", "m")
        assert [bl.id for bl in cfg.blocks] == [b1, reserved]


# ── _find_method ──────────────────────────────────────────────────────────────


class TestFindMethod:
    _SRC = """\
public class Foo {
    public void alpha() { int x = 1; }
    public void beta()  { int y = 2; }
}"""

    def test_finds_named_method(self):
        tree = _parse(self._SRC)
        node = _find_method(tree.root_node, "alpha")
        assert node is not None
        assert node.type == "method_declaration"

    def test_returns_none_for_unknown_method(self):
        tree = _parse(self._SRC)
        assert _find_method(tree.root_node, "gamma") is None

    def test_finds_second_method(self):
        tree = _parse(self._SRC)
        node = _find_method(tree.root_node, "beta")
        assert node is not None
        assert node.type == "method_declaration"


# ── _stmt_text ────────────────────────────────────────────────────────────────


class TestStmtText:
    def test_truncates_long_first_line_to_80_chars(self):
        src = b"x" * 100 + b";\n"
        tree = _parse(("class C { void m() { " + "x" * 100 + "; } }"))
        # _stmt_text on the root node; we just need ANY node with long text
        b = _Builder()
        bid = b.new_block()
        b.add_stmt(bid, 1, _stmt_text(tree.root_node, src))
        cfg = b.to_cfg("C", "m")
        assert len(cfg.blocks[0].stmts[0]["text"]) <= 80

    def test_returns_first_line_only(self):
        src = b"foo();\nbar();\n"
        tree = _parse("class C { void m() { foo(); } }")
        text = _stmt_text(tree.root_node, src)
        assert "\n" not in text


# ── build_method_cfg: sequential ─────────────────────────────────────────────


class TestSequential:
    _SRC = """\
public class Seq {
    public void run() {
        int x = 1;
        foo();
        bar();
    }
}"""

    def test_has_one_block(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, self._SRC.encode(), "Seq", "run")
        assert len(cfg.blocks) == 1

    def test_block_has_three_stmts(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, self._SRC.encode(), "Seq", "run")
        assert len(cfg.blocks[0].stmts) == 3

    def test_no_edges(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, self._SRC.encode(), "Seq", "run")
        assert cfg.edges == ()

    def test_stmts_have_correct_lines(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, self._SRC.encode(), "Seq", "run")
        lines = [s["line"] for s in cfg.blocks[0].stmts]
        assert lines == [3, 4, 5]

    def test_class_and_method_name_preserved(self):
        tree = _parse(self._SRC)
        cfg = build_method_cfg(tree.root_node, self._SRC.encode(), "Seq", "run")
        assert cfg.class_name == "Seq"
        assert cfg.method_name == "run"


# ── cfg_to_json ───────────────────────────────────────────────────────────────


class TestCfgToJson:
    def test_output_has_trace_key(self):
        b = _Builder()
        bid = b.new_block()
        b.add_stmt(bid, 1, "x = 1")
        cfg = b.to_cfg("Foo", "bar")
        result = cfg_to_json(cfg)
        assert "trace" in result

    def test_trace_has_required_fields(self):
        b = _Builder()
        cfg = b.to_cfg("Foo", "bar")
        trace = cfg_to_json(cfg)["trace"]
        assert trace["class"] == "Foo"
        assert trace["method"] == "bar"
        assert trace["traps"] == []
        assert trace["children"] == []

    def test_edge_label_included_when_present(self):
        b = _Builder()
        b0, b1 = b.new_block(), b.new_block()
        b.add_edge(b0, b1, "T")
        cfg = b.to_cfg("C", "m")
        edges = cfg_to_json(cfg)["trace"]["edges"]
        assert edges[0]["label"] == "T"

    def test_edge_label_omitted_when_empty(self):
        b = _Builder()
        b0, b1 = b.new_block(), b.new_block()
        b.add_edge(b0, b1)
        cfg = b.to_cfg("C", "m")
        edges = cfg_to_json(cfg)["trace"]["edges"]
        assert "label" not in edges[0]


# ── build_method_cfg: if/else ─────────────────────────────────────────────────


class TestIf:
    _IF_ONLY = """\
public class Cond {
    public void check(boolean flag) {
        log();
        if (flag) {
            doTrue();
        }
        done();
    }
}"""

    _IF_ELSE = """\
public class Cond2 {
    public void decide(boolean x) {
        if (x) {
            yes();
        } else {
            no();
        }
        after();
    }
}"""

    def test_if_only_has_t_and_f_edges(self):
        tree = _parse(self._IF_ONLY)
        cfg = build_method_cfg(tree.root_node, self._IF_ONLY.encode(), "Cond", "check")
        labels = {e.label for e in cfg.edges}
        assert "T" in labels
        assert "F" in labels

    def test_if_only_t_and_f_leave_same_block(self):
        tree = _parse(self._IF_ONLY)
        cfg = build_method_cfg(tree.root_node, self._IF_ONLY.encode(), "Cond", "check")
        from_t = {e.from_id for e in cfg.edges if e.label == "T"}
        from_f = {e.from_id for e in cfg.edges if e.label == "F"}
        assert from_t == from_f

    def test_if_else_has_t_and_f_edges(self):
        tree = _parse(self._IF_ELSE)
        cfg = build_method_cfg(
            tree.root_node, self._IF_ELSE.encode(), "Cond2", "decide"
        )
        labels = {e.label for e in cfg.edges}
        assert "T" in labels
        assert "F" in labels

    def test_if_else_branches_converge_to_join(self):
        tree = _parse(self._IF_ELSE)
        cfg = build_method_cfg(
            tree.root_node, self._IF_ELSE.encode(), "Cond2", "decide"
        )
        incoming: dict[str, list[str]] = {}
        for e in cfg.edges:
            incoming.setdefault(e.to_id, []).append(e.from_id)
        join_blocks = [bid for bid, srcs in incoming.items() if len(srcs) >= 2]
        assert len(join_blocks) >= 1

    def test_if_else_after_stmt_appears(self):
        tree = _parse(self._IF_ELSE)
        cfg = build_method_cfg(
            tree.root_node, self._IF_ELSE.encode(), "Cond2", "decide"
        )
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)


# ── build_method_cfg: loops ───────────────────────────────────────────────────


class TestLoops:
    _WHILE = """\
public class Loop {
    public void run(int n) {
        int i = 0;
        while (i < n) {
            process(i);
            i++;
        }
        done();
    }
}"""

    _FOR = """\
public class ForLoop {
    public void iterate(List<String> items) {
        for (String item : items) {
            handle(item);
        }
        finish();
    }
}"""

    _BREAK = """\
public class Brk {
    public void search(int n) {
        int i = 0;
        while (i < n) {
            if (found(i)) {
                break;
            }
            i++;
        }
        after();
    }
}"""

    _NESTED = """\
public class Nested {
    public void run(boolean a, int n) {
        if (a) {
            while (n > 0) {
                n--;
            }
        }
        done();
    }
}"""

    def test_while_has_back_edge(self):
        tree = _parse(self._WHILE)
        cfg = build_method_cfg(tree.root_node, self._WHILE.encode(), "Loop", "run")
        block_index = {b.id: i for i, b in enumerate(cfg.blocks)}
        back_edges = [
            e
            for e in cfg.edges
            if e.from_id in block_index
            and e.to_id in block_index
            and block_index[e.from_id] > block_index[e.to_id]
        ]
        assert len(back_edges) >= 1

    def test_while_has_t_and_f_edges(self):
        tree = _parse(self._WHILE)
        cfg = build_method_cfg(tree.root_node, self._WHILE.encode(), "Loop", "run")
        labels = {e.label for e in cfg.edges}
        assert "T" in labels
        assert "F" in labels

    def test_while_done_appears_after_loop(self):
        tree = _parse(self._WHILE)
        cfg = build_method_cfg(tree.root_node, self._WHILE.encode(), "Loop", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("done" in t for t in all_texts)

    def test_enhanced_for_has_back_edge(self):
        tree = _parse(self._FOR)
        cfg = build_method_cfg(tree.root_node, self._FOR.encode(), "ForLoop", "iterate")
        block_index = {b.id: i for i, b in enumerate(cfg.blocks)}
        back_edges = [
            e
            for e in cfg.edges
            if e.from_id in block_index
            and e.to_id in block_index
            and block_index[e.from_id] > block_index[e.to_id]
        ]
        assert len(back_edges) >= 1

    def test_while_inside_if_after_block_ordered_after_body(self):
        """The F-exit block of a while loop nested inside an if branch must
        appear after the loop body in block order (not before the header)."""
        tree = _parse(self._NESTED)
        cfg = build_method_cfg(tree.root_node, self._NESTED.encode(), "Nested", "run")
        block_index = {b.id: i for i, b in enumerate(cfg.blocks)}
        header_id = next(
            b.id for b in cfg.blocks if any("n > 0" in s["text"] for s in b.stmts)
        )
        body_id = next(
            e.to_id for e in cfg.edges if e.from_id == header_id and e.label == "T"
        )
        after_id = next(
            e.to_id for e in cfg.edges if e.from_id == header_id and e.label == "F"
        )
        assert block_index[after_id] > block_index[body_id]

    def test_while_inside_if_done_stmt_appears(self):
        tree = _parse(self._NESTED)
        cfg = build_method_cfg(tree.root_node, self._NESTED.encode(), "Nested", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("done" in t for t in all_texts)

    def test_break_wires_to_after_loop(self):
        tree = _parse(self._BREAK)
        cfg = build_method_cfg(tree.root_node, self._BREAK.encode(), "Brk", "search")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)


# ── build_method_cfg: try/catch/finally ───────────────────────────────────────


class TestTryCatch:
    _TRY_CATCH = """\
public class Svc {
    public void handle() {
        prepare();
        try {
            risky();
        } catch (IOException e) {
            recover();
        }
        done();
    }
}"""

    _TRY_FINALLY = """\
public class Svc2 {
    public void run() {
        try {
            work();
        } finally {
            cleanup();
        }
        after();
    }
}"""

    _RETURN_MIDDLE = """\
public class Guard {
    public String get(boolean ok) {
        if (!ok) {
            return null;
        }
        return compute();
    }
}"""

    def test_try_catch_has_catch_edge(self):
        tree = _parse(self._TRY_CATCH)
        cfg = build_method_cfg(
            tree.root_node, self._TRY_CATCH.encode(), "Svc", "handle"
        )
        catch_edges = [e for e in cfg.edges if e.label.startswith("catch:")]
        assert len(catch_edges) == 1

    def test_try_catch_label_contains_exception_type(self):
        tree = _parse(self._TRY_CATCH)
        cfg = build_method_cfg(
            tree.root_node, self._TRY_CATCH.encode(), "Svc", "handle"
        )
        catch_edges = [e for e in cfg.edges if e.label.startswith("catch:")]
        assert "IOException" in catch_edges[0].label

    def test_try_catch_done_appears(self):
        tree = _parse(self._TRY_CATCH)
        cfg = build_method_cfg(
            tree.root_node, self._TRY_CATCH.encode(), "Svc", "handle"
        )
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("done" in t for t in all_texts)

    def test_try_finally_cleanup_appears(self):
        tree = _parse(self._TRY_FINALLY)
        cfg = build_method_cfg(
            tree.root_node, self._TRY_FINALLY.encode(), "Svc2", "run"
        )
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("cleanup" in t for t in all_texts)

    def test_try_finally_after_appears(self):
        tree = _parse(self._TRY_FINALLY)
        cfg = build_method_cfg(
            tree.root_node, self._TRY_FINALLY.encode(), "Svc2", "run"
        )
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)

    def test_return_in_middle_produces_two_return_stmts(self):
        tree = _parse(self._RETURN_MIDDLE)
        cfg = build_method_cfg(
            tree.root_node, self._RETURN_MIDDLE.encode(), "Guard", "get"
        )
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        return_texts = [t for t in all_texts if "return" in t]
        assert len(return_texts) == 2

    def test_does_not_mutate_source_bytes(self):
        src = self._TRY_CATCH.encode()
        original = bytes(src)
        tree = _parse(self._TRY_CATCH)
        build_method_cfg(tree.root_node, src, "Svc", "handle")
        assert src == original


# ── build_method_cfg: switch ──────────────────────────────────────────────────


class TestSwitch:
    _SWITCH = """\
public class Sw {
    public void run(int x) {
        switch (x) {
            case 1:
                doA();
                break;
            case 2:
                doB();
                break;
            default:
                doC();
        }
        after();
    }
}"""

    _FALL_THROUGH = """\
public class SwFall {
    public void run(int x) {
        switch (x) {
            case 1:
                doA();
            case 2:
                doB();
                break;
        }
        after();
    }
}"""

    _SWITCH_IN_LOOP = """\
public class SwInLoop {
    public void run(int[] arr) {
        for (int x : arr) {
            switch (x) {
                case 1:
                    doA();
                    break;
            }
        }
        after();
    }
}"""

    def _cfg(self, src, cls, method):
        tree = _parse(src)
        return build_method_cfg(tree.root_node, src.encode(), cls, method)

    def test_switch_condition_block_present(self):
        cfg = self._cfg(self._SWITCH, "Sw", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("switch" in t for t in all_texts)

    def test_switch_has_case_labelled_edges(self):
        cfg = self._cfg(self._SWITCH, "Sw", "run")
        labels = {e.label for e in cfg.edges}
        assert any("case 1" in l for l in labels)
        assert any("case 2" in l for l in labels)

    def test_switch_has_default_labelled_edge(self):
        cfg = self._cfg(self._SWITCH, "Sw", "run")
        labels = {e.label for e in cfg.edges}
        assert any("default" in l for l in labels)

    def test_switch_case_edges_all_leave_same_condition_block(self):
        cfg = self._cfg(self._SWITCH, "Sw", "run")
        # All case/default edges must share a single source (the condition block)
        case_edges = [e for e in cfg.edges if e.label and e.label not in ("T", "F")]
        sources = {e.from_id for e in case_edges}
        assert len(sources) == 1

    def test_switch_post_switch_stmt_appears(self):
        cfg = self._cfg(self._SWITCH, "Sw", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)

    def test_switch_after_block_reachable_from_all_cases(self):
        cfg = self._cfg(self._SWITCH, "Sw", "run")
        # Find the block containing "after()"
        after_block = next(
            b.id for b in cfg.blocks if any("after" in s["text"] for s in b.stmts)
        )
        incoming = {e.from_id for e in cfg.edges if e.to_id == after_block}
        # All three cases + default should eventually reach after
        assert len(incoming) >= 2

    def test_fall_through_edge_connects_cases(self):
        cfg = self._cfg(self._FALL_THROUGH, "SwFall", "run")
        # case 1 has no break so there must be an edge from its body into case 2's entry
        # Verify by checking that some block containing "doA" has an outgoing edge
        # to a block containing "doB"
        doA_block = next(
            b.id for b in cfg.blocks if any("doA" in s["text"] for s in b.stmts)
        )
        doB_block = next(
            b.id for b in cfg.blocks if any("doB" in s["text"] for s in b.stmts)
        )
        assert any(e.from_id == doA_block and e.to_id == doB_block for e in cfg.edges)

    def test_switch_break_in_loop_does_not_exit_loop(self):
        # break inside switch must exit the switch, not the enclosing for loop
        # "after()" must still appear (loop completes normally)
        cfg = self._cfg(self._SWITCH_IN_LOOP, "SwInLoop", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)


def test_build_method_cfg_raises_for_unknown_method():
    tree = _parse("public class X { void foo() {} }")
    with pytest.raises(ValueError, match="Method not found"):
        build_method_cfg(tree.root_node, b"", "X", "missing")


# ── build_method_cfg: do-while ────────────────────────────────────────────────


class TestDoWhile:
    _DO_WHILE = """\
public class DoLoop {
    public void run(int n) {
        int i = 0;
        do {
            process(i);
            i++;
        } while (i < n);
        done();
    }
}"""

    _DO_WHILE_BREAK = """\
public class DoBreak {
    public void run(int n) {
        int i = 0;
        do {
            if (found(i)) {
                break;
            }
            i++;
        } while (i < n);
        after();
    }
}"""

    _DO_WHILE_CONTINUE = """\
public class DoCont {
    public void run(int n) {
        int i = 0;
        do {
            if (skip(i)) {
                continue;
            }
            process(i);
            i++;
        } while (i < n);
        after();
    }
}"""

    def _cfg(self, src, cls, method):
        tree = _parse(src)
        return build_method_cfg(tree.root_node, src.encode(), cls, method)

    def test_do_while_has_back_edge(self):
        """Condition block must have a back edge to the body (not to itself)."""
        cfg = self._cfg(self._DO_WHILE, "DoLoop", "run")
        block_index = {b.id: i for i, b in enumerate(cfg.blocks)}
        back_edges = [
            e for e in cfg.edges if block_index[e.from_id] > block_index[e.to_id]
        ]
        assert len(back_edges) >= 1

    def test_do_while_condition_has_t_and_f_edges(self):
        cfg = self._cfg(self._DO_WHILE, "DoLoop", "run")
        labels = {e.label for e in cfg.edges}
        assert "T" in labels
        assert "F" in labels

    def test_do_while_body_block_before_condition_block(self):
        """Body must appear before condition in block order (body-first semantics)."""
        cfg = self._cfg(self._DO_WHILE, "DoLoop", "run")
        block_index = {b.id: i for i, b in enumerate(cfg.blocks)}
        cond_block = next(
            b.id for b in cfg.blocks if any("i < n" in s["text"] for s in b.stmts)
        )
        body_block = next(
            b.id for b in cfg.blocks if any("process" in s["text"] for s in b.stmts)
        )
        assert block_index[body_block] < block_index[cond_block]

    def test_do_while_t_edge_goes_back_to_body(self):
        """The T edge from the condition must point to the body entry (back edge)."""
        cfg = self._cfg(self._DO_WHILE, "DoLoop", "run")
        block_index = {b.id: i for i, b in enumerate(cfg.blocks)}
        t_edges = [e for e in cfg.edges if e.label == "T"]
        assert any(block_index[e.from_id] > block_index[e.to_id] for e in t_edges)

    def test_do_while_done_appears_after_loop(self):
        cfg = self._cfg(self._DO_WHILE, "DoLoop", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("done" in t for t in all_texts)

    def test_do_while_break_exits_to_after(self):
        cfg = self._cfg(self._DO_WHILE_BREAK, "DoBreak", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)

    def test_do_while_continue_reaches_condition(self):
        """continue inside do-while must reach the condition block, not re-enter body."""
        cfg = self._cfg(self._DO_WHILE_CONTINUE, "DoCont", "run")
        # process(i) must still appear — the continue skips it for that iteration
        # but after() must be reachable too
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)
        # The continue target must be the condition block, verified by checking
        # that the block containing "continue" has an edge to the condition block
        cont_block = next(
            (b.id for b in cfg.blocks if any("continue" in s["text"] for s in b.stmts)),
            None,
        )
        cond_block = next(
            b.id for b in cfg.blocks if any("i < n" in s["text"] for s in b.stmts)
        )
        assert cont_block is not None
        assert any(e.from_id == cont_block and e.to_id == cond_block for e in cfg.edges)


# ── build_method_cfg: switch arrow syntax ─────────────────────────────────────


class TestSwitchArrow:
    _SWITCH_ARROW = """\
public class SwArrow {
    public void run(int x) {
        switch (x) {
            case 1 -> doA();
            case 2 -> doB();
            default -> doC();
        }
        after();
    }
}"""

    _SWITCH_EXPR = """\
public class SwExpr {
    public String classify(int x) {
        String s = switch (x) {
            case 1 -> "one";
            case 2 -> "two";
            default -> "other";
        };
        return s;
    }
}"""

    _SWITCH_ARROW_BLOCK = """\
public class SwArrowBlock {
    public void run(int x) {
        switch (x) {
            case 1 -> { doA(); doB(); }
            default -> doC();
        }
        after();
    }
}"""

    def _cfg(self, src, cls, method):
        tree = _parse(src)
        return build_method_cfg(tree.root_node, src.encode(), cls, method)

    def test_switch_arrow_has_case_labelled_edges(self):
        cfg = self._cfg(self._SWITCH_ARROW, "SwArrow", "run")
        labels = {e.label for e in cfg.edges}
        assert any("case 1" in l for l in labels)
        assert any("case 2" in l for l in labels)

    def test_switch_arrow_has_default_labelled_edge(self):
        cfg = self._cfg(self._SWITCH_ARROW, "SwArrow", "run")
        labels = {e.label for e in cfg.edges}
        assert any("default" in l for l in labels)

    def test_switch_arrow_no_fallthrough(self):
        """Arrow cases must NOT have edges between them (no fall-through)."""
        cfg = self._cfg(self._SWITCH_ARROW, "SwArrow", "run")
        doA_block = next(
            (b.id for b in cfg.blocks if any("doA" in s["text"] for s in b.stmts)), None
        )
        doB_block = next(
            (b.id for b in cfg.blocks if any("doB" in s["text"] for s in b.stmts)), None
        )
        assert doA_block is not None and doB_block is not None
        assert not any(
            e.from_id == doA_block and e.to_id == doB_block for e in cfg.edges
        )

    def test_switch_arrow_after_stmt_appears(self):
        cfg = self._cfg(self._SWITCH_ARROW, "SwArrow", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("after" in t for t in all_texts)

    def test_switch_arrow_case_edges_leave_same_condition_block(self):
        cfg = self._cfg(self._SWITCH_ARROW, "SwArrow", "run")
        case_edges = [e for e in cfg.edges if e.label and e.label not in ("T", "F")]
        sources = {e.from_id for e in case_edges}
        assert len(sources) == 1

    def test_switch_expression_has_case_edges(self):
        cfg = self._cfg(self._SWITCH_EXPR, "SwExpr", "classify")
        labels = {e.label for e in cfg.edges}
        assert any("case 1" in l for l in labels)
        assert any("default" in l for l in labels)

    def test_switch_arrow_block_body_expanded(self):
        """A block body `case 1 -> { doA(); doB(); }` must have both stmts in the arm."""
        cfg = self._cfg(self._SWITCH_ARROW_BLOCK, "SwArrowBlock", "run")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("doA" in t for t in all_texts)
        assert any("doB" in t for t in all_texts)


# ── overload disambiguation ───────────────────────────────────────────────────

_OVERLOADED_SRC = """\
public class Svc {
    public void process(String s) {
        log(s);
    }
    public void process(int n) {
        count(n);
    }
    public void other() {
        noop();
    }
}"""


_CTORS_SRC = """\
public class Svc2 {
    public Svc2() {
        init();
    }
    public Svc2(int n) {
        initWithN(n);
    }
    public void helper() {
        noop();
    }
}"""


class TestFindAllMethodsConstructors:
    def test_finds_constructors_by_init_name(self):
        tree = _parse(_CTORS_SRC)
        nodes = _find_all_methods(tree.root_node, "<init>")
        assert len(nodes) == 2

    def test_constructor_nodes_have_correct_type(self):
        tree = _parse(_CTORS_SRC)
        nodes = _find_all_methods(tree.root_node, "<init>")
        assert all(n.type == "constructor_declaration" for n in nodes)

    def test_init_does_not_match_regular_methods(self):
        tree = _parse(_CTORS_SRC)
        nodes = _find_all_methods(tree.root_node, "<init>")
        assert not any(n.type == "method_declaration" for n in nodes)

    def test_overload_lines_for_ctors(self):
        tree = _parse(_CTORS_SRC)
        lines = find_method_overload_lines(tree.root_node, "<init>")
        assert len(lines) == 2
        assert 2 in lines  # Svc2()
        assert 5 in lines  # Svc2(int n)

    def test_build_cfg_for_first_ctor(self):
        tree = _parse(_CTORS_SRC)
        cfg = build_method_cfg(
            tree.root_node, _CTORS_SRC.encode(), "Svc2", "<init>", line_hint=2
        )
        stmts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("init" in t for t in stmts)
        assert not any("initWithN" in t for t in stmts)

    def test_build_cfg_for_second_ctor(self):
        tree = _parse(_CTORS_SRC)
        cfg = build_method_cfg(
            tree.root_node, _CTORS_SRC.encode(), "Svc2", "<init>", line_hint=5
        )
        stmts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("initWithN" in t for t in stmts)


class TestFindAllMethods:
    def test_finds_single_unique_method(self):
        tree = _parse(_OVERLOADED_SRC)
        nodes = _find_all_methods(tree.root_node, "other")
        assert len(nodes) == 1

    def test_finds_all_overloads(self):
        tree = _parse(_OVERLOADED_SRC)
        nodes = _find_all_methods(tree.root_node, "process")
        assert len(nodes) == 2

    def test_returns_empty_for_unknown_method(self):
        tree = _parse(_OVERLOADED_SRC)
        assert _find_all_methods(tree.root_node, "missing") == []

    def test_nodes_have_correct_type(self):
        tree = _parse(_OVERLOADED_SRC)
        nodes = _find_all_methods(tree.root_node, "process")
        assert all(n.type == "method_declaration" for n in nodes)


class TestFindMethodOverloadLines:
    def test_returns_sorted_start_lines_for_overloads(self):
        tree = _parse(_OVERLOADED_SRC)
        lines = find_method_overload_lines(tree.root_node, "process")
        assert lines == sorted(lines)
        assert len(lines) == 2

    def test_returns_single_line_for_unique_method(self):
        tree = _parse(_OVERLOADED_SRC)
        lines = find_method_overload_lines(tree.root_node, "other")
        assert len(lines) == 1

    def test_returns_empty_for_unknown_method(self):
        tree = _parse(_OVERLOADED_SRC)
        assert find_method_overload_lines(tree.root_node, "missing") == []

    def test_line_numbers_match_source(self):
        tree = _parse(_OVERLOADED_SRC)
        lines = find_method_overload_lines(tree.root_node, "process")
        # "process(String s)" starts at line 2, "process(int n)" starts at line 5
        assert 2 in lines
        assert 5 in lines


class TestBuildMethodCfgWithLineHint:
    def test_line_hint_selects_first_overload(self):
        tree = _parse(_OVERLOADED_SRC)
        cfg = build_method_cfg(
            tree.root_node, _OVERLOADED_SRC.encode(), "Svc", "process", line_hint=2
        )
        stmts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("log" in t for t in stmts)
        assert not any("count" in t for t in stmts)

    def test_line_hint_selects_second_overload(self):
        tree = _parse(_OVERLOADED_SRC)
        cfg = build_method_cfg(
            tree.root_node, _OVERLOADED_SRC.encode(), "Svc", "process", line_hint=5
        )
        stmts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("count" in t for t in stmts)
        assert not any("log" in t for t in stmts)

    def test_no_line_hint_on_real_overloads_raises(self):
        # Superseded by the fail-loud policy: silently picking the first overload hid bugs.
        tree = _parse(_OVERLOADED_SRC)
        with pytest.raises(ValueError, match="ambiguous"):
            build_method_cfg(tree.root_node, _OVERLOADED_SRC.encode(), "Svc", "process")


# ── labeled statements ────────────────────────────────────────────────────────


def _texts(cfg: MethodCfg) -> list[str]:
    return [s["text"] for b in cfg.blocks for s in b.stmts]


def _block_with(cfg: MethodCfg, needle: str) -> str:
    """ID of the (first) block containing a statement whose text contains needle."""
    return next(b.id for b in cfg.blocks if any(needle in s["text"] for s in b.stmts))


def _succ(cfg: MethodCfg, block_id: str, label: str) -> str:
    """Target of the single edge leaving block_id with the given label."""
    return next(
        e.to_id for e in cfg.edges if e.from_id == block_id and e.label == label
    )


def _reachable_from(cfg: MethodCfg, start: str) -> set[str]:
    """Block IDs reachable from start by following edges."""
    reached: set[str] = set()
    frontier = [start]
    while frontier:
        current = frontier.pop()
        for edge in [e for e in cfg.edges if e.from_id == current]:
            if edge.to_id not in reached:
                reached.add(edge.to_id)
                frontier.append(edge.to_id)
    return reached


class TestLabeledStatement:
    _LABELED_LOOP = """\
public class Lbl {
    public void scan(int n) {
        int total = 0;
        outer:
        for (int i = 0; i < n; i++) {
            for (int j = 0; j < n; j++) {
                if (bad(j)) {
                    break outer;
                }
                total += j;
            }
        }
        done();
    }
}"""

    _LABELED_CONTINUE = """\
public class LblCont {
    public void scan(int n) {
        outer:
        for (int i = 0; i < n; i++) {
            for (int j = 0; j < n; j++) {
                if (skip(j)) {
                    continue outer;
                }
                work(j);
            }
        }
        done();
    }
}"""

    _UNLABELED_INSIDE_LABELED = """\
public class LblInner {
    public void scan(int n) {
        outer:
        for (int i = 0; i < n; i++) {
            while (more(i)) {
                if (bad(i)) {
                    break;
                }
                work(i);
            }
        }
        done();
    }
}"""

    _LABELED_BLOCK = """\
public class LblBlk {
    public void run(int n) {
        blk: {
            setup();
            if (n < 0) {
                break blk;
            }
            work(n);
        }
        done();
    }
}"""

    _SHADOWED = """\
public class Shadow {
    public void scan(int n) {
        same:
        for (int i = 0; i < n; i++) {
            same:
            for (int j = 0; j < n; j++) {
                break same;
            }
            outerWork(i);
        }
        done();
    }
}"""

    def test_labeled_loop_body_statements_appear(self):
        tree = _parse(self._LABELED_LOOP)
        cfg = build_method_cfg(
            tree.root_node, self._LABELED_LOOP.encode(), "Lbl", "scan"
        )
        texts = _texts(cfg)
        assert any("total += j" in t for t in texts)
        assert any("bad(j)" in t for t in texts)

    def test_labeled_loop_produces_edges(self):
        tree = _parse(self._LABELED_LOOP)
        cfg = build_method_cfg(
            tree.root_node, self._LABELED_LOOP.encode(), "Lbl", "scan"
        )
        assert len(cfg.edges) > 0

    def test_labeled_loop_has_two_loop_headers(self):
        tree = _parse(self._LABELED_LOOP)
        cfg = build_method_cfg(
            tree.root_node, self._LABELED_LOOP.encode(), "Lbl", "scan"
        )
        headers = [
            b.id
            for b in cfg.blocks
            if any("i < n" in s["text"] or "j < n" in s["text"] for s in b.stmts)
        ]
        assert len(headers) == 2

    def test_break_label_targets_outer_loop_after_block(self):
        tree = _parse(self._LABELED_LOOP)
        cfg = build_method_cfg(
            tree.root_node, self._LABELED_LOOP.encode(), "Lbl", "scan"
        )
        outer_header = _block_with(cfg, "i < n")
        inner_header = _block_with(cfg, "j < n")
        outer_after = _succ(cfg, outer_header, "F")
        inner_after = _succ(cfg, inner_header, "F")
        brk = _block_with(cfg, "break outer")
        targets = {e.to_id for e in cfg.edges if e.from_id == brk}
        assert outer_after in targets
        assert inner_after not in targets

    def test_continue_label_targets_outer_loop_header(self):
        tree = _parse(self._LABELED_CONTINUE)
        cfg = build_method_cfg(
            tree.root_node, self._LABELED_CONTINUE.encode(), "LblCont", "scan"
        )
        outer_header = _block_with(cfg, "i < n")
        cont = _block_with(cfg, "continue outer")
        targets = {e.to_id for e in cfg.edges if e.from_id == cont}
        assert outer_header in targets

    def test_unlabeled_break_inside_labeled_loop_targets_innermost(self):
        tree = _parse(self._UNLABELED_INSIDE_LABELED)
        cfg = build_method_cfg(
            tree.root_node, self._UNLABELED_INSIDE_LABELED.encode(), "LblInner", "scan"
        )
        outer_header = _block_with(cfg, "i < n")
        inner_header = _block_with(cfg, "more(i)")
        outer_after = _succ(cfg, outer_header, "F")
        inner_after = _succ(cfg, inner_header, "F")
        brk = _block_with(cfg, "break;")
        targets = {e.to_id for e in cfg.edges if e.from_id == brk}
        assert inner_after in targets
        assert outer_after not in targets

    def test_labeled_block_body_statements_appear(self):
        tree = _parse(self._LABELED_BLOCK)
        cfg = build_method_cfg(
            tree.root_node, self._LABELED_BLOCK.encode(), "LblBlk", "run"
        )
        texts = _texts(cfg)
        assert any("setup()" in t for t in texts)
        assert any("work(n)" in t for t in texts)

    def test_break_from_labeled_block_reaches_done(self):
        tree = _parse(self._LABELED_BLOCK)
        cfg = build_method_cfg(
            tree.root_node, self._LABELED_BLOCK.encode(), "LblBlk", "run"
        )
        brk = _block_with(cfg, "break blk")
        # break blk exits the labeled block; done() must be reachable from it
        assert _block_with(cfg, "done()") in _reachable_from(cfg, brk)

    def test_long_label_is_not_truncated(self):
        """Declaration and jump sites must agree on the label text.

        _stmt_text truncates at 80 chars; if the declaration used it and the jump
        site did not, a >80-char label would silently lose its break edge.
        """
        name = "l" + "o" * 90 + "ng"
        src = f"""\
public class LongLbl {{
    public void scan(int n) {{
        {name}:
        for (int i = 0; i < n; i++) {{
            break {name};
        }}
        done();
    }}
}}"""
        tree = _parse(src)
        cfg = build_method_cfg(tree.root_node, src.encode(), "LongLbl", "scan")
        header = _block_with(cfg, "i < n")
        after = _succ(cfg, header, "F")
        brk = _block_with(cfg, "break l")
        assert after in {e.to_id for e in cfg.edges if e.from_id == brk}

    _DOUBLY_LABELED = """\
public class TwoLbl {
    public void scan(int n) {
        a:
        b:
        for (int i = 0; i < n; i++) {
            if (bad(i)) {
                break a;
            }
            work(i);
        }
        done();
    }
}"""

    def test_break_outer_of_doubly_labeled_loop_leaves_the_loop(self):
        """`a: b: for (...)` binds two distinct targets: `b` is the loop's exit,
        `a` is past the whole labelled statement. `break a` must not re-enter
        the loop."""
        tree = _parse(self._DOUBLY_LABELED)
        cfg = build_method_cfg(
            tree.root_node, self._DOUBLY_LABELED.encode(), "TwoLbl", "scan"
        )
        header = _block_with(cfg, "i < n")
        brk = _block_with(cfg, "break a")
        targets = {e.to_id for e in cfg.edges if e.from_id == brk}
        assert header not in targets

    def test_break_outer_of_doubly_labeled_loop_reaches_done(self):
        tree = _parse(self._DOUBLY_LABELED)
        cfg = build_method_cfg(
            tree.root_node, self._DOUBLY_LABELED.encode(), "TwoLbl", "scan"
        )
        brk = _block_with(cfg, "break a")
        assert _block_with(cfg, "done()") in _reachable_from(cfg, brk)

    def test_shadowed_label_resolves_to_innermost(self):
        tree = _parse(self._SHADOWED)
        cfg = build_method_cfg(
            tree.root_node, self._SHADOWED.encode(), "Shadow", "scan"
        )
        outer_header = _block_with(cfg, "i < n")
        inner_header = _block_with(cfg, "j < n")
        outer_after = _succ(cfg, outer_header, "F")
        inner_after = _succ(cfg, inner_header, "F")
        brk = _block_with(cfg, "break same")
        targets = {e.to_id for e in cfg.edges if e.from_id == brk}
        assert inner_after in targets
        assert outer_after not in targets


# ── synchronized ──────────────────────────────────────────────────────────────


class TestSynchronized:
    _SYNC = """\
public class Sync {
    public void run(int n) {
        synchronized (lock) {
            if (n > 0) {
                yes();
            } else {
                no();
            }
            inside();
        }
        after();
    }
}"""

    def test_synchronized_body_control_flow_is_built(self):
        tree = _parse(self._SYNC)
        cfg = build_method_cfg(tree.root_node, self._SYNC.encode(), "Sync", "run")
        labels = {e.label for e in cfg.edges}
        assert "T" in labels
        assert "F" in labels

    def test_synchronized_body_statements_appear(self):
        tree = _parse(self._SYNC)
        cfg = build_method_cfg(tree.root_node, self._SYNC.encode(), "Sync", "run")
        texts = _texts(cfg)
        assert any("yes()" in t for t in texts)
        assert any("no()" in t for t in texts)
        assert any("inside()" in t for t in texts)

    def test_synchronized_header_line_appears(self):
        tree = _parse(self._SYNC)
        cfg = build_method_cfg(tree.root_node, self._SYNC.encode(), "Sync", "run")
        assert any("synchronized" in t for t in _texts(cfg))

    def test_statement_after_synchronized_is_reachable(self):
        tree = _parse(self._SYNC)
        cfg = build_method_cfg(tree.root_node, self._SYNC.encode(), "Sync", "run")
        after = _block_with(cfg, "after()")
        incoming = [e for e in cfg.edges if e.to_id == after]
        assert len(incoming) >= 1


# ── unbraced (single-statement) loop bodies ───────────────────────────────────


class TestUnbracedLoopBody:
    """Java allows any single statement as a loop body without braces.

    The loop builders must not assume the body is a `block` node, or the body's
    control flow is walked from the wrong node and silently dropped.
    """

    _FOR_TRY = """\
public class FT {
    public void m() {
        for (;;)
            try {
                work();
                risky();
            } catch (E e) {
                log(e);
            }
    }
}"""

    _WHILE_STMT = """\
public class WS {
    public void m(int x) {
        while (x > 0)
            doWork(x);
        done();
    }
}"""

    _FOR_IF = """\
public class FI {
    public void m(int n) {
        for (int i = 0; i < n; i++)
            if (a(i))
                b(i);
        done();
    }
}"""

    _DO_STMT = """\
public class DS {
    public void m(int x) {
        do
            doWork(x);
        while (x > 0);
        done();
    }
}"""

    def test_for_with_unbraced_try_body_builds_try(self):
        tree = _parse(self._FOR_TRY)
        cfg = build_method_cfg(tree.root_node, self._FOR_TRY.encode(), "FT", "m")
        texts = _texts(cfg)
        assert any("work()" in t for t in texts)
        assert any("risky()" in t for t in texts)
        assert any("log(e)" in t for t in texts)

    def test_for_with_unbraced_try_body_has_catch_edge(self):
        tree = _parse(self._FOR_TRY)
        cfg = build_method_cfg(tree.root_node, self._FOR_TRY.encode(), "FT", "m")
        assert any(e.label.startswith("catch:") for e in cfg.edges)

    def test_while_with_unbraced_stmt_body_builds_body(self):
        tree = _parse(self._WHILE_STMT)
        cfg = build_method_cfg(tree.root_node, self._WHILE_STMT.encode(), "WS", "m")
        assert any("doWork(x)" in t for t in _texts(cfg))

    def test_while_with_unbraced_body_has_back_edge(self):
        tree = _parse(self._WHILE_STMT)
        cfg = build_method_cfg(tree.root_node, self._WHILE_STMT.encode(), "WS", "m")
        header = _block_with(cfg, "x > 0")
        body = _succ(cfg, header, "T")
        assert header in {e.to_id for e in cfg.edges if e.from_id == body}

    def test_do_while_with_unbraced_stmt_body_builds_body(self):
        tree = _parse(self._DO_STMT)
        cfg = build_method_cfg(tree.root_node, self._DO_STMT.encode(), "DS", "m")
        assert any("doWork(x)" in t for t in _texts(cfg))

    def test_for_with_unbraced_if_body_keeps_condition(self):
        """The `if` must not be flattened away -- b(i) is conditional, and a CFG
        that shows it running unconditionally is silently wrong."""
        tree = _parse(self._FOR_IF)
        cfg = build_method_cfg(tree.root_node, self._FOR_IF.encode(), "FI", "m")
        assert any("a(i)" in t for t in _texts(cfg))

    def test_for_with_unbraced_if_body_has_t_and_f_edges(self):
        tree = _parse(self._FOR_IF)
        cfg = build_method_cfg(tree.root_node, self._FOR_IF.encode(), "FI", "m")
        cond = _block_with(cfg, "a(i)")
        labels = {e.label for e in cfg.edges if e.from_id == cond}
        assert labels == {"T", "F"}


# ── finally on abrupt-exit paths ──────────────────────────────────────────────


def _stmts_of(cfg: MethodCfg, block_id: str) -> list[str]:
    return [s["text"] for b in cfg.blocks if b.id == block_id for s in b.stmts]


def _succs(cfg: MethodCfg, block_id: str) -> list[str]:
    return [e.to_id for e in cfg.edges if e.from_id == block_id]


def _blocks_containing(cfg: MethodCfg, needle: str) -> list[str]:
    return [b.id for b in cfg.blocks if any(needle in s["text"] for s in b.stmts)]


class TestFinallyOnAbruptExit:
    """An abrupt exit from a try must run the finally body before jumping.

    A plain CFG cannot share one finally block across paths with different
    continuations (the jsr/ret problem), so the body is duplicated per path.
    """

    _BREAK = """\
public class FB {
    public void m(int n) {
        while (n > 0) {
            try {
                if (bad(n)) {
                    break;
                }
                work(n);
            } finally {
                cleanup();
            }
        }
        done();
    }
}"""

    _CONTINUE = """\
public class FC {
    public void m(int n) {
        while (n > 0) {
            try {
                continue;
            } finally {
                cleanup();
            }
        }
        done();
    }
}"""

    _RETURN = """\
public class FR {
    public void m(int n) {
        try {
            return;
        } finally {
            cleanup();
        }
    }
}"""

    _BREAK_IN_CATCH = """\
public class FIC {
    public void m(int n) {
        while (n > 0) {
            try {
                risky();
            } catch (E e) {
                break;
            } finally {
                cleanup();
            }
        }
        done();
    }
}"""

    _NESTED = """\
public class FN {
    public void m(int n) {
        while (n > 0) {
            try {
                try {
                    break;
                } finally {
                    inner();
                }
            } finally {
                outer();
            }
        }
        done();
    }
}"""

    def test_break_runs_finally_before_leaving_loop(self):
        tree = _parse(self._BREAK)
        cfg = build_method_cfg(tree.root_node, self._BREAK.encode(), "FB", "m")
        brk = _block_with(cfg, "break;")
        succs = _succs(cfg, brk)
        assert len(succs) == 1
        assert any("cleanup()" in t for t in _stmts_of(cfg, succs[0]))

    def test_break_does_not_jump_straight_to_loop_exit(self):
        tree = _parse(self._BREAK)
        cfg = build_method_cfg(tree.root_node, self._BREAK.encode(), "FB", "m")
        header = _block_with(cfg, "n > 0")
        loop_exit = _succ(cfg, header, "F")
        brk = _block_with(cfg, "break;")
        assert loop_exit not in _succs(cfg, brk)

    def test_break_reaches_loop_exit_via_finally(self):
        tree = _parse(self._BREAK)
        cfg = build_method_cfg(tree.root_node, self._BREAK.encode(), "FB", "m")
        header = _block_with(cfg, "n > 0")
        loop_exit = _succ(cfg, header, "F")
        brk = _block_with(cfg, "break;")
        assert loop_exit in _reachable_from(cfg, brk)

    def test_finally_is_duplicated_per_path(self):
        """One copy for the normal path, one for the break path."""
        tree = _parse(self._BREAK)
        cfg = build_method_cfg(tree.root_node, self._BREAK.encode(), "FB", "m")
        assert len(_blocks_containing(cfg, "cleanup()")) == 2

    def test_continue_runs_finally_before_loop_header(self):
        tree = _parse(self._CONTINUE)
        cfg = build_method_cfg(tree.root_node, self._CONTINUE.encode(), "FC", "m")
        header = _block_with(cfg, "n > 0")
        cont = _block_with(cfg, "continue;")
        succs = _succs(cfg, cont)
        assert len(succs) == 1
        assert any("cleanup()" in t for t in _stmts_of(cfg, succs[0]))
        assert header in _succs(cfg, succs[0])

    def test_return_runs_finally(self):
        tree = _parse(self._RETURN)
        cfg = build_method_cfg(tree.root_node, self._RETURN.encode(), "FR", "m")
        ret = _block_with(cfg, "return;")
        succs = _succs(cfg, ret)
        assert len(succs) == 1
        assert any("cleanup()" in t for t in _stmts_of(cfg, succs[0]))

    def test_break_from_catch_runs_finally(self):
        tree = _parse(self._BREAK_IN_CATCH)
        cfg = build_method_cfg(
            tree.root_node, self._BREAK_IN_CATCH.encode(), "FIC", "m"
        )
        brk = _block_with(cfg, "break;")
        succs = _succs(cfg, brk)
        assert len(succs) == 1
        assert any("cleanup()" in t for t in _stmts_of(cfg, succs[0]))

    def test_nested_finallys_run_innermost_first(self):
        tree = _parse(self._NESTED)
        cfg = build_method_cfg(tree.root_node, self._NESTED.encode(), "FN", "m")
        brk = _block_with(cfg, "break;")
        first = _succs(cfg, brk)
        assert len(first) == 1
        assert any("inner()" in t for t in _stmts_of(cfg, first[0]))
        second = _succs(cfg, first[0])
        assert len(second) == 1
        assert any("outer()" in t for t in _stmts_of(cfg, second[0]))

    def test_normal_path_still_runs_finally(self):
        tree = _parse(self._BREAK)
        cfg = build_method_cfg(tree.root_node, self._BREAK.encode(), "FB", "m")
        work = _block_with(cfg, "work(n)")
        assert any(
            "cleanup()" in t
            for succ in _reachable_from(cfg, work)
            for t in _stmts_of(cfg, succ)
        )


# ── catch edges from throwing blocks ──────────────────────────────────────────


class TestCatchEdges:
    """A catch edge must leave every try-region block that can throw, not just
    the try's entry block. Branching inside the try is what exposes this: without
    it the whole body collapses into the entry block, which already has the edge.
    """

    # foo()/bar() land in their own blocks, downstream of the entry block
    _BRANCHED = """\
public class CE {
    public void m(boolean c, int a, int b) {
        try {
            int x = a + b;
            if (c) {
                foo();
            } else {
                bar();
            }
            int y = x + 1;
        } catch (E e) {
            log(e);
        }
    }
}"""

    _TWO_HANDLERS = """\
public class CE2 {
    public void m(boolean c) {
        try {
            if (c) {
                foo();
            } else {
                quiet = 1;
            }
        } catch (IOException e) {
            io(e);
        } catch (RuntimeException e) {
            rt(e);
        }
    }
}"""

    def test_call_block_downstream_of_try_entry_has_catch_edge(self):
        tree = _parse(self._BRANCHED)
        cfg = build_method_cfg(tree.root_node, self._BRANCHED.encode(), "CE", "m")
        catch_entry = _block_with(cfg, "catch (E e)")
        sources = {e.from_id for e in cfg.edges if e.to_id == catch_entry}
        assert _block_with(cfg, "foo()") in sources
        assert _block_with(cfg, "bar()") in sources

    def test_non_throwing_block_has_no_catch_edge(self):
        """`int y = x + 1;` contains no call and cannot throw -- no catch edge."""
        tree = _parse(self._BRANCHED)
        cfg = build_method_cfg(tree.root_node, self._BRANCHED.encode(), "CE", "m")
        catch_entry = _block_with(cfg, "catch (E e)")
        sources = {e.from_id for e in cfg.edges if e.to_id == catch_entry}
        assert _block_with(cfg, "int y = x + 1") not in sources

    def test_throwing_block_gets_edge_to_each_handler(self):
        tree = _parse(self._TWO_HANDLERS)
        cfg = build_method_cfg(tree.root_node, self._TWO_HANDLERS.encode(), "CE2", "m")
        foo = _block_with(cfg, "foo()")
        labels = {
            e.label
            for e in cfg.edges
            if e.from_id == foo and e.label.startswith("catch:")
        }
        assert labels == {"catch:IOException", "catch:RuntimeException"}


class TestNoDeadFinallyCopies:
    """When the try body always completes abruptly there is no normal path, so
    no normal-path finally copy should be emitted for it."""

    _ALWAYS_BREAKS = """\
public class AB {
    public void m(int n) {
        while (n > 0) {
            try {
                break;
            } finally {
                cleanup();
            }
        }
        done();
    }
}"""

    def test_only_the_break_path_finally_copy_is_emitted(self):
        tree = _parse(self._ALWAYS_BREAKS)
        cfg = build_method_cfg(tree.root_node, self._ALWAYS_BREAKS.encode(), "AB", "m")
        assert len(_blocks_containing(cfg, "cleanup()")) == 1

    def test_every_block_is_reachable_from_entry(self):
        tree = _parse(self._ALWAYS_BREAKS)
        cfg = build_method_cfg(tree.root_node, self._ALWAYS_BREAKS.encode(), "AB", "m")
        entry = cfg.blocks[0].id
        reachable = _reachable_from(cfg, entry) | {entry}
        orphans = [b.id for b in cfg.blocks if b.id not in reachable]
        assert orphans == []


class TestFinallyScoping:
    """A finally that ENCLOSES the loop must not run on `break`.

    break lands just past the loop, which is still inside the outer try -- so the
    outer finally runs later, on normal completion, not at the jump. Only
    finallys sitting between the break and the loop exit unwind.
    """

    _ENCLOSING = """\
public class ES {
    public void m(int n) {
        try {
            while (n > 0) {
                try {
                    break;
                } finally {
                    inner();
                }
            }
            afterLoop();
        } finally {
            outer();
        }
        done();
    }
}"""

    def test_break_runs_the_inner_finally(self):
        tree = _parse(self._ENCLOSING)
        cfg = build_method_cfg(tree.root_node, self._ENCLOSING.encode(), "ES", "m")
        brk = _block_with(cfg, "break;")
        succs = _succs(cfg, brk)
        assert len(succs) == 1
        assert any("inner()" in t for t in _stmts_of(cfg, succs[0]))

    def test_break_does_not_run_the_enclosing_finally(self):
        tree = _parse(self._ENCLOSING)
        cfg = build_method_cfg(tree.root_node, self._ENCLOSING.encode(), "ES", "m")
        brk = _block_with(cfg, "break;")
        landing = _succs(cfg, brk)[0]
        assert not any("outer()" in t for t in _stmts_of(cfg, landing))

    def test_break_lands_at_the_loop_exit(self):
        tree = _parse(self._ENCLOSING)
        cfg = build_method_cfg(tree.root_node, self._ENCLOSING.encode(), "ES", "m")
        header = _block_with(cfg, "n > 0")
        loop_exit = _succ(cfg, header, "F")
        landing = _succs(cfg, _block_with(cfg, "break;"))[0]
        assert loop_exit in _succs(cfg, landing)

    def test_enclosing_finally_still_runs_on_normal_completion(self):
        tree = _parse(self._ENCLOSING)
        cfg = build_method_cfg(tree.root_node, self._ENCLOSING.encode(), "ES", "m")
        after_loop = _block_with(cfg, "afterLoop()")
        assert any(
            "outer()" in t
            for b in _reachable_from(cfg, after_loop)
            for t in _stmts_of(cfg, b)
        )

    def test_inner_finally_duplicated_break_path_and_normal_path(self):
        tree = _parse(self._ENCLOSING)
        cfg = build_method_cfg(tree.root_node, self._ENCLOSING.encode(), "ES", "m")
        # break path only -- the inner try's body always breaks, so it has no
        # normal completion and therefore no second copy
        assert len(_blocks_containing(cfg, "inner()")) == 1
        assert len(_blocks_containing(cfg, "outer()")) == 1

    def test_no_orphan_blocks(self):
        tree = _parse(self._ENCLOSING)
        cfg = build_method_cfg(tree.root_node, self._ENCLOSING.encode(), "ES", "m")
        entry = cfg.blocks[0].id
        reachable = _reachable_from(cfg, entry) | {entry}
        assert [b.id for b in cfg.blocks if b.id not in reachable] == []


# ── structural invariants over a corpus ───────────────────────────────────────

# Every construct the builder claims to support, plus the shapes that have
# actually broken: unbraced bodies, labelled jumps, abrupt exits under finally.
_CORPUS: list[tuple[str, str]] = [
    ("sequential", "class C { void m(){ a(); b(); } }"),
    ("if_else", "class C { void m(int n){ if(n>0){a();}else{b();} c(); } }"),
    ("while", "class C { void m(int n){ while(n>0){ a(); n--; } b(); } }"),
    ("for", "class C { void m(int n){ for(int i=0;i<n;i++){ a(); } b(); } }"),
    ("enhanced_for", "class C { void m(List<X> xs){ for(X x : xs){ a(x); } b(); } }"),
    ("do_while", "class C { void m(int n){ do { a(); } while(n>0); b(); } }"),
    ("break", "class C { void m(int n){ while(n>0){ if(p()) break; a(); } b(); } }"),
    (
        "continue",
        "class C { void m(int n){ while(n>0){ if(p()) continue; a(); } b(); } }",
    ),
    ("try_catch", "class C { void m(){ try { a(); } catch(E e){ b(); } c(); } }"),
    ("try_finally", "class C { void m(){ try { a(); } finally { b(); } c(); } }"),
    (
        "try_catch_finally",
        "class C { void m(){ try{a();}catch(E e){b();}finally{c();} d(); } }",
    ),
    (
        "switch_colon",
        "class C { void m(int n){ switch(n){ case 1: a(); break; default: b(); } c(); } }",
    ),
    (
        "switch_arrow",
        "class C { void m(int n){ switch(n){ case 1 -> a(); default -> b(); } c(); } }",
    ),
    (
        "synchronized",
        "class C { void m(int n){ synchronized(lk){ if(n>0){a();}else{b();} } c(); } }",
    ),
    (
        "labelled_loop",
        "class C { void m(int n){ o: for(int i=0;i<n;i++){ for(int j=0;j<n;j++){ if(p()) break o; } } d(); } }",
    ),
    (
        "labelled_continue",
        "class C { void m(int n){ o: for(int i=0;i<n;i++){ for(int j=0;j<n;j++){ if(p()) continue o; } } d(); } }",
    ),
    (
        "labelled_block",
        "class C { void m(int n){ b: { a(); if(n<0) break b; c(); } d(); } }",
    ),
    ("unbraced_while", "class C { void m(int n){ while(n>0) a(n); b(); } }"),
    (
        "unbraced_for_try",
        "class C { void m(){ for(;;) try { a(); } catch(E e){ b(); } } }",
    ),
    (
        "unbraced_for_if",
        "class C { void m(int n){ for(int i=0;i<n;i++) if(p(i)) a(i); b(); } }",
    ),
    (
        "break_under_finally",
        "class C { void m(int n){ while(n>0){ try{ break; } finally { c(); } } d(); } }",
    ),
    (
        "continue_under_finally",
        "class C { void m(int n){ while(n>0){ try{ continue; } finally { c(); } } d(); } }",
    ),
    (
        "return_under_finally",
        "class C { void m(){ try { return; } finally { c(); } } }",
    ),
    (
        "throw_under_finally",
        "class C { void m(){ try { throw new E(); } finally { c(); } } }",
    ),
    (
        "nested_finally",
        "class C { void m(int n){ while(n>0){ try{ try{ break; } finally{ i(); } } finally{ o(); } } d(); } }",
    ),
    (
        "finally_encloses_loop",
        "class C { void m(int n){ try { while(n>0){ try{ break; } finally{ i(); } } a(); } finally { o(); } d(); } }",
    ),
    (
        "return_in_try_in_loop",
        "class C { void m(int n){ while(n>0){ try { return; } finally { c(); } } d(); } }",
    ),
    (
        "labelled_break_out_of_try",
        "class C { void m(int n){ o: while(n>0){ try { break o; } finally { c(); } } d(); } }",
    ),
]

_CORPUS_IDS = [name for name, _ in _CORPUS]


@pytest.mark.parametrize("src", [s for _, s in _CORPUS], ids=_CORPUS_IDS)
class TestCfgInvariants:
    """Properties that must hold for every CFG the builder emits.

    These generalise the ad-hoc probes used while fixing the labelled-statement,
    unbraced-body and finally-unwinding bugs -- each of those shipped a CFG that
    violated one of these, and each violation was found by eye rather than by the
    suite. Asserting them over a corpus makes the next one fail loudly.
    """

    def test_every_edge_endpoint_is_a_real_block(self, src):
        cfg = build_method_cfg(_parse(src).root_node, src.encode(), "C", "m")
        ids = {b.id for b in cfg.blocks}
        dangling = [
            (e.from_id, e.to_id)
            for e in cfg.edges
            if e.from_id not in ids or e.to_id not in ids
        ]
        assert dangling == []

    def test_no_block_is_unreachable_from_entry(self, src):
        cfg = build_method_cfg(_parse(src).root_node, src.encode(), "C", "m")
        entry = cfg.blocks[0].id
        reachable = _reachable_from(cfg, entry) | {entry}
        assert [b.id for b in cfg.blocks if b.id not in reachable] == []

    def test_block_ids_are_unique(self, src):
        cfg = build_method_cfg(_parse(src).root_node, src.encode(), "C", "m")
        ids = [b.id for b in cfg.blocks]
        assert len(ids) == len(set(ids))

    def test_every_region_block_exists(self, src):
        cfg = build_method_cfg(_parse(src).root_node, src.encode(), "C", "m")
        ids = {b.id for b in cfg.blocks}
        assert [bid for r in cfg.regions for bid in r.block_ids if bid not in ids] == []

    def test_regions_are_pairwise_disjoint(self, src):
        """A block belongs to at most one region.

        cfg-ui renders each region as a Graphviz cluster, and a node in two
        clusters makes dot abort with "trouble in init_rank".
        """
        cfg = build_method_cfg(_parse(src).root_node, src.encode(), "C", "m")
        memberships = Counter(bid for r in cfg.regions for bid in r.block_ids)
        assert [bid for bid, n in memberships.items() if n > 1] == []

    def test_no_self_loop_on_an_empty_block(self, src):
        """A block with no statements looping to itself is a builder bug -- it
        cannot make progress."""
        cfg = build_method_cfg(_parse(src).root_node, src.encode(), "C", "m")
        empty = {b.id for b in cfg.blocks if not b.stmts}
        assert [
            e for e in cfg.edges if e.from_id == e.to_id and e.from_id in empty
        ] == []


# ── build_method_cfg: nested value-position expansion ────────────────────────


def _cfg(src: str, method: str, cls: str = "T") -> dict:
    """Parse `src`, build the CFG for `cls.method`, and return its JSON trace."""
    tree = _parse(src)
    cfg = build_method_cfg(tree.root_node, src.encode(), cls, method)
    return cfg_to_json(cfg)["trace"]


class TestMultipleSwitchExpressions:
    """`_find_nested_switch_expr` returned the FIRST switch_expression descendant and stopped, so a
    statement containing two switch expressions expanded only one of them. The second one's cases
    vanished from the CFG entirely."""

    SRC = """
    class T {
      int two(Object o) {
        int r = (switch (o) { case Integer i -> 1; default -> 0; })
              + (switch (o) { case String s -> 2; default -> 0; });
        return r;
      }
    }
    """

    def test_both_switch_expressions_are_expanded(self):
        trace = _cfg(self.SRC, "two")
        labels = [e.get("label", "") for e in trace["edges"]]
        assert "case Integer i" in labels, f"first switch missing: {labels}"
        assert "case String s" in labels, f"SECOND switch missing: {labels}"

    def test_the_two_switches_are_sequential_not_nested(self):
        """The first switch's join must lead into the second switch's test, because Java evaluates
        left-to-right. If they were built in the wrong order, or the second switch were nested
        inside the first, the second switch's cond block would not be reachable from the first
        switch's arms -- it would hang instead off the method entry (wrong order) or off one of
        the first switch's un-joined arm blocks (nesting)."""
        trace = _cfg(self.SRC, "two")

        switch_cond_blocks = sorted(
            (
                b["id"]
                for b in trace["blocks"]
                if any(s["text"].startswith("switch ") for s in b["stmts"])
            ),
            key=lambda bid: int(bid[1:]),
        )
        assert (
            len(switch_cond_blocks) == 2
        ), f"expected 2 switches, got {switch_cond_blocks}"
        first_cond, second_cond = switch_cond_blocks

        # The method entry must not reach the second switch's cond block directly -- that would
        # mean the two switches were built in parallel / reverse order rather than sequentially.
        entry_block = trace["blocks"][0]["id"]
        preds_of_second = {
            e["fromBlock"] for e in trace["edges"] if e["toBlock"] == second_cond
        }
        assert entry_block not in preds_of_second, (
            f"second switch's cond block {second_cond} is reachable directly from the method "
            f"entry {entry_block} -- the switches were not built sequentially"
        )

        # Every arm of the first switch must eventually lead (via its join block) into the
        # second switch's cond block.
        first_arm_blocks = {
            e["toBlock"]
            for e in trace["edges"]
            if e["fromBlock"] == first_cond
            and e.get("label", "").startswith(("case", "default"))
        }
        frontier = set(first_arm_blocks)
        visited: set[str] = set()
        reached_second = False
        while frontier and not reached_second:
            block_id = frontier.pop()
            if block_id in visited:
                continue
            visited.add(block_id)
            outs = {e["toBlock"] for e in trace["edges"] if e["fromBlock"] == block_id}
            if second_cond in outs:
                reached_second = True
            frontier |= outs - visited
        assert reached_second, (
            f"first switch's arms {first_arm_blocks} never lead into second switch's cond "
            f"block {second_cond} -- the switches are not sequential"
        )


class TestSwitchExpressionInReturn:
    """`return switch (...)` gave 1 block, 0 edges, while the identical switch assigned to a local
    gave 6 blocks. return_statement is dispatched BEFORE the fall-through branch that expands
    subexpressions, so the expansion never ran. `return switch` is the idiomatic modern form.
    """

    SRC = """
    class T {
      String viaReturn(Object o) {
        return switch (o) { case Integer i -> "i"; case String s -> "s"; default -> "d"; };
      }
      String viaLocal(Object o) {
        String r = switch (o) { case Integer i -> "i"; case String s -> "s"; default -> "d"; };
        return r;
      }
    }
    """

    def test_return_switch_is_expanded(self):
        trace = _cfg(self.SRC, "viaReturn")
        labels = [e.get("label", "") for e in trace["edges"]]
        assert (
            "case Integer i" in labels
        ), f"return switch was not expanded: {trace['edges']}"
        assert "case String s" in labels
        assert "default" in labels

    def test_return_switch_matches_the_local_declaration_form(self):
        """Identical switch, two syntactic positions. They must produce the same branching."""
        ret = _cfg(self.SRC, "viaReturn")
        loc = _cfg(self.SRC, "viaLocal")
        ret_labels = sorted(
            e.get("label", "") for e in ret["edges"] if e.get("label", "")
        )
        loc_labels = sorted(
            e.get("label", "") for e in loc["edges"] if e.get("label", "")
        )
        assert ret_labels == loc_labels, f"{ret_labels} != {loc_labels}"

    def test_throw_switch_is_expanded(self):
        src = """
        class T {
          void t(Object o) {
            throw switch (o) { case Integer i -> new RuntimeException("i");
                               default -> new IllegalStateException("d"); };
          }
        }
        """
        labels = [e.get("label", "") for e in _cfg(src, "t")["edges"]]
        assert "case Integer i" in labels, f"throw switch was not expanded: {labels}"

    def test_return_switch_inside_try_finally_runs_the_finally_exactly_once(self):
        """The `_jump` that unwinds pending finallys now fires from the switch's JOIN block, not
        the entry block. This pins the interaction: the switch must still expand, and the finally
        must appear exactly ONCE -- not once per switch arm, and not dropped. Regression guard for
        the block the jump fires FROM having moved."""
        src = """
        class T {
          String t(Object o) {
            try {
              return switch (o) { case Integer i -> "i"; default -> "d"; };
            } finally {
              cleanup();
            }
          }
          void cleanup() {}
        }
        """
        trace = _cfg(src, "t")
        labels = [e.get("label", "") for e in trace["edges"]]
        assert "case Integer i" in labels, f"switch not expanded inside try: {labels}"
        finally_blocks = [
            b["id"]
            for b in trace["blocks"]
            if any("cleanup()" in s["text"] for s in b["stmts"])
        ]
        assert (
            len(finally_blocks) == 1
        ), f"finally must appear exactly once, not per switch arm; got {finally_blocks}"


# ── build_method_cfg: deferred bodies must not be inlined ────────────────────


class TestDeferredBodiesAreNotExpanded:
    """A lambda body or an anonymous inner class body is DEFERRED -- it does not execute where
    it appears; it runs later (if ever) when the lambda/object is invoked. Inlining a switch
    expression from inside one of those bodies into the enclosing method's CFG asserts a branch
    that does not happen at that point -- a false-path bug."""

    LAMBDA_SRC = """
    class T {
      void t(java.util.List<String> xs) {
        java.util.function.Supplier<Integer> f =
            () -> switch (xs.size()) { case 1 -> 10; default -> 0; };
        f(switch (xs.size()) { case 2 -> 20; default -> 0; }, () -> {
          switch (xs.size()) { case 3 -> 30; default -> 0; }
        });
        done();
      }
    }
    """

    def test_switch_inside_lambda_body_produces_no_branch_edges(self):
        trace = _cfg(self.LAMBDA_SRC, "t")
        labels = [e.get("label", "") for e in trace["edges"]]
        # The lambda-body switches ("case 1", "case 3") must not appear at all.
        assert (
            "case 1" not in labels
        ), f"expression-lambda switch leaked into CFG: {labels}"
        assert "case 3" not in labels, f"block-lambda switch leaked into CFG: {labels}"

    def test_sibling_argument_of_a_lambda_is_still_expanded(self):
        """A switch that is a REAL sibling argument next to a lambda (not inside its body) must
        still be expanded -- only the deferred body is off-limits, not the whole call.
        """
        trace = _cfg(self.LAMBDA_SRC, "t")
        labels = [e.get("label", "") for e in trace["edges"]]
        assert (
            "case 2" in labels
        ), f"sibling-argument switch was wrongly pruned: {labels}"

    ANON_CLASS_SRC = """
    class T {
      void make(Object o) {
        Runnable ctorArg = new java.util.concurrent.atomic.AtomicReference<>(
            switch (o) { case Integer i -> 1; default -> 0; }
        )::get;
        Runnable r = new Runnable() {
          public void run() {
            switch (o) { case String s -> 2; default -> 0; }
          }
        };
        done();
      }
    }
    """

    def test_switch_inside_anonymous_class_body_produces_no_branch_edges(self):
        trace = _cfg(self.ANON_CLASS_SRC, "make")
        labels = [e.get("label", "") for e in trace["edges"]]
        assert (
            "case String s" not in labels
        ), f"anon-class-body switch leaked into CFG: {labels}"

    def test_constructor_argument_of_an_anonymous_class_is_still_expanded(self):
        """A switch passed as a constructor ARGUMENT (not inside the anon class's body) must
        still be expanded."""
        trace = _cfg(self.ANON_CLASS_SRC, "make")
        labels = [e.get("label", "") for e in trace["edges"]]
        assert (
            "case Integer i" in labels
        ), f"constructor-argument switch was wrongly pruned: {labels}"


# ── build_method_cfg: ternary expressions ────────────────────────────────────


def _trace_texts(trace: dict) -> dict[str, str]:
    """Map block id -> concatenated text of all its statements.

    Named distinctly from the existing `_texts`/`_block_with`/`_succs` helpers above
    (defined earlier in this file), which operate on a `MethodCfg` object rather than
    the JSON trace dict `_cfg()` returns here -- same names, different shapes.
    """
    return {b["id"]: " ".join(s["text"] for s in b["stmts"]) for b in trace["blocks"]}


def _trace_block_with(trace: dict, needle: str) -> str:
    """The id of the (first) block whose text contains `needle`."""
    texts = _trace_texts(trace)
    return next(bid for bid, txt in texts.items() if needle in txt)


def _trace_succs(trace: dict, block_id: str) -> set[str]:
    """Successor block ids of `block_id`."""
    return {e["toBlock"] for e in trace["edges"] if e["fromBlock"] == block_id}


class TestTernary:
    """`return n > 0 ? pos() : neg();` put BOTH pos() and neg() in one block -- the CFG asserted a
    path that does not exist. This is not a missing edge (a smaller CFG); it is a FALSE one.
    """

    SRC = """
    class T {
      String t(int n) { return n > 0 ? pos() : neg(); }
      String pos() { return "p"; }
      String neg() { return "n"; }
    }
    """

    def test_the_two_arms_are_NOT_in_the_same_block(self):
        """THE bug, stated directly. If any single block holds both calls, the CFG is lying."""
        trace = _cfg(self.SRC, "t")
        for bid, txt in _trace_texts(trace).items():
            assert not (
                "pos()" in txt and "neg()" in txt
            ), f"block {bid} claims pos() and neg() BOTH run: {txt!r}"

    def test_the_arms_are_on_opposite_branches_of_the_condition(self):
        trace = _cfg(self.SRC, "t")
        cond = _trace_block_with(trace, "n > 0")
        t_edge = [
            e
            for e in trace["edges"]
            if e["fromBlock"] == cond and e.get("label") == "T"
        ]
        f_edge = [
            e
            for e in trace["edges"]
            if e["fromBlock"] == cond and e.get("label") == "F"
        ]
        assert (
            len(t_edge) == 1 and len(f_edge) == 1
        ), f"condition must branch T/F: {trace['edges']}"
        assert "pos()" in _trace_texts(trace)[t_edge[0]["toBlock"]]
        assert "neg()" in _trace_texts(trace)[f_edge[0]["toBlock"]]

    def test_both_arms_rejoin(self):
        trace = _cfg(self.SRC, "t")
        pos_b = _trace_block_with(trace, "pos()")
        neg_b = _trace_block_with(trace, "neg()")
        assert (
            _trace_succs(trace, pos_b) == _trace_succs(trace, neg_b) != set()
        ), "arms must rejoin at one block"

    def test_nested_ternary_in_an_arm(self):
        src = """
        class T {
          String t(int n) { return n > 0 ? (n > 5 ? a() : b()) : c(); }
          String a() { return "a"; } String b() { return "b"; } String c() { return "c"; }
        }
        """
        trace = _cfg(src, "t")
        for bid, txt in _trace_texts(trace).items():
            assert not (
                "a()" in txt and "b()" in txt
            ), f"nested arms collapsed in {bid}: {txt!r}"


class TestTernaryInAssignmentAndExpressionStatements:
    """Task 3 guarded the statement-echo re-write at three sites, all reached via
    `return`/`throw`. The generic `else` branch of `_build_stmts` -- the path taken by
    `local_variable_declaration` and `expression_statement`, i.e. the MOST common ternary
    shapes (`String r = c ? a : b;`, `foo(c ? a : b);`) -- still echoed the full statement
    text onto the join block, unguarded. That re-introduces the exact false-path bug for
    every assignment/expression-statement ternary.
    """

    ASSIGN_SRC = """
    class T {
      void t(int n) { String r = n > 0 ? pos() : neg(); use(r); }
      String pos() { return "p"; }
      String neg() { return "n"; }
      void use(String s) {}
    }
    """

    CALL_SRC = """
    class T {
      void t(int n) { foo(n > 0 ? pos() : neg()); }
      String pos() { return "p"; }
      String neg() { return "n"; }
      void foo(String s) {}
    }
    """

    def test_assignment_ternary_arms_are_NOT_in_the_same_block(self):
        trace = _cfg(self.ASSIGN_SRC, "t")
        for bid, txt in _trace_texts(trace).items():
            assert not (
                "pos()" in txt and "neg()" in txt
            ), f"block {bid} claims pos() and neg() BOTH run: {txt!r}"

    def test_assignment_ternary_arms_are_on_opposite_branches_and_rejoin(self):
        trace = _cfg(self.ASSIGN_SRC, "t")
        cond = _trace_block_with(trace, "n > 0")
        t_edge = [
            e
            for e in trace["edges"]
            if e["fromBlock"] == cond and e.get("label") == "T"
        ]
        f_edge = [
            e
            for e in trace["edges"]
            if e["fromBlock"] == cond and e.get("label") == "F"
        ]
        assert (
            len(t_edge) == 1 and len(f_edge) == 1
        ), f"condition must branch T/F: {trace['edges']}"
        assert "pos()" in _trace_texts(trace)[t_edge[0]["toBlock"]]
        assert "neg()" in _trace_texts(trace)[f_edge[0]["toBlock"]]
        pos_b = _trace_block_with(trace, "pos()")
        neg_b = _trace_block_with(trace, "neg()")
        assert (
            _trace_succs(trace, pos_b) == _trace_succs(trace, neg_b) != set()
        ), "arms must rejoin at one block"

    def test_assignment_target_is_not_lost(self):
        """Suppressing the echo must not delete the assignment itself: the join block
        (where the arms rejoin) must carry the declarator `String r`, with the
        branching ternary elided -- not silently dropped altogether."""
        trace = _cfg(self.ASSIGN_SRC, "t")
        all_text = " ".join(_trace_texts(trace).values())
        assert "String r" in all_text, f"assignment target vanished: {all_text!r}"

    def test_call_expression_ternary_arms_are_NOT_in_the_same_block(self):
        trace = _cfg(self.CALL_SRC, "t")
        for bid, txt in _trace_texts(trace).items():
            assert not (
                "pos()" in txt and "neg()" in txt
            ), f"block {bid} claims pos() and neg() BOTH run: {txt!r}"

    def test_call_expression_ternary_arms_rejoin(self):
        trace = _cfg(self.CALL_SRC, "t")
        pos_b = _trace_block_with(trace, "pos()")
        neg_b = _trace_block_with(trace, "neg()")
        assert (
            _trace_succs(trace, pos_b) == _trace_succs(trace, neg_b) != set()
        ), "arms must rejoin at one block"

    def test_call_expression_wrapper_is_not_lost(self):
        """The call `foo(...)` itself -- not just its ternary argument's arms -- must
        show up in the CFG. It belongs on the join block, with the ternary elided."""
        trace = _cfg(self.CALL_SRC, "t")
        all_text = " ".join(_trace_texts(trace).values())
        assert "foo(" in all_text, f"call wrapper vanished: {all_text!r}"

    def test_call_expression_wrapper_elides_the_ternary_on_the_join(self):
        """The join block shows `foo(...)`, not `foo(pos())`/`foo(neg())` -- the
        ternary argument is elided so the join does not restate either arm."""
        trace = _cfg(self.CALL_SRC, "t")
        texts = _trace_texts(trace)
        join_bid = next(bid for bid, txt in texts.items() if "foo(" in txt)
        assert "pos()" not in texts[join_bid] and "neg()" not in texts[join_bid]
        assert "..." in texts[join_bid]

    def test_plain_non_branching_statement_keeps_its_text(self):
        """Sanity: the guard must only suppress the echo when branching actually
        happened. A plain assignment with no ternary must still show up in the CFG."""
        src = """
        class T {
          void t() { int x = 1; }
        }
        """
        trace = _cfg(src, "t")
        all_text = " ".join(_trace_texts(trace).values())
        assert "x = 1" in all_text


# ── build_method_cfg: && / || short-circuit ──────────────────────────────────


def _cfg_via_direct_condition(src: str, method: str, cls: str = "T") -> dict:
    """Build a CFG for an `if` statement's then/else bodies, wiring the condition
    through `_build_condition` directly.

    `_build_if` does not call `_build_condition` yet (that wiring is Task 5), so
    exercising the fused condition-position shape requires driving
    `_build_condition` explicitly rather than going through `build_method_cfg`.
    """
    tree = _parse(src)
    method_node = _find_method(tree.root_node, method)
    assert method_node is not None
    body = method_node.child_by_field_name("body")
    assert body is not None
    if_stmt = next(c for c in _block_children(body) if c.type == "if_statement")
    cond = if_stmt.child_by_field_name("condition")
    consequence = if_stmt.child_by_field_name("consequence")
    alternative = if_stmt.child_by_field_name("alternative")
    assert cond is not None and consequence is not None and alternative is not None

    builder = _Builder()
    entry = builder.new_block()
    ctx = _BuildContext(builder=builder, source=src.encode())

    t_blk = builder.reserve_block()
    f_blk = builder.reserve_block()
    _build_condition(cond, entry, t_blk, f_blk, ctx)

    builder.register_block(t_blk)
    _build_stmts(_body_stmts(consequence), t_blk, ctx)

    builder.register_block(f_blk)
    _build_stmts(_body_stmts(alternative), f_blk, ctx)

    return cfg_to_json(builder.to_cfg(cls, method))["trace"]


class TestShortCircuit:
    """In `a() && b()`, b() runs only if a() is true. Both sat in one block, so the CFG claimed
    b() always runs -- the same class of FALSE-path bug as the ternary."""

    def test_value_position_has_an_edge_that_SKIPS_the_rhs(self):
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) && b(n); return r; }
          boolean a(int n) { return n > 0; } boolean b(int n) { return n < 9; }
        }
        """
        trace = _cfg(src, "t")
        a_blk = _trace_block_with(trace, "a(n)")
        b_blk = _trace_block_with(trace, "b(n)")
        assert (
            a_blk != b_blk
        ), "a() and b() must not share a block -- b() is conditional"
        # the F edge from a() must go somewhere that is NOT b(): it skips it.
        f_targets = {
            e["toBlock"]
            for e in trace["edges"]
            if e["fromBlock"] == a_blk and e.get("label") == "F"
        }
        assert f_targets, f"a() must have an F edge: {trace['edges']}"
        assert (
            b_blk not in f_targets
        ), "the F edge must SKIP b() -- that is the short-circuit"

    def test_or_skips_the_rhs_when_the_lhs_is_true(self):
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) || b(n); return r; }
          boolean a(int n) { return n > 0; } boolean b(int n) { return n < 9; }
        }
        """
        trace = _cfg(src, "t")
        a_blk = _trace_block_with(trace, "a(n)")
        b_blk = _trace_block_with(trace, "b(n)")
        t_targets = {
            e["toBlock"]
            for e in trace["edges"]
            if e["fromBlock"] == a_blk and e.get("label") == "T"
        }
        assert (
            t_targets and b_blk not in t_targets
        ), "|| must SKIP the rhs when the lhs is true"

    def test_condition_position_is_FUSED_not_value_then_test(self):
        """`if (a && b)` -> a --T--> b --T--> then ; a --F--> else ; b --F--> else.
        No extra 'test the materialised value' block."""
        src = """
        class T {
          void t(int n) { if (a(n) && b(n)) { x(); } else { y(); } }
          boolean a(int n) { return n > 0; } boolean b(int n) { return n < 9; }
          void x() {} void y() {}
        }
        """
        trace = _cfg_via_direct_condition(src, "t")
        a_blk = _trace_block_with(trace, "a(n)")
        b_blk = _trace_block_with(trace, "b(n)")
        x_blk = _trace_block_with(trace, "x()")
        y_blk = _trace_block_with(trace, "y()")

        a_t = {
            e["toBlock"]
            for e in trace["edges"]
            if e["fromBlock"] == a_blk and e.get("label") == "T"
        }
        a_f = {
            e["toBlock"]
            for e in trace["edges"]
            if e["fromBlock"] == a_blk and e.get("label") == "F"
        }
        b_t = {
            e["toBlock"]
            for e in trace["edges"]
            if e["fromBlock"] == b_blk and e.get("label") == "T"
        }
        b_f = {
            e["toBlock"]
            for e in trace["edges"]
            if e["fromBlock"] == b_blk and e.get("label") == "F"
        }

        assert a_t == {b_blk}, f"a TRUE must go to b: {a_t}"
        assert a_f == {y_blk}, f"a FALSE must go straight to the else: {a_f}"
        assert b_t == {x_blk}, f"b TRUE must go to the then: {b_t}"
        assert b_f == {y_blk}, f"b FALSE must go to the else: {b_f}"

    def test_negation_swaps_the_targets(self):
        src = """
        class T {
          void t(int n) { if (!a(n)) { x(); } else { y(); } }
          boolean a(int n) { return n > 0; } void x() {} void y() {}
        }
        """
        trace = _cfg_via_direct_condition(src, "t")
        a_blk = _trace_block_with(trace, "a(n)")
        x_blk = _trace_block_with(trace, "x()")
        a_t = {
            e["toBlock"]
            for e in trace["edges"]
            if e["fromBlock"] == a_blk and e.get("label") == "T"
        }
        assert x_blk not in a_t, "!a: a being TRUE must NOT reach the then-branch"

    def test_parenthesised_short_circuit_is_still_seen(self):
        """parenthesized_expression has no named field. Fail to unwrap it and the && is invisible."""
        src = """
        class T {
          boolean t(int n) { boolean r = (a(n) && b(n)) || c(n); return r; }
          boolean a(int n) { return true; } boolean b(int n) { return true; }
          boolean c(int n) { return true; }
        }
        """
        trace = _cfg(src, "t")
        assert _trace_block_with(trace, "a(n)") != _trace_block_with(
            trace, "b(n)"
        ), "&& inside parens was missed"

    def test_join_does_not_restate_both_operands(self):
        """`boolean r = a(n) && b(n);` now branches, so the enclosing statement's echo on the
        join block must elide the `&&` -- not restate both operands, which would repeat the
        exact false-path bug this task exists to fix, just moved onto the wrapper text.
        """
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) && b(n); return r; }
          boolean a(int n) { return n > 0; } boolean b(int n) { return n < 9; }
        }
        """
        trace = _cfg(src, "t")
        texts = _trace_texts(trace)
        join_bid = next(
            bid for bid, txt in texts.items() if "boolean r" in txt and "=" in txt
        )
        assert (
            "a(n)" not in texts[join_bid] and "b(n)" not in texts[join_bid]
        ), f"join restates both operands: {texts[join_bid]!r}"
        assert "..." in texts[join_bid]


class TestShortCircuitWithNestedBranchOnRHS:
    """`_expand_short_circuit`'s RHS completion used `_add_stmt` unconditionally instead
    of `_emit_wrapper`, so when the RHS was ITSELF a branching expression (a nested
    short-circuit or ternary), its full text got restated on a single block -- the same
    false-path bug `_emit_wrapper` exists to prevent, reintroduced one level down.
    """

    def test_nested_or_inside_and_rhs_is_not_collapsed(self):
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) && (b(n) || c(n)); return r; }
          boolean a(int n) { return n > 0; }
          boolean b(int n) { return n < 9; }
          boolean c(int n) { return n < 3; }
        }
        """
        trace = _cfg(src, "t")
        for bid, txt in _trace_texts(trace).items():
            assert not (
                "b(n)" in txt and "c(n)" in txt
            ), f"block {bid} claims b(n) and c(n) BOTH run: {txt!r}"

    def test_nested_and_inside_or_rhs_is_not_collapsed(self):
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) || (b(n) && c(n)); return r; }
          boolean a(int n) { return n > 0; }
          boolean b(int n) { return n < 9; }
          boolean c(int n) { return n < 3; }
        }
        """
        trace = _cfg(src, "t")
        for bid, txt in _trace_texts(trace).items():
            assert not (
                "b(n)" in txt and "c(n)" in txt
            ), f"block {bid} claims b(n) and c(n) BOTH run: {txt!r}"

    def test_nested_ternary_inside_and_rhs_is_not_collapsed(self):
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) && (n > 0 ? b(n) : c(n)); return r; }
          boolean a(int n) { return n > 0; }
          boolean b(int n) { return n < 9; }
          boolean c(int n) { return n < 3; }
        }
        """
        trace = _cfg(src, "t")
        for bid, txt in _trace_texts(trace).items():
            assert not (
                "b(n)" in txt and "c(n)" in txt
            ), f"block {bid} claims b(n) and c(n) BOTH run: {txt!r}"

    def test_three_levels_of_nesting_no_block_holds_two_operands(self):
        """The elision must bottom out correctly at arbitrary depth: `_branching_spans`
        elides the whole nested subtree as one `...`, while each inner short-circuit elides
        one level further in. No block, at any level, may hold two of the four operands.
        """
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) && (b(n) || (c(n) && d(n))); return r; }
          boolean a(int n) { return n > 0; }
          boolean b(int n) { return n < 9; }
          boolean c(int n) { return n < 3; }
          boolean d(int n) { return n < 1; }
        }
        """
        trace = _cfg(src, "t")
        operands = ("a(n)", "b(n)", "c(n)", "d(n)")
        for bid, txt in _trace_texts(trace).items():
            present = [o for o in operands if o in txt]
            assert (
                len(present) < 2
            ), f"block {bid} holds multiple operands {present}: {txt!r}"

    def test_nested_rhs_still_branches_and_join_is_elided(self):
        """The fix must not suppress the nested `||`'s own expansion -- only its text
        re-echo. b()/c() must still be on separate blocks that rejoin, and the
        `a(n) && (...)` join wrapper must show the elided form, not both operands."""
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) && (b(n) || c(n)); return r; }
          boolean a(int n) { return n > 0; }
          boolean b(int n) { return n < 9; }
          boolean c(int n) { return n < 3; }
        }
        """
        trace = _cfg(src, "t")
        b_blk = _trace_block_with(trace, "b(n)")
        c_blk = _trace_block_with(trace, "c(n)")
        assert b_blk != c_blk, "the nested || must still branch into separate blocks"
        # b(n) TRUE must still SKIP c(n) -- the short-circuit itself must still work,
        # not just have its text suppressed.
        t_targets = {
            e["toBlock"]
            for e in trace["edges"]
            if e["fromBlock"] == b_blk and e.get("label") == "T"
        }
        assert (
            t_targets and c_blk not in t_targets
        ), "the nested ||'s T edge must still SKIP c(n)"

        texts = _trace_texts(trace)
        join_bid = next(
            bid for bid, txt in texts.items() if "boolean r" in txt and "=" in txt
        )
        assert (
            "b(n)" not in texts[join_bid] and "c(n)" not in texts[join_bid]
        ), f"join restates the nested operands: {texts[join_bid]!r}"
        assert "..." in texts[join_bid]

    def test_plain_non_branching_rhs_still_shows_its_text(self):
        """A non-branching RHS did not branch, so `_emit_wrapper` must add its full
        text -- this must keep working after the fix."""
        src = """
        class T {
          boolean t(int n) { boolean r = a(n) && b(n); return r; }
          boolean a(int n) { return n > 0; } boolean b(int n) { return n < 9; }
        }
        """
        trace = _cfg(src, "t")
        all_text = " ".join(_trace_texts(trace).values())
        assert "b(n)" in all_text, f"non-branching rhs text vanished: {all_text!r}"


# ── build_method_cfg: if/while/for/do-while conditions wired through _build_condition ──


class TestConditionsWithBranchingExpressions:
    def test_switch_expression_in_an_if_condition_is_expanded(self):
        src = """
        class T {
          void t(Object o) { if (switch (o) { case Integer i -> true; default -> false; }) { x(); } }
          void x() {}
        }
        """
        labels = [e.get("label", "") for e in _cfg(src, "t")["edges"]]
        assert (
            "case Integer i" in labels
        ), f"switch in an if-condition was not expanded: {labels}"

    def test_ternary_in_an_if_condition_is_expanded(self):
        src = """
        class T {
          void t(int n) { if (n > 0 ? a() : b()) { x(); } }
          boolean a() { return true; } boolean b() { return false; } void x() {}
        }
        """
        trace = _cfg(src, "t")
        assert _trace_block_with(trace, "a()") != _trace_block_with(
            trace, "b()"
        ), "ternary arms collapsed"


class TestLoopConditionIsReEvaluated:
    """THE TRAP. A loop condition runs EVERY iteration. Hoist its expansion before the header and
    the CFG says it runs once -- well-formed, renders fine, silently WRONG.

    Asserting merely that 'the ternary produced blocks' PASSES on the broken CFG. These tests
    assert the BACK EDGE's target, which is the only thing that distinguishes the two.
    """

    SRC = """
    class T {
      void t(int n) { while (n > 0 ? a() : b()) { body(); } }
      boolean a() { return true; } boolean b() { return false; } void body() {}
    }
    """

    def test_the_ternary_in_the_condition_is_expanded(self):
        trace = _cfg(self.SRC, "t")
        assert _trace_block_with(trace, "a()") != _trace_block_with(
            trace, "b()"
        ), "arms collapsed"

    def test_the_back_edge_targets_the_START_of_the_condition_expansion(self):
        """The body must loop back to where the condition BEGINS being evaluated -- i.e. to the
        block holding `n > 0` -- not to a later block inside the expansion. Otherwise the ternary
        is evaluated once and the CFG lies about every iteration after the first."""
        trace = _cfg(self.SRC, "t")
        body = _trace_block_with(trace, "body()")
        cond_start = _trace_block_with(trace, "n > 0")
        assert cond_start in _trace_succs(trace, body), (
            f"back edge from body must target the condition's FIRST block {cond_start}; "
            f"it goes to {_trace_succs(trace, body)}"
        )

    def test_continue_also_targets_the_start_of_the_condition(self):
        src = """
        class T {
          void t(int n) { while (n > 0 ? a() : b()) { if (n == 1) { continue; } body(); } }
          boolean a() { return true; } boolean b() { return false; } void body() {}
        }
        """
        trace = _cfg(src, "t")
        cont = _trace_block_with(trace, "continue;")
        cond_start = _trace_block_with(trace, "n > 0")
        assert cond_start in _trace_succs(
            trace, cont
        ), f"continue must re-enter the condition at {cond_start}, not {_trace_succs(trace, cont)}"


class TestForLoopConditionIsReEvaluated:
    """THE SAME TRAP as `TestLoopConditionIsReEvaluated`, for `for`. `_build_for` got the same
    header-first-block fix as `_build_while` (see its comment: 'a loop condition is re-evaluated
    EVERY iteration'), but nothing asserted the back edge's target for `for` -- every existing
    `for` test uses a plain condition (`i < n`), so a future hoist of the `for` condition's
    expansion before `header` would pass the whole suite silently.

    `_build_for` builds no separate 'update' block: `i++` is not modelled as its own block, and
    the body's exit edges go directly to `header` (confirmed by inspecting the builder's output
    for the SRC below). So the back edge here is body -> header, exactly like `while`.
    """

    SRC = """
    class T {
      void t(int n) { for (int i = 0; n > 0 ? a() : b(); i++) { body(); } }
      boolean a() { return true; } boolean b() { return false; } void body() {}
    }
    """

    def test_the_ternary_in_the_condition_is_expanded(self):
        trace = _cfg(self.SRC, "t")
        assert _trace_block_with(trace, "a()") != _trace_block_with(
            trace, "b()"
        ), "arms collapsed"

    def test_the_back_edge_targets_the_START_of_the_condition_expansion(self):
        """The body (after the update `i++`, which the builder does not model as its own
        block) must loop back to where the condition BEGINS being evaluated -- i.e. to the
        block holding `n > 0` -- not to a later block inside the ternary diamond. Otherwise the
        ternary is evaluated once and the CFG lies about every iteration after the first.
        """
        trace = _cfg(self.SRC, "t")
        body = _trace_block_with(trace, "body()")
        cond_start = _trace_block_with(trace, "n > 0")
        assert cond_start in _trace_succs(trace, body), (
            f"back edge from body must target the condition's FIRST block {cond_start}; "
            f"it goes to {_trace_succs(trace, body)}"
        )

    def test_continue_also_targets_the_start_of_the_condition(self):
        src = """
        class T {
          void t(int n) { for (int i = 0; n > 0 ? a() : b(); i++) { if (n == 1) { continue; } body(); } }
          boolean a() { return true; } boolean b() { return false; } void body() {}
        }
        """
        trace = _cfg(src, "t")
        cont = _trace_block_with(trace, "continue;")
        cond_start = _trace_block_with(trace, "n > 0")
        assert cond_start in _trace_succs(
            trace, cont
        ), f"continue must re-enter the condition at {cond_start}, not {_trace_succs(trace, cont)}"


class TestDoWhileLoopConditionIsReEvaluated:
    """THE SAME TRAP as `TestLoopConditionIsReEvaluated`, for `do-while`. A do-while's condition
    sits at the BOTTOM of the loop but is re-tested every iteration exactly like `while`'s: the
    body's fall-through and `continue` must both re-enter at `cond_block`, the FIRST block of the
    condition's expansion, not a later block inside the ternary diamond -- and the T outcome of
    the fully-expanded condition must lead back to the top of the body.
    """

    SRC = """
    class T {
      void t(int n) { do { body(); } while (n > 0 ? a() : b()); }
      boolean a() { return true; } boolean b() { return false; } void body() {}
    }
    """

    def test_the_ternary_in_the_condition_is_expanded(self):
        trace = _cfg(self.SRC, "t")
        assert _trace_block_with(trace, "a()") != _trace_block_with(
            trace, "b()"
        ), "arms collapsed"

    def test_the_back_edge_targets_the_START_of_the_condition_expansion(self):
        """The body's fall-through must reach where the condition BEGINS being evaluated --
        i.e. the block holding `n > 0` -- not a later block inside the ternary diamond. And the
        condition's true outcome must return to the top of the body, proving the diamond is
        wired for repeated re-evaluation rather than a one-shot test hoisted outside the loop.
        """
        trace = _cfg(self.SRC, "t")
        body = _trace_block_with(trace, "body();")
        cond_start = _trace_block_with(trace, "n > 0")
        assert cond_start in _trace_succs(trace, body), (
            f"body's fall-through must reach the condition's FIRST block {cond_start}; "
            f"it goes to {_trace_succs(trace, body)}"
        )
        t_edges = [
            e
            for e in trace["edges"]
            if e["fromBlock"] != body and e.get("label") == "T" and e["toBlock"] == body
        ]
        assert t_edges, (
            f"the condition's TRUE outcome must return to the body {body}, "
            f"proving re-evaluation, not a one-shot hoisted test: {trace['edges']}"
        )

    def test_continue_also_targets_the_start_of_the_condition(self):
        src = """
        class T {
          void t(int n) { do { if (n == 1) { continue; } body(); } while (n > 0 ? a() : b()); }
          boolean a() { return true; } boolean b() { return false; } void body() {}
        }
        """
        trace = _cfg(src, "t")
        cont = _trace_block_with(trace, "continue;")
        cond_start = _trace_block_with(trace, "n > 0")
        assert cond_start in _trace_succs(
            trace, cont
        ), f"continue must re-enter the condition at {cond_start}, not {_trace_succs(trace, cont)}"


class TestClassChain:
    def _root(self, src: str):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser

        return Parser(Language(tsjava.language())).parse(src.encode()).root_node

    def _ctor(self, root, inner_name: str):
        """The constructor_declaration whose enclosing class simple-name is inner_name."""
        from org.mojo.tools.java_src_cfg import _class_chain

        stack = [root]
        while stack:
            n = stack.pop()
            if n.type == "constructor_declaration" and _class_chain(n)[-1:] == [
                inner_name
            ]:
                return n
            stack.extend(n.children)
        raise AssertionError(f"no ctor with innermost class {inner_name}")

    def test_top_level_class_chain(self):
        from org.mojo.tools.java_src_cfg import _class_chain

        root = self._root("class Outer { Outer(){} }")
        assert _class_chain(self._ctor(root, "Outer")) == ["Outer"]

    def test_nested_class_chain_is_outermost_first(self):
        from org.mojo.tools.java_src_cfg import _class_chain

        root = self._root("class Outer { static class Inner { Inner(){} } }")
        assert _class_chain(self._ctor(root, "Inner")) == ["Outer", "Inner"]

    def test_method_in_anonymous_class_has_the_unmatchable_sentinel(self):
        """A method inside `new Runnable(){...}` must NOT inherit the enclosing class's chain,
        or it would falsely match that class. The chain carries the "" sentinel."""
        from org.mojo.tools.java_src_cfg import _class_chain

        root = self._root(
            "class Outer { void m(){ Runnable r = new Runnable(){ public void run(){} }; } }"
        )
        stack = [root]
        run = None
        while stack:
            n = stack.pop()
            if n.type == "method_declaration":
                nm = n.child_by_field_name("name")
                if nm and nm.text and nm.text.decode() == "run":
                    run = n
                    break
            stack.extend(n.children)
        assert run is not None
        assert "" in _class_chain(
            run
        ), "anonymous-class method must carry the unmatchable sentinel"


class TestClassMatches:
    def test_bare_simple_name_matches_innermost(self):
        from org.mojo.tools.java_src_cfg import _class_matches

        assert _class_matches("Inner", ["Outer", "Inner"])
        assert not _class_matches("Outer", ["Outer", "Inner"])

    def test_dollar_and_dot_are_equivalent(self):
        from org.mojo.tools.java_src_cfg import _class_matches

        assert _class_matches("Outer$Inner", ["Outer", "Inner"])
        assert _class_matches("Outer.Inner", ["Outer", "Inner"])

    def test_package_inclusive_chain_matches_by_exact_suffix(self):
        """`chain` now includes the file's package (see TestClassChainPackage). A bare, dotted,
        `$`-separated, or fully-qualified request all match by exact suffix; a request for the
        ENCLOSING class does not match the nested one."""
        from org.mojo.tools.java_src_cfg import _class_matches

        chain = ["com", "example", "Outer", "Inner"]
        assert _class_matches("Inner", chain)
        assert _class_matches("Outer.Inner", chain)
        assert _class_matches("Outer$Inner", chain)
        assert _class_matches("com.example.Outer$Inner", chain)
        assert not _class_matches("Outer", chain)

    def test_nested_request_does_not_match_unrelated_top_level_class(self):
        """THE BUG: a request for the NESTED `Outer.Inner` must not match an unrelated
        TOP-LEVEL `Inner` that merely shares the innermost simple name."""
        from org.mojo.tools.java_src_cfg import _class_matches

        assert not _class_matches("Outer.Inner", ["com", "example", "Inner"])

    def test_anonymous_sentinel_never_matches(self):
        from org.mojo.tools.java_src_cfg import _class_matches

        assert not _class_matches("Outer", ["Outer", ""])
        assert not _class_matches("", ["Outer", ""])


class TestFindAllMethodsScoped:
    SRC = """
    class Outer {
      Outer() { outerInit(); }
      void run() { outerRun(); }
      static class Inner {
        Inner() { innerInit(); }
        void run() { innerRun(); }
      }
    }
    """

    def _root(self):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser

        return Parser(Language(tsjava.language())).parse(self.SRC.encode()).root_node

    def test_unscoped_returns_all_same_name(self):
        from org.mojo.tools.java_src_cfg import _find_all_methods

        assert len(_find_all_methods(self._root(), "<init>")) == 2  # both ctors
        assert len(_find_all_methods(self._root(), "run")) == 2

    def test_scoped_to_outer(self):
        from org.mojo.tools.java_src_cfg import _find_all_methods, _class_chain

        ms = _find_all_methods(self._root(), "<init>", "Outer")
        assert len(ms) == 1 and _class_chain(ms[0]) == ["Outer"]

    def test_scoped_to_inner(self):
        from org.mojo.tools.java_src_cfg import _find_all_methods, _class_chain

        ms = _find_all_methods(self._root(), "run", "Inner")
        assert len(ms) == 1 and _class_chain(ms[0]) == ["Outer", "Inner"]


class TestClassChainPackage:
    """`_class_chain` prepends the file's package segments (a `package_declaration` child of
    the root `program`), driven through real parsed source rather than hand-built chains.
    """

    def _root(self, src: str):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser

        return Parser(Language(tsjava.language())).parse(src.encode()).root_node

    def test_no_package_declaration_keeps_class_only_chain(self):
        from org.mojo.tools.java_src_cfg import _class_chain

        root = self._root("class Outer { static class Inner { Inner(){} } }")
        stack = [root]
        ctor = None
        while stack:
            n = stack.pop()
            if n.type == "constructor_declaration":
                ctor = n
                break
            stack.extend(n.children)
        assert ctor is not None
        assert _class_chain(ctor) == ["Outer", "Inner"]

    def test_package_declaration_is_prepended_to_nested_class_chain(self):
        from org.mojo.tools.java_src_cfg import _class_chain

        root = self._root(
            "package com.example.app;"
            " class Outer { static class Inner { Inner(){} } }"
        )
        stack = [root]
        ctor = None
        while stack:
            n = stack.pop()
            if n.type == "constructor_declaration":
                ctor = n
                break
            stack.extend(n.children)
        assert ctor is not None
        assert _class_chain(ctor) == ["com", "example", "app", "Outer", "Inner"]

    def test_package_declaration_is_prepended_to_top_level_class_chain(self):
        from org.mojo.tools.java_src_cfg import _class_chain

        root = self._root("package com.example.app; class Inner { Inner(){} }")
        stack = [root]
        ctor = None
        while stack:
            n = stack.pop()
            if n.type == "constructor_declaration":
                ctor = n
                break
            stack.extend(n.children)
        assert ctor is not None
        assert _class_chain(ctor) == ["com", "example", "app", "Inner"]


class TestNestedVsTopLevelSameSimpleName:
    """Regression for the soundness bug in `_class_matches`'s original symmetric-tail
    comparison: a single package with a NESTED `Outer.Inner` and an unrelated TOP-LEVEL
    `Inner`, each with a distinguishable constructor body. A request for the qualified
    `Outer.Inner` must pin exactly the nested one -- under the old (buggy) code this returned
    BOTH constructors.
    """

    SRC = """
    package com.example.app;
    class Outer {
      static class Inner { Inner() { innerNested(); } }
    }
    class Inner { Inner() { innerTopLevel(); } }
    """

    def _root(self):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser

        return Parser(Language(tsjava.language())).parse(self.SRC.encode()).root_node

    def test_qualified_request_pins_exactly_the_nested_class(self):
        from org.mojo.tools.java_src_cfg import _find_all_methods

        matches = _find_all_methods(self._root(), "<init>", "Outer.Inner")
        assert len(matches) == 1
        assert b"innerNested" in matches[0].text

    def test_qualified_request_excludes_the_unrelated_top_level_class(self):
        from org.mojo.tools.java_src_cfg import _find_all_methods

        matches = _find_all_methods(self._root(), "<init>", "Outer.Inner")
        bodies = [m.text for m in matches]
        assert not any(b"innerTopLevel" in b for b in bodies)

    def test_bare_name_ambiguity_is_the_accepted_tradeoff(self):
        """Bare `Inner` matches BOTH by the innermost-suffix rule -- this ambiguity is
        accepted; only the qualified form disambiguates."""
        from org.mojo.tools.java_src_cfg import _find_all_methods

        matches = _find_all_methods(self._root(), "<init>", "Inner")
        assert len(matches) == 2


class TestBuildMethodCfgIsClassScoped:
    """The headline bug: build_method_cfg ignored class_name for SELECTION (used it only as a
    label), so it built the first same-named declaration in the file. These assert it now builds
    the REQUESTED class's declaration."""

    SRC = """
    class Outer {
      Outer() { outerInit(); }
      void run() { outerRun(); }
      static class Inner {
        Inner() { innerInit(); }
        void run() { innerRun(); }
      }
    }
    """

    def _cfg(self, cls, method):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser
        from org.mojo.tools.java_src_cfg import build_method_cfg, cfg_to_json

        src = self.SRC.encode()
        root = Parser(Language(tsjava.language())).parse(src).root_node
        return cfg_to_json(build_method_cfg(root, src, cls, method))["trace"]

    def _body(self, trace):
        return [s["text"] for b in trace["blocks"] for s in b["stmts"]]

    def test_outer_constructor(self):
        assert self._body(self._cfg("Outer", "<init>")) == ["outerInit();"]

    def test_inner_constructor_is_not_the_outer_one(self):
        # THE bug: this returned outerInit() before.
        assert self._body(self._cfg("Inner", "<init>")) == ["innerInit();"]

    def test_qualified_inner_constructor(self):
        assert self._body(self._cfg("Outer.Inner", "<init>")) == ["innerInit();"]

    def test_outer_and_inner_run_are_distinct(self):
        assert self._body(self._cfg("Outer", "run")) == ["outerRun();"]
        assert self._body(self._cfg("Inner", "run")) == ["innerRun();"]

    def test_sibling_top_level_classes(self):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser
        from org.mojo.tools.java_src_cfg import build_method_cfg, cfg_to_json

        src = b"class A { void foo(){ aWork(); } } class B { void foo(){ bWork(); } }"
        root = Parser(Language(tsjava.language())).parse(src).root_node
        a = cfg_to_json(build_method_cfg(root, src, "A", "foo"))["trace"]
        b = cfg_to_json(build_method_cfg(root, src, "B", "foo"))["trace"]
        atext = [s["text"] for blk in a["blocks"] for s in blk["stmts"]]
        btext = [s["text"] for blk in b["blocks"] for s in blk["stmts"]]
        assert atext == ["aWork();"] and btext == ["bWork();"]

    def test_unknown_class_raises(self):
        import pytest

        with pytest.raises(ValueError, match="not found"):
            self._cfg("Nope", "<init>")


class TestBuildMethodCfgAmbiguityFailsLoud:
    """Real overloads in ONE class with no --line must FAIL LOUD, not silently pick the first."""

    SRC = """
    class Foo {
      void process(int n) { viaInt(); }
      void process(String s) { viaStr(); }
    }
    """

    def _build(self, line_hint=0):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser
        from org.mojo.tools.java_src_cfg import build_method_cfg, cfg_to_json

        src = self.SRC.encode()
        root = Parser(Language(tsjava.language())).parse(src).root_node
        return cfg_to_json(build_method_cfg(root, src, "Foo", "process", line_hint))[
            "trace"
        ]

    def test_ambiguous_without_line_raises_naming_both_lines(self):
        import pytest

        with pytest.raises(ValueError) as e:
            self._build()
        msg = str(e.value)
        # both overload declaration lines are named, and the fix is stated
        assert "--line" in msg
        assert msg.count(":") >= 1  # names candidate lines; exact format checked below
        assert (
            "3" in msg and "4" in msg
        )  # process(int) @ line 3, process(String) @ line 4

    def test_line_hint_selects_the_right_overload(self):
        body = [s["text"] for b in self._build(3)["blocks"] for s in b["stmts"]]
        assert body == ["viaInt();"]
        body = [s["text"] for b in self._build(4)["blocks"] for s in b["stmts"]]
        assert body == ["viaStr();"]

    def test_line_hint_matching_no_declaration_raises(self):
        import pytest

        # Neither overload starts at line 99 (they start at lines 3 and 4).
        with pytest.raises(ValueError, match="99"):
            self._build(99)


class TestOverloadLinesScoped:
    def test_overload_lines_are_scoped_to_the_class(self):
        import tree_sitter_java as tsjava
        from tree_sitter import Language, Parser
        from org.mojo.tools.java_src_cfg import find_method_overload_lines

        src = b"class Outer { Outer(){} static class Inner { Inner(){} } }"
        root = Parser(Language(tsjava.language())).parse(src).root_node
        # Unscoped: both constructor lines.
        assert len(find_method_overload_lines(root, "<init>")) == 2
        # Scoped to Inner: only Inner's constructor line.
        assert len(find_method_overload_lines(root, "<init>", "Inner")) == 1


# ── CFG completeness gap audit ────────────────────────────────────────────────
#
# The classes below each demonstrate one confirmed gap in java-src-cfg's CFG
# representation. Each test currently FAILS -- that failure is the point: it
# pins down the gap so a future fix has something concrete to turn green.
# Two other suspected gaps (local classes, anonymous-class methods) were
# empirically verified to already work correctly; those got confirming
# regression tests instead of gap tests -- see TestLocalClassMethodIsAddressable
# and TestAnonymousClassMethodIsAddressableViaLineHint below.


class TestTryWithResourcesResourceIsInvisible:
    """`_build_try` reads only `body` for both `try_statement` and
    `try_with_resources_statement` -- `resource_specification` is never read. The
    resource declaration, and any exception from its implicit close(), is completely
    absent from the CFG."""

    SRC = """
    class T {
      void m() {
        try (AutoCloseable a = open()) {
          risky();
        } catch (Exception e) {
          recover();
        }
      }
    }
    """

    def test_resource_declaration_appears_somewhere_in_the_cfg(self):
        trace = _cfg(self.SRC, "m")
        all_texts = " ".join(s["text"] for b in trace["blocks"] for s in b["stmts"])
        assert "open()" in all_texts, (
            "try-with-resources resource declaration is completely absent from the "
            f"CFG: {all_texts!r}"
        )


class TestGuardedSwitchPatternFallthrough:
    """Was a gap; now fixed. A guarded pattern case (`case T x when cond ->`) used to be
    wired as ONE edge carrying the whole `switch_label` (pattern + guard) as its text.
    Now the pattern match dispatches into a dedicated guard-test block that branches: T
    to the guarded body, F onward to the NEXT case (real Java 21 guard-false fallthrough).
    Nested branching inside the guard (`when a && b`) is expanded into its own diamond.
    """

    SRC = """
    class T {
      int m(Object o) {
        return switch (o) {
          case Integer i when i > 0 -> 1;
          case Integer i -> 2;
          default -> 0;
        };
      }
    }
    """

    GUARD_AND_SRC = """
    class T {
      int m(Object o) {
        return switch (o) {
          case Integer i when i > 0 && i < 10 -> 1;
          default -> 0;
        };
      }
    }
    """

    def test_guard_is_its_own_test_block_branching_true_and_false(self):
        trace = _cfg(self.SRC, "m")
        texts = _trace_texts(trace)
        guard_block = _trace_block_with(trace, "i > 0")
        t_edge = next(
            e
            for e in trace["edges"]
            if e["fromBlock"] == guard_block and e.get("label") == "T"
        )
        f_edge = next(
            e
            for e in trace["edges"]
            if e["fromBlock"] == guard_block and e.get("label") == "F"
        )
        # T -> the guarded body (`-> 1`); F -> the next case's arm (`-> 2`).
        assert "1" in texts[t_edge["toBlock"]], "guard-true must reach the guarded body"
        assert "2" in texts[f_edge["toBlock"]], (
            "guard-false must fall through to the next case, not to the guarded body: "
            f"{trace['edges']}"
        )

    def test_pattern_match_edge_dispatches_into_the_guard_block(self):
        trace = _cfg(self.SRC, "m")
        guard_block = _trace_block_with(trace, "i > 0")
        into_guard = [e for e in trace["edges"] if e["toBlock"] == guard_block]
        assert any(
            e.get("label") == "case Integer i" for e in into_guard
        ), f"pattern match must dispatch into the guard block: {into_guard}"

    def test_branching_guard_expands_into_a_diamond(self):
        trace = _cfg(self.GUARD_AND_SRC, "m")
        # `i > 0 && i < 10` must not collapse into one block: the two operands sit on
        # separate blocks, and a false left operand short-circuits past the right.
        left = _trace_block_with(trace, "i > 0")
        right = _trace_block_with(trace, "i < 10")
        assert left != right, "short-circuit guard operands collapsed into one block"
        assert right in _trace_succs(
            trace, left
        ), "guard's left operand must lead to the right operand on the true branch"


class TestAssertStatementBranching:
    """`assert_statement` has no dispatch arm in `_build_stmts` -- it falls to the
    generic `else`, which treats it as a single straight-line statement. Real Java
    semantics: a false condition throws `AssertionError`, which should interact with an
    enclosing `finally` exactly like any other throw."""

    SRC = """
    class T {
      void m(int x) {
        try {
          assert x > 0 : "must be positive";
          ok();
        } finally {
          cleanup();
        }
      }
    }
    """

    def test_assert_produces_a_branch_not_a_straight_line(self):
        trace = _cfg(self.SRC, "m")
        assert_block = next(
            b["id"]
            for b in trace["blocks"]
            if any("assert" in s["text"] for s in b["stmts"])
        )
        outgoing_labels = {
            e.get("label", "") for e in trace["edges"] if e["fromBlock"] == assert_block
        }
        assert outgoing_labels != {""}, (
            "assert statement produces a single unconditional edge -- the "
            f"AssertionError-on-false path is unmodeled: {trace['edges']}"
        )


class TestInitializerBlockIsUnaddressable:
    """`_find_all_methods` only matches `method_declaration`/`constructor_declaration` --
    a static or instance initializer block has no node type it can ever select, so there
    is no way to build a CFG rooted at one."""

    def test_static_initializer_has_no_selectable_cfg_root(self):
        src = "class T { static { compute(); } }"
        tree = _parse(src)
        cfg = build_method_cfg(tree.root_node, src.encode(), "T", "<clinit>")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any(
            "compute" in t for t in all_texts
        ), "static initializer block has no CFG root under any selector"

    def test_instance_initializer_has_no_selectable_cfg_root(self):
        src = "class T { { compute(); } }"
        tree = _parse(src)
        cfg = build_method_cfg(tree.root_node, src.encode(), "T", "<init>")
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any(
            "compute" in t for t in all_texts
        ), "instance initializer block has no CFG root under any selector"


class TestYieldTerminatesItsArm:
    """`yield` has no dispatch arm in `_build_stmts` -- unlike `return`/`throw`, it never
    calls `_jump`/stops the walk. A block arm with a branch BEFORE its final `yield`
    (`if (...) { yield a(); } yield b();`) wires a false edge straight from the first
    yield into the second, asserting both run on one path -- the same class of bug
    already fixed for ternary and short-circuit operators, not yet applied here."""

    SRC = """
    class T {
      int m(int x) {
        return switch (x) {
          case 1 -> {
            if (x > 10) {
              yield big();
            }
            yield small();
          }
          default -> 0;
        };
      }
    }
    """

    def test_yield_does_not_fall_through_to_the_next_yield(self):
        trace = _cfg(self.SRC, "m")
        big_block = _trace_block_with(trace, "yield big")
        small_block = _trace_block_with(trace, "yield small")
        assert small_block not in _trace_succs(trace, big_block), (
            "yield does not terminate its arm -- control falls through from "
            f"'yield big()' straight into 'yield small()': {trace['edges']}"
        )


class TestLocalClassMethodIsAddressable:
    """Not a gap -- verified working. A method-local class's own method IS reachable
    and builds a correct CFG; this pins the behavior down now that it has a test."""

    SRC = """
    class T {
      void m() {
        class Local {
          void run(int x) {
            if (x > 0) {
              pos();
            } else {
              neg();
            }
          }
        }
      }
    }
    """

    def test_local_class_method_builds_a_correct_cfg(self):
        trace = _cfg(self.SRC, "run", cls="Local")
        cond_block = _trace_block_with(trace, "x > 0")
        pos_block = _trace_block_with(trace, "pos()")
        neg_block = _trace_block_with(trace, "neg()")
        t_edges = [
            e
            for e in trace["edges"]
            if e["fromBlock"] == cond_block and e.get("label") == "T"
        ]
        f_edges = [
            e
            for e in trace["edges"]
            if e["fromBlock"] == cond_block and e.get("label") == "F"
        ]
        assert len(t_edges) == 1 and t_edges[0]["toBlock"] == pos_block
        assert len(f_edges) == 1 and f_edges[0]["toBlock"] == neg_block


class TestLambdaBodyIsAddressable:
    """Was a confirmed gap; now fixed. A lambda body carries no name, so it is selected
    with the synthetic method name `<lambda>` plus a `line_hint` picking which lambda.
    Both a block body (`x -> { ... }`) and an expression body (`x -> expr`) build a real
    CFG with the branching inside it."""

    BLOCK_SRC = """
    class T {
      void m() {
        java.util.function.Function<Integer, Integer> f = x -> {
          if (x > 0) {
            return pos(x);
          }
          return neg(x);
        };
      }
    }
    """

    EXPR_SRC = """
    class T {
      void m() {
        java.util.function.Function<Integer, Integer> f = x -> x > 0 ? pos(x) : neg(x);
      }
    }
    """

    def _lambda_line(self, tree) -> int:
        return next(
            n.start_point[0] + 1 for n in _find_all_methods(tree.root_node, "<lambda>")
        )

    def test_block_bodied_lambda_builds_its_branch(self):
        tree = _parse(self.BLOCK_SRC)
        cfg = build_method_cfg(
            tree.root_node,
            self.BLOCK_SRC.encode(),
            "T",
            "<lambda>",
            line_hint=self._lambda_line(tree),
        )
        trace = cfg_to_json(cfg)["trace"]
        cond = _trace_block_with(trace, "x > 0")
        t_edge = next(
            e
            for e in trace["edges"]
            if e["fromBlock"] == cond and e.get("label") == "T"
        )
        f_edge = next(
            e
            for e in trace["edges"]
            if e["fromBlock"] == cond and e.get("label") == "F"
        )
        assert "pos(x)" in _trace_texts(trace)[t_edge["toBlock"]]
        assert "neg(x)" in _trace_texts(trace)[f_edge["toBlock"]]

    def test_expression_bodied_lambda_builds_its_branch(self):
        tree = _parse(self.EXPR_SRC)
        cfg = build_method_cfg(
            tree.root_node,
            self.EXPR_SRC.encode(),
            "T",
            "<lambda>",
            line_hint=self._lambda_line(tree),
        )
        trace = cfg_to_json(cfg)["trace"]
        # The two arms of the ternary must not collapse into one block.
        for bid, txt in _trace_texts(trace).items():
            assert not (
                "pos(x)" in txt and "neg(x)" in txt
            ), f"expression-lambda ternary arms collapsed in {bid}: {txt!r}"


class TestAnonymousClassMethodIsAddressableViaLineHint:
    """Not a gap -- verified working, though non-obvious. `_class_matches` only rejects
    the anonymous-class `""` sentinel when `class_name` is non-empty; passing an EMPTY
    class_name (unscoped lookup) plus a `line_hint` to disambiguate from any same-named
    method elsewhere reaches the anonymous class's method and builds a correct CFG. The
    CLI's `--class` is required but accepts an empty string, so `--class "" --method run
    --line <n>` already works today."""

    SRC = """
    class T {
      void make() {
        Runnable r = new Runnable() {
          public void run() {
            if (ready()) {
              go();
            } else {
              wait_();
            }
          }
        };
      }
    }
    """

    def test_unscoped_class_name_plus_line_hint_reaches_the_anonymous_method(self):
        tree = _parse(self.SRC)
        run_line = next(
            n.start_point[0] + 1 for n in _find_all_methods(tree.root_node, "run")
        )
        cfg = build_method_cfg(
            tree.root_node, self.SRC.encode(), "", "run", line_hint=run_line
        )
        all_texts = [s["text"] for b in cfg.blocks for s in b.stmts]
        assert any("go" in t for t in all_texts)
        assert any("wait_" in t for t in all_texts)


# ── structure tree ────────────────────────────────────────────────────────────


class TestStructure:
    def _cfg(self, src: str, method: str = "m"):
        tree = _parse(src)
        return build_method_cfg(tree.root_node, src.encode(), "C", method)

    def test_a_method_with_no_control_flow_has_a_bare_method_root(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m() {\n"
            "    int x = 1;\n"
            "    foo(x);\n"
            "  }\n"
            "}\n"
        )
        assert cfg.structure.kind == "method"
        assert cfg.structure.line == 2
        assert cfg.structure.parts == ()
        assert cfg.structure.children == ()

    def test_structure_is_present_in_the_json_even_when_empty(self):
        cfg = self._cfg("class C {\n  void m() {\n    foo();\n  }\n}\n")
        structure = cfg_to_json(cfg)["trace"]["structure"]
        assert structure == {
            "kind": "method",
            "line": 2,
            "text": "",
            "parts": {},
            "children": [],
        }

    def test_open_and_close_nest_constructs_on_the_stack(self):
        b = _Builder()
        b.open_construct("method", 1)
        b.open_construct("loop:while", 3)
        b.set_part("body", "B2")
        b.open_construct("if", 4)
        b.set_part("then", "B3")
        b.close_construct()
        b.close_construct()
        b.close_construct()

        root = b.to_cfg("C", "m").structure
        loop = root.children[0]
        assert (loop.kind, loop.line, loop.parts) == (
            "loop:while",
            3,
            (("body", "B2"),),
        )
        assert [c.kind for c in loop.children] == ["if"]
        assert loop.children[0].parts == (("then", "B3"),)

    def test_set_part_applies_to_the_innermost_open_construct(self):
        b = _Builder()
        b.open_construct("method", 1)
        b.open_construct("loop:for", 2)
        b.open_construct("if", 3)
        b.set_part("then", "B9")
        b.close_construct()
        b.set_part("body", "B4")
        b.close_construct()
        b.close_construct()

        loop = b.to_cfg("C", "m").structure.children[0]
        assert loop.parts == (("body", "B4"),)
        assert loop.children[0].parts == (("then", "B9"),)

    def test_an_if_records_its_then_and_else_entry_blocks(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int x) {\n"
            "    if (x > 0) {\n"
            "      a();\n"
            "    } else {\n"
            "      b();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        node = cfg.structure.children[0]
        assert node.kind == "if"
        assert node.line == 3
        roles = dict(node.parts)
        assert set(roles) == {"then", "else"}

        # The recorded blocks must be the real arms: the then-block holds a(), the else-block b().
        text_of = {b.id: [s["text"] for s in b.stmts] for b in cfg.blocks}
        assert text_of[roles["then"]] == ["a();"]
        assert text_of[roles["else"]] == ["b();"]

    def test_an_if_without_an_else_records_only_then(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int x) {\n"
            "    if (x > 0) {\n"
            "      a();\n"
            "    }\n"
            "    c();\n"
            "  }\n"
            "}\n"
        )
        node = cfg.structure.children[0]
        roles = dict(node.parts)
        assert set(roles) == {"then"}

        text_of = {b.id: [s["text"] for s in b.stmts] for b in cfg.blocks}
        assert text_of[roles["then"]] == ["a();"]

    def test_sibling_ifs_are_siblings_in_the_tree(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int x) {\n"
            "    if (x > 0) { a(); }\n"
            "    if (x > 1) { b(); }\n"
            "  }\n"
            "}\n"
        )
        assert [c.kind for c in cfg.structure.children] == ["if", "if"]
        assert [c.line for c in cfg.structure.children] == [3, 4]

    def test_a_while_loop_records_header_body_and_exit(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int n) {\n"
            "    while (n > 0) {\n"
            "      a();\n"
            "    }\n"
            "    done();\n"
            "  }\n"
            "}\n"
        )
        node = cfg.structure.children[0]
        assert (node.kind, node.line) == ("loop:while", 3)
        roles = dict(node.parts)
        assert set(roles) == {"header", "body", "exit"}

        text_of = {b.id: [s["text"] for s in b.stmts] for b in cfg.blocks}
        assert text_of[roles["body"]] == ["a();"]
        assert text_of[roles["exit"]] == ["done();"]
        # The header carries the condition and is the target of the back edge.
        assert any(
            e.from_id != roles["header"] and e.to_id == roles["header"]
            for e in cfg.edges
        )

    @pytest.mark.parametrize(
        "src,kind",
        [
            ("for (int i = 0; i < n; i++) { a(); }", "loop:for"),
            ("for (String s : list) { a(); }", "loop:for"),
            ("do { a(); } while (n > 0);", "loop:do"),
        ],
    )
    def test_every_loop_form_is_recorded_with_its_kind(self, src, kind):
        cfg = self._cfg("class C {\n  void m(int n) {\n    " + src + "\n  }\n}\n")
        node = cfg.structure.children[0]
        assert (node.kind, node.line) == (kind, 3)
        assert set(dict(node.parts)) == {"header", "body", "exit"}

    def test_a_loop_containing_an_if_nests_the_if_beneath_it(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int n) {\n"
            "    while (n > 0) {\n"
            "      if (n > 5) {\n"
            "        a();\n"
            "      }\n"
            "      b();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        assert [c.kind for c in cfg.structure.children] == ["loop:while"]
        loop = cfg.structure.children[0]
        assert [c.kind for c in loop.children] == ["if"]
        assert loop.children[0].line == 4
        # The if's then-block is a different block from the loop's body entry — nesting is real,
        # not two constructs pointing at the same block.
        assert dict(loop.children[0].parts)["then"] != dict(loop.parts)["body"]

    def test_a_switch_records_one_part_per_arm(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int k) {\n"
            "    switch (k) {\n"
            "      case 1: a(); break;\n"
            "      case 2: b(); break;\n"
            "      default: c();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        node = cfg.structure.children[0]
        assert (node.kind, node.line) == ("switch", 3)
        roles = dict(node.parts)
        assert set(roles) == {"arm:0", "arm:1", "default"}

        text_of = {b.id: [s["text"] for s in b.stmts] for b in cfg.blocks}
        assert text_of[roles["arm:0"]][0] == "a();"
        assert text_of[roles["arm:1"]][0] == "b();"
        assert text_of[roles["default"]][0] == "c();"

    def test_a_switch_without_a_default_records_only_arms(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int k) {\n"
            "    switch (k) {\n"
            "      case 1: a(); break;\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        assert set(dict(cfg.structure.children[0].parts)) == {"arm:0"}

    def test_a_default_in_the_middle_does_not_shift_later_arm_numbers(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int k) {\n"
            "    switch (k) {\n"
            "      case 1 -> a();\n"
            "      default -> c();\n"
            "      case 2 -> b();\n"
            "    }\n"
            "  }\n"
            "}\n"
        )
        roles = dict(cfg.structure.children[0].parts)
        assert set(roles) == {"arm:0", "default", "arm:1"}

        text_of = {b.id: [s["text"] for s in b.stmts] for b in cfg.blocks}
        assert text_of[roles["arm:0"]][0] == "a();"
        assert text_of[roles["arm:1"]][0] == "b();"
        assert text_of[roles["default"]][0] == "c();"


class TestStatementSpan:
    """A statement spanning several lines must claim all of them.

    javac attributes bytecode to each chained call's own line, so a fluent chain written across
    five lines produces events on all five. Recording only the start line left every interior line
    unmatchable -- 37% of body items on a real class.
    """

    def _cfg(self, src: str):
        tree = _parse(src)
        return build_method_cfg(tree.root_node, src.encode(), "C", "m")

    def test_a_multi_line_chain_records_its_last_line(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m() {\n"
            "    return list.stream()\n"
            "        .filter(x -> x > 0)\n"
            "        .findFirst();\n"
            "  }\n"
            "}\n"
        )
        stmt = cfg.blocks[0].stmts[0]
        assert (stmt["line"], stmt["endLine"]) == (3, 5)

    def test_a_single_line_statement_starts_and_ends_on_it(self):
        cfg = self._cfg("class C {\n  void m() {\n    foo();\n  }\n}\n")
        stmt = cfg.blocks[0].stmts[0]
        assert (stmt["line"], stmt["endLine"]) == (3, 3)

    def test_the_span_is_in_the_json(self):
        cfg = self._cfg("class C {\n  void m() {\n    foo();\n  }\n}\n")
        stmts = cfg_to_json(cfg)["trace"]["blocks"][0]["stmts"]
        assert stmts[0]["endLine"] == 3


class TestConstructText:
    """A construct records the source of the thing it tests.

    "if @45 → not taken" tells a reader nothing: a line number is not a condition. The text is
    known when the construct is built, so it is recorded there rather than looked up later.
    """

    def _cfg(self, src: str):
        tree = _parse(src)
        return build_method_cfg(tree.root_node, src.encode(), "C", "m")

    def test_an_if_records_its_condition(self):
        cfg = self._cfg(
            "class C {\n  void m(int x) {\n    if (x > 0) { a(); }\n  }\n}\n"
        )
        assert cfg.structure.children[0].text == "x > 0"

    def test_a_while_records_its_condition(self):
        cfg = self._cfg(
            "class C {\n  void m(int n) {\n    while (n > 0) { a(); }\n  }\n}\n"
        )
        assert cfg.structure.children[0].text == "n > 0"

    def test_a_for_records_its_condition(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int n) {\n"
            "    for (int i = 0; i < n; i++) { a(); }\n"
            "  }\n"
            "}\n"
        )
        assert cfg.structure.children[0].text == "i < n"

    def test_a_switch_records_its_selector(self):
        cfg = self._cfg(
            "class C {\n"
            "  void m(int k) {\n"
            "    switch (k) {\n      case 1: a(); break;\n    }\n"
            "  }\n"
            "}\n"
        )
        assert cfg.structure.children[0].text == "k"

    def test_the_text_is_in_the_json(self):
        cfg = self._cfg(
            "class C {\n  void m(int x) {\n    if (x > 0) { a(); }\n  }\n}\n"
        )
        node = cfg_to_json(cfg)["trace"]["structure"]["children"][0]
        assert node["text"] == "x > 0"


class TestOverloadParamTypes:
    """Declaration lines paired with their parameter type names, to match a bytecode descriptor."""

    SRC = (
        "class C {\n"
        "  int f(String s) { return 1; }\n"
        "  int f(Optional<Integer> o) { return 2; }\n"
        "  int f(int a, long[] b) { return 3; }\n"
        "  int g() { return 4; }\n"
        "}\n"
    )

    def _types(self, method):
        tree = _parse(self.SRC)
        return find_method_param_types(tree.root_node, method, "C")

    def test_each_overload_is_paired_with_its_parameter_types(self):
        assert self._types("f") == {
            2: ("String",),
            3: ("Optional",),
            4: ("int", "long"),
        }

    def test_generics_are_reduced_to_the_base_type(self):
        assert self._types("f")[3] == ("Optional",)

    def test_an_array_parameter_reports_its_element_type(self):
        assert self._types("f")[4] == ("int", "long")

    def test_a_method_with_no_parameters_reports_an_empty_tuple(self):
        assert self._types("g") == {5: ()}
