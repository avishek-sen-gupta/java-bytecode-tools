"""JSON → intermediate model extraction (pure functions).

Extracts CFG and DDG JSON into frozen dataclasses for the Prolog fact emitter.
"""

import re
from dataclasses import dataclass
from itertools import count

from prolog_model import (
    AssignExprStmt,
    CallFact,
    CfgBlock,
    CfgEdge,
    CfgFacts,
    CfgTrap,
    ClassEntry,
    DataFlowEdge,
    DdgFacts,
    EdgeType,
    FieldEntry,
    FlowKind,
    HeapFlowEdge,
    IdRegistry,
    IdentityStmt,
    InvokeStmt,
    MethodEntry,
    PrologFactBase,
    ReturnExprStmt,
    ReturnVoidStmt,
)

# === Result Types ===


@dataclass(frozen=True)
class CfgExtractResult:
    """Result of CFG JSON extraction."""

    cfg: CfgFacts
    registry: IdRegistry
    calls: tuple[CallFact, ...]


@dataclass(frozen=True)
class DdgExtractResult:
    """Result of DDG JSON extraction."""

    ddg: DdgFacts
    registry: IdRegistry


# === Signature Parsing ===

_SIG_PATTERN = re.compile(r"<([^:]+):\s+(\S+)\s+(\w+)\(([^)]*)\)>")
_FIELD_SIG_PATTERN = re.compile(r"<([^:]+):\s+(\S+)\s+(\w+)>")
_IDENTITY_PATTERN = re.compile(
    r"(\w+)\s*:=\s*@(parameter(\d+)|this|caughtexception):\s*(.*)"
)
_RECEIVER_PATTERN = re.compile(r"\w+invoke\s+(\w+)\.<")
_RETURN_VAR_PATTERN = re.compile(r"return\s+(\S+)")
_ASSIGN_PATTERN = re.compile(r"(\w+)\s*=\s*(.*)")


def parse_method_signature(sig: str) -> dict:
    """Parse a Soot method signature into components."""
    m = _SIG_PATTERN.match(sig)
    assert m, f"Invalid method signature: {sig}"
    params_str = m.group(4).strip()
    param_types = (
        tuple(p.strip() for p in params_str.split(",") if p.strip())
        if params_str
        else ()
    )
    return {
        "class": m.group(1),
        "method": m.group(3),
        "return_type": m.group(2),
        "param_types": param_types,
    }


def _parse_field_signature(sig: str) -> dict:
    """Parse a Soot field signature into components."""
    m = _FIELD_SIG_PATTERN.match(sig)
    assert m, f"Invalid field signature: {sig}"
    return {
        "class": m.group(1),
        "field_type": m.group(2),
        "name": m.group(3),
    }


# === ID Builder ===


class _IdBuilder:
    """Mutable builder for generating short IDs and collecting registry entries."""

    def __init__(self):
        self._method_counter = count(1)
        self._class_counter = count(1)
        self._field_counter = count(1)
        self._expr_counter = count(1)
        self._methods: dict[str, MethodEntry] = {}
        self._classes: dict[str, ClassEntry] = {}
        self._fields: dict[str, FieldEntry] = {}
        self._entry_points: set[str] = set()

    def register_method(self, sig: str) -> str:
        if sig in self._methods:
            return self._methods[sig].id
        parsed = parse_method_signature(sig)
        class_id = self.register_class(parsed["class"])
        mid = f"m{next(self._method_counter)}"
        self._methods[sig] = MethodEntry(
            id=mid,
            signature=sig,
            class_id=class_id,
            name=parsed["method"],
            return_type=parsed["return_type"],
            param_types=parsed["param_types"],
        )
        return mid

    def register_class(self, fqcn: str) -> str:
        if fqcn in self._classes:
            return self._classes[fqcn].id
        cid = f"c{next(self._class_counter)}"
        package = fqcn.rsplit(".", 1)[0] if "." in fqcn else ""
        short_name = fqcn.rsplit(".", 1)[-1]
        self._classes[fqcn] = ClassEntry(
            id=cid, fqcn=fqcn, package=package, short_name=short_name
        )
        return cid

    def register_field(self, sig: str) -> str:
        if sig in self._fields:
            return self._fields[sig].id
        parsed = _parse_field_signature(sig)
        class_id = self.register_class(parsed["class"])
        fid = f"f{next(self._field_counter)}"
        self._fields[sig] = FieldEntry(
            id=fid,
            signature=sig,
            class_id=class_id,
            name=parsed["name"],
            field_type=parsed["field_type"],
        )
        return fid

    def next_expr_id(self) -> str:
        return f"e{next(self._expr_counter)}"

    def mark_entry_point(self, method_id: str):
        self._entry_points.add(method_id)

    def build(self) -> IdRegistry:
        return IdRegistry(
            methods=frozenset(self._methods.values()),
            classes=frozenset(self._classes.values()),
            fields=frozenset(self._fields.values()),
            entry_points=frozenset(self._entry_points),
        )


# === CFG Extraction ===


def _label_to_edge_type(label: str) -> EdgeType:
    if label == "T":
        return EdgeType.TRUE
    if label == "F":
        return EdgeType.FALSE
    return EdgeType.UNCONDITIONAL


def _walk_cfg_trace(
    trace: dict, ep: str, method_id: str, builder: _IdBuilder, ref_index: dict
) -> tuple[list, list, list, list]:
    """Recursively walk a CFG trace, collecting blocks, edges, traps, calls."""
    blocks = [
        CfgBlock(entry_point=ep, method_id=method_id, block_id=block["id"])
        for block in trace.get("blocks", [])
    ]

    edges = [
        CfgEdge(
            entry_point=ep,
            method_id=method_id,
            from_block=edge["fromBlock"],
            to_block=edge["toBlock"],
            edge_type=_label_to_edge_type(edge.get("label", "")),
        )
        for edge in trace.get("edges", [])
    ]

    traps = [
        CfgTrap(
            entry_point=ep,
            method_id=method_id,
            handler_block=trap["handler"],
            exception_type=trap["type"],
            covered_blocks=frozenset(trap.get("coveredBlocks", [])),
        )
        for trap in trace.get("traps", [])
    ]

    calls = []
    for child in trace.get("children", []):
        child_sig = child["methodSignature"]
        child_mid = builder.register_method(child_sig)
        calls.append(
            CallFact(
                entry_point=ep,
                caller_method_id=method_id,
                callee_method_id=child_mid,
                call_site_line=child.get("callSiteLine", -1),
            )
        )
        child_trace = (
            ref_index.get(child_sig, child) if child.get("ref", False) else child
        )
        cb, ce, ct, cc = _walk_cfg_trace(child_trace, ep, child_mid, builder, ref_index)
        blocks.extend(cb)
        edges.extend(ce)
        traps.extend(ct)
        calls.extend(cc)

    return blocks, edges, traps, calls


def extract_cfg(cfg_json: dict) -> CfgExtractResult:
    """Extract CFG JSON into intermediate model."""
    builder = _IdBuilder()
    trace = cfg_json["trace"]

    root_sig = trace["methodSignature"]
    root_mid = builder.register_method(root_sig)
    builder.mark_entry_point(root_mid)

    blocks, edges, traps, calls = _walk_cfg_trace(
        trace, root_mid, root_mid, builder, cfg_json.get("refIndex", {})
    )

    return CfgExtractResult(
        cfg=CfgFacts(
            blocks=tuple(blocks),
            edges=tuple(edges),
            traps=tuple(traps),
        ),
        registry=builder.build(),
        calls=tuple(calls),
    )


# === DDG Statement Parsing ===


def _parse_identity_stmt(
    ep: str, method_id: str, stmt_id: str, line: int, stmt_text: str
) -> IdentityStmt:
    m = _IDENTITY_PATTERN.match(stmt_text)
    assert m, f"Invalid identity statement: {stmt_text}"
    var = m.group(1)
    binding = m.group(2)
    param_index = (
        int(m.group(3))
        if binding.startswith("parameter")
        else (-1 if binding == "this" else -2)
    )
    return IdentityStmt(
        entry_point=ep,
        method_id=method_id,
        stmt_id=stmt_id,
        line=line,
        var=var,
        param_index=param_index,
    )


def _parse_invoke_stmt(
    ep: str,
    method_id: str,
    stmt_id: str,
    line: int,
    stmt_text: str,
    call_info: dict,
    builder: _IdBuilder,
) -> InvokeStmt:
    target_sig = call_info.get("target", "")
    target_mid = builder.register_method(target_sig) if target_sig else ""
    m = _RECEIVER_PATTERN.match(stmt_text)
    receiver = m.group(1) if m else "no_receiver"
    return InvokeStmt(
        entry_point=ep,
        method_id=method_id,
        stmt_id=stmt_id,
        line=line,
        target_method_id=target_mid,
        receiver_var=receiver,
    )


def _parse_return_stmt(
    ep: str,
    method_id: str,
    stmt_id: str,
    line: int,
    stmt_text: str,
    builder: _IdBuilder,
) -> ReturnExprStmt | ReturnVoidStmt:
    m = _RETURN_VAR_PATTERN.match(stmt_text)
    if m:
        return ReturnExprStmt(
            entry_point=ep,
            method_id=method_id,
            stmt_id=stmt_id,
            line=line,
            expr_id=builder.next_expr_id(),
        )
    return ReturnVoidStmt(
        entry_point=ep, method_id=method_id, stmt_id=stmt_id, line=line
    )


def _parse_assign_stmt(
    ep: str,
    method_id: str,
    stmt_id: str,
    line: int,
    stmt_text: str,
    builder: _IdBuilder,
) -> AssignExprStmt:
    m = _ASSIGN_PATTERN.match(stmt_text)
    lhs_var = m.group(1) if m else ""
    return AssignExprStmt(
        entry_point=ep,
        method_id=method_id,
        stmt_id=stmt_id,
        line=line,
        lhs_var=lhs_var,
        expr_id=builder.next_expr_id(),
    )


def _parse_ddg_stmt(
    ep: str,
    method_id: str,
    stmt_id: str,
    line: int,
    kind: str,
    stmt_text: str,
    call_info: dict,
    builder: _IdBuilder,
):
    """Dispatch DDG statement parsing by kind."""
    match kind:
        case "IDENTITY":
            return _parse_identity_stmt(ep, method_id, stmt_id, line, stmt_text)
        case "INVOKE":
            return _parse_invoke_stmt(
                ep, method_id, stmt_id, line, stmt_text, call_info, builder
            )
        case "RETURN":
            return _parse_return_stmt(ep, method_id, stmt_id, line, stmt_text, builder)
        case "ASSIGN":
            return _parse_assign_stmt(ep, method_id, stmt_id, line, stmt_text, builder)
        case "ASSIGN_INVOKE":
            return _parse_invoke_stmt(
                ep, method_id, stmt_id, line, stmt_text, call_info, builder
            )
    return None


# === DDG Extraction ===


def extract_ddg(ddg_json: dict) -> DdgExtractResult:
    """Extract DDG JSON into intermediate model."""
    builder = _IdBuilder()

    root_sig = ddg_json["metadata"]["root"]
    for node in ddg_json["calltree"]["nodes"]:
        builder.register_method(node["id"])

    root_mid = builder.register_method(root_sig)
    builder.mark_entry_point(root_mid)
    ep = root_mid

    statements = [
        stmt
        for node in ddg_json["ddg"]["nodes"]
        if (
            stmt := _parse_ddg_stmt(
                ep,
                builder.register_method(node["method"]),
                node["stmt_id"],
                node["line"],
                node["kind"],
                node["stmt"],
                node.get("call", {}),
                builder,
            )
        )
        is not None
    ]

    dataflow_edges = []
    heap_flow_edges = []

    for edge in ddg_json["ddg"]["edges"]:
        edge_info = edge["edge_info"]
        from_method_sig, from_stmt = edge["from"].rsplit("#", 1)
        to_method_sig, to_stmt = edge["to"].rsplit("#", 1)
        from_method = builder.register_method(from_method_sig)
        to_method = builder.register_method(to_method_sig)

        kind = edge_info["kind"]
        if kind == "HEAP":
            field_id = builder.register_field(edge_info["field"])
            heap_flow_edges.append(
                HeapFlowEdge(
                    entry_point=ep,
                    from_method=from_method,
                    from_stmt=from_stmt,
                    to_method=to_method,
                    to_stmt=to_stmt,
                    field_id=field_id,
                )
            )
        else:
            dataflow_edges.append(
                DataFlowEdge(
                    entry_point=ep,
                    from_method=from_method,
                    from_stmt=from_stmt,
                    to_method=to_method,
                    to_stmt=to_stmt,
                    kind=FlowKind(kind.lower()),
                )
            )

    return DdgExtractResult(
        ddg=DdgFacts(
            statements=tuple(statements),
            expressions=(),
            dataflow_edges=tuple(dataflow_edges),
            heap_flow_edges=tuple(heap_flow_edges),
        ),
        registry=builder.build(),
    )


# === Combined Extraction ===


def _merge_registries(a: IdRegistry, b: IdRegistry) -> IdRegistry:
    """Merge two registries, deduplicating by signature/fqcn."""
    methods_by_sig = {m.signature: m for m in a.methods}
    methods_by_sig.update({m.signature: m for m in b.methods})

    classes_by_fqcn = {c.fqcn: c for c in a.classes}
    classes_by_fqcn.update({c.fqcn: c for c in b.classes})

    fields_by_sig = {f.signature: f for f in a.fields}
    fields_by_sig.update({f.signature: f for f in b.fields})

    return IdRegistry(
        methods=frozenset(methods_by_sig.values()),
        classes=frozenset(classes_by_fqcn.values()),
        fields=frozenset(fields_by_sig.values()),
        entry_points=a.entry_points | b.entry_points,
    )


def extract_combined(cfg_json: dict, ddg_json: dict) -> PrologFactBase:
    """Extract both CFG and DDG JSON, merge into a single fact base."""
    cfg_result = extract_cfg(cfg_json)
    ddg_result = extract_ddg(ddg_json)

    return PrologFactBase(
        registry=_merge_registries(cfg_result.registry, ddg_result.registry),
        cfg=cfg_result.cfg,
        ddg=ddg_result.ddg,
        auxiliary=(),
    )
