"""Frozen dataclasses for the Prolog fact emitter intermediate model.

All types are immutable. Collections use tuples and frozensets.
No Optional, no None — empty collections as defaults.
"""

from dataclasses import dataclass, field
from enum import StrEnum

# === Enums ===


class EdgeType(StrEnum):
    """CFG edge types."""

    UNCONDITIONAL = "unconditional"
    TRUE = "true"
    FALSE = "false"


class StmtKind(StrEnum):
    """DDG statement kinds."""

    IDENTITY = "identity"
    ASSIGN = "assign"
    ASSIGN_INVOKE = "assign_invoke"
    INVOKE = "invoke"
    RETURN = "return"


class FlowKind(StrEnum):
    """Dataflow edge kinds."""

    LOCAL = "local"
    PARAM = "param"
    RETURN = "return"
    HEAP = "heap"


class InvokeKind(StrEnum):
    """Invocation dispatch types."""

    VIRTUAL = "virtual"
    INTERFACE = "interface"
    SPECIAL = "special"
    STATIC = "static"
    DYNAMIC = "dynamic"


class IdentityBinding(StrEnum):
    """Identity statement binding types."""

    PARAMETER = "parameter"
    THIS = "this"
    CAUGHT_EXCEPTION = "caught_exception"


class TypeKind(StrEnum):
    """Type tree node kinds."""

    CLASS = "class"
    PARAMETERIZED = "parameterized"
    ARRAY = "array"
    WILDCARD = "wildcard"
    TYPE_VAR = "type_var"


# === Type Registry ===


@dataclass(frozen=True)
class TypeNode:
    """A node in the type registry."""

    id: str
    kind: TypeKind
    raw_name: str


@dataclass(frozen=True)
class TypeArg:
    """A type argument relationship."""

    parent_type_id: str
    index: int
    child_type_id: str


# === Identity Registry ===


@dataclass(frozen=True)
class ClassEntry:
    """Decomposed class identity."""

    id: str
    fqcn: str
    package: str
    short_name: str


@dataclass(frozen=True)
class MethodEntry:
    """Decomposed method identity."""

    id: str
    signature: str
    class_id: str
    name: str
    return_type_id: str
    param_type_ids: tuple[str, ...]


@dataclass(frozen=True)
class FieldEntry:
    """Decomposed field identity."""

    id: str
    signature: str
    class_id: str
    name: str
    field_type_id: str


@dataclass(frozen=True)
class IdRegistry:
    """Identity registry mapping full signatures to short IDs."""

    methods: frozenset[MethodEntry]
    classes: frozenset[ClassEntry]
    fields: frozenset[FieldEntry]
    entry_points: frozenset[str]
    types: frozenset[TypeNode]
    type_args: frozenset[TypeArg]


# === CFG Facts ===


@dataclass(frozen=True)
class CfgBlock:
    """A basic block in the CFG."""

    entry_point: str
    method_id: str
    block_id: str


@dataclass(frozen=True)
class CfgEdge:
    """An edge between basic blocks."""

    entry_point: str
    method_id: str
    from_block: str
    to_block: str
    edge_type: EdgeType


@dataclass(frozen=True)
class CfgTrap:
    """An exception trap covering a set of blocks."""

    entry_point: str
    method_id: str
    handler_block: str
    exception_type: str
    covered_blocks: frozenset[str]


@dataclass(frozen=True)
class CfgStmt:
    """A statement within a CFG basic block."""

    entry_point: str
    method_id: str
    block_id: str
    stmt_index: int
    line: int


@dataclass(frozen=True)
class CfgStmtCall:
    """A call annotation on a CFG statement."""

    entry_point: str
    method_id: str
    block_id: str
    stmt_index: int
    call_target: str


@dataclass(frozen=True)
class CfgStmtAssign:
    """An assignment annotation on a CFG statement."""

    entry_point: str
    method_id: str
    block_id: str
    stmt_index: int
    assign_text: str


@dataclass(frozen=True)
class CfgBranch:
    """A branch condition on the last stmt of a CFG block."""

    entry_point: str
    method_id: str
    block_id: str
    condition: str


@dataclass(frozen=True)
class CfgFacts:
    """All CFG facts for an entry point."""

    blocks: tuple[CfgBlock, ...]
    edges: tuple[CfgEdge, ...]
    traps: tuple[CfgTrap, ...]
    stmts: tuple[CfgStmt, ...] = ()
    stmt_calls: tuple[CfgStmtCall, ...] = ()
    stmt_assigns: tuple[CfgStmtAssign, ...] = ()
    branches: tuple[CfgBranch, ...] = ()


# === Statement Facts ===


@dataclass(frozen=True)
class IdentityStmt:
    """Parameter/this/exception identity binding."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    var: str
    param_index: int


@dataclass(frozen=True)
class AssignExprStmt:
    """Local variable assignment from an expression."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    lhs_var: str
    expr_id: str


@dataclass(frozen=True)
class AssignFieldStmt:
    """Instance field assignment."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    object_var: str
    field_id: str
    expr_id: str


@dataclass(frozen=True)
class AssignStaticFieldStmt:
    """Static field assignment."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    field_id: str
    expr_id: str


@dataclass(frozen=True)
class AssignArrayStmt:
    """Array element assignment."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    array_var: str
    index_var: str
    expr_id: str


@dataclass(frozen=True)
class InvokeStmt:
    """Method invocation without return value capture."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    target_method_id: str
    receiver_var: str


@dataclass(frozen=True)
class AssignInvokeStmt:
    """Method invocation with return value captured."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    lhs_var: str
    target_method_id: str
    receiver_var: str


@dataclass(frozen=True)
class ReturnExprStmt:
    """Return with a value expression."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    expr_id: str


@dataclass(frozen=True)
class ReturnVoidStmt:
    """Void return."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int


@dataclass(frozen=True)
class ThrowStmt:
    """Throw exception."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    var: str


@dataclass(frozen=True)
class SwitchStmt:
    """Switch statement."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    key_var: str


@dataclass(frozen=True)
class MonitorEnterStmt:
    """Monitor enter (synchronized)."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    var: str


@dataclass(frozen=True)
class MonitorExitStmt:
    """Monitor exit (synchronized)."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int
    var: str


@dataclass(frozen=True)
class NopStmt:
    """No-operation statement."""

    entry_point: str
    method_id: str
    stmt_id: str
    line: int


# === Expression Facts ===


@dataclass(frozen=True)
class ExprCmp:
    """Comparison between two variables."""

    entry_point: str
    method_id: str
    expr_id: str
    lhs_var: str
    op: str
    rhs_var: str


@dataclass(frozen=True)
class ExprCmpConst:
    """Comparison of a variable with a constant."""

    entry_point: str
    method_id: str
    expr_id: str
    lhs_var: str
    op: str
    value: str


@dataclass(frozen=True)
class ExprInstanceof:
    """instanceof type check."""

    entry_point: str
    method_id: str
    expr_id: str
    var: str
    type_name: str


@dataclass(frozen=True)
class ExprCast:
    """Type cast."""

    entry_point: str
    method_id: str
    expr_id: str
    var: str
    target_type: str


@dataclass(frozen=True)
class ExprNullCheck:
    """Null check (eq/neq null)."""

    entry_point: str
    method_id: str
    expr_id: str
    var: str
    op: str


@dataclass(frozen=True)
class ExprBinop:
    """Binary operation."""

    entry_point: str
    method_id: str
    expr_id: str
    left: str
    op: str
    right: str


@dataclass(frozen=True)
class ExprNeg:
    """Unary negation."""

    entry_point: str
    method_id: str
    expr_id: str
    var: str


@dataclass(frozen=True)
class ExprLength:
    """Array length."""

    entry_point: str
    method_id: str
    expr_id: str
    array_var: str


@dataclass(frozen=True)
class ExprFieldRead:
    """Instance field read."""

    entry_point: str
    method_id: str
    expr_id: str
    object_var: str
    field_id: str


@dataclass(frozen=True)
class ExprStaticFieldRead:
    """Static field read."""

    entry_point: str
    method_id: str
    expr_id: str
    field_id: str


@dataclass(frozen=True)
class ExprArrayRead:
    """Array element read."""

    entry_point: str
    method_id: str
    expr_id: str
    array_var: str
    index_var: str


@dataclass(frozen=True)
class ExprNew:
    """Object creation."""

    entry_point: str
    method_id: str
    expr_id: str
    type_name: str


@dataclass(frozen=True)
class ExprNewArray:
    """Single-dimension array creation."""

    entry_point: str
    method_id: str
    expr_id: str
    type_name: str
    size_var: str


@dataclass(frozen=True)
class ExprNewMultiArray:
    """Multi-dimensional array creation."""

    entry_point: str
    method_id: str
    expr_id: str
    type_name: str
    num_dimensions: int


@dataclass(frozen=True)
class ExprVar:
    """Variable reference."""

    entry_point: str
    method_id: str
    expr_id: str
    var: str


@dataclass(frozen=True)
class ExprConst:
    """Typed constant value."""

    entry_point: str
    method_id: str
    expr_id: str
    const_type: str
    value: str


@dataclass(frozen=True)
class ExprConstNull:
    """Null constant."""

    entry_point: str
    method_id: str
    expr_id: str


@dataclass(frozen=True)
class ExprCaughtException:
    """Caught exception reference."""

    entry_point: str
    method_id: str
    expr_id: str
    exception_type: str


@dataclass(frozen=True)
class ExprPhi:
    """SSA phi node (merge point)."""

    entry_point: str
    method_id: str
    expr_id: str


@dataclass(frozen=True)
class PhiInput:
    """Input to a phi node."""

    entry_point: str
    method_id: str
    expr_id: str
    index: int
    var: str


# === Auxiliary Facts ===


@dataclass(frozen=True)
class StmtInBlock:
    """Maps a statement to its containing CFG block."""

    entry_point: str
    method_id: str
    stmt_id: str
    block_id: str
    stmt_index: int


@dataclass(frozen=True)
class BranchExpr:
    """Links a branch block to its condition expression."""

    entry_point: str
    method_id: str
    block_id: str
    expr_id: str


@dataclass(frozen=True)
class InvokeArgExpr:
    """Argument to an invocation."""

    entry_point: str
    method_id: str
    stmt_id: str
    arg_index: int
    expr_id: str


@dataclass(frozen=True)
class InvokeType:
    """Dispatch type of an invocation."""

    entry_point: str
    method_id: str
    stmt_id: str
    kind: InvokeKind


@dataclass(frozen=True)
class SwitchCase:
    """A case in a switch statement."""

    entry_point: str
    method_id: str
    stmt_id: str
    case_value: int
    target_block: str


@dataclass(frozen=True)
class SwitchDefault:
    """Default case in a switch statement."""

    entry_point: str
    method_id: str
    stmt_id: str
    target_block: str


# === Call Facts ===


@dataclass(frozen=True)
class CallFact:
    """Method call relationship."""

    entry_point: str
    caller_method_id: str
    callee_method_id: str
    call_site_line: int


# === Dataflow Facts ===


@dataclass(frozen=True)
class DataFlowEdge:
    """Data dependency edge."""

    entry_point: str
    from_method: str
    from_stmt: str
    to_method: str
    to_stmt: str
    kind: FlowKind


@dataclass(frozen=True)
class HeapFlowEdge:
    """Heap/field data dependency edge."""

    entry_point: str
    from_method: str
    from_stmt: str
    to_method: str
    to_stmt: str
    field_id: str


# === DDG Facts Container ===


@dataclass(frozen=True)
class DdgFacts:
    """All DDG-derived facts for an entry point."""

    statements: tuple
    expressions: tuple
    dataflow_edges: tuple[DataFlowEdge, ...]
    heap_flow_edges: tuple[HeapFlowEdge, ...]


# === AST Facts ===


@dataclass(frozen=True)
class AstNodeFact:
    """ast_node(NodeId, Kind, ParentNodeId, StartLine, EndLine)."""

    node_id: str
    kind: str
    parent_id: str  # empty string for root
    start_line: int
    end_line: int


@dataclass(frozen=True)
class AstNodeTextFact:
    """ast_node_text(NodeId, Text)."""

    node_id: str
    text: str


@dataclass(frozen=True)
class AstChildFact:
    """ast_child(ParentNodeId, ChildNodeId, Index)."""

    parent_id: str
    child_id: str
    index: int


@dataclass(frozen=True)
class AstInMethodFact:
    """ast_in_method(NodeId, MethodId)."""

    node_id: str
    method_id: str


@dataclass(frozen=True)
class AstInClassFact:
    """ast_in_class(NodeId, ClassId)."""

    node_id: str
    class_id: str


@dataclass(frozen=True)
class AstClassDeclFact:
    """ast_class_decl(NodeId, ClassId, Kind, Name, StartLine, EndLine)."""

    node_id: str
    class_id: str
    kind: str
    name: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class AstMethodDeclFact:
    """ast_method_decl(NodeId, MethodId, Name, ReturnType, StartLine, EndLine)."""

    node_id: str
    method_id: str
    name: str
    return_type: str
    start_line: int
    end_line: int


@dataclass(frozen=True)
class AstFieldDeclFact:
    """ast_field_decl(NodeId, ClassId, FieldName, TypeName, Line)."""

    node_id: str
    class_id: str
    field_name: str
    type_name: str
    line: int


@dataclass(frozen=True)
class AstParamDeclFact:
    """ast_param_decl(NodeId, MethodId, Index, ParamName, TypeName, Line)."""

    node_id: str
    method_id: str
    index: int
    param_name: str
    type_name: str
    line: int


@dataclass(frozen=True)
class AstLocalVarDeclFact:
    """ast_local_var_decl(NodeId, MethodId, VarName, TypeName, Line)."""

    node_id: str
    method_id: str
    var_name: str
    type_name: str
    line: int


@dataclass(frozen=True)
class AstImportFact:
    """ast_import(ClassId, ImportedName, IsStatic)."""

    class_id: str
    imported_name: str
    is_static: bool


@dataclass(frozen=True)
class AstModifierFact:
    """ast_modifier(NodeId, Modifier)."""

    node_id: str
    modifier: str


@dataclass(frozen=True)
class AstAnnotationFact:
    """ast_annotation(NodeId, AnnotationName)."""

    node_id: str
    annotation_name: str


@dataclass(frozen=True)
class AstFacts:
    """All AST-derived facts for the factbase."""

    nodes: tuple[AstNodeFact, ...]
    node_texts: tuple[AstNodeTextFact, ...]
    children: tuple[AstChildFact, ...]
    in_methods: tuple[AstInMethodFact, ...]
    in_classes: tuple[AstInClassFact, ...]
    class_decls: tuple[AstClassDeclFact, ...]
    method_decls: tuple[AstMethodDeclFact, ...]
    field_decls: tuple[AstFieldDeclFact, ...]
    param_decls: tuple[AstParamDeclFact, ...]
    local_var_decls: tuple[AstLocalVarDeclFact, ...]
    imports: tuple[AstImportFact, ...]
    modifiers: tuple[AstModifierFact, ...]
    annotations: tuple[AstAnnotationFact, ...]


# === Top-level Container ===


def _default_ast_facts() -> AstFacts:
    """Default empty AST facts."""
    return AstFacts(
        nodes=(),
        node_texts=(),
        children=(),
        in_methods=(),
        in_classes=(),
        class_decls=(),
        method_decls=(),
        field_decls=(),
        param_decls=(),
        local_var_decls=(),
        imports=(),
        modifiers=(),
        annotations=(),
    )


@dataclass(frozen=True)
class PrologFactBase:
    """Complete Layer 0 fact base for a single entry point."""

    registry: IdRegistry
    cfg: CfgFacts
    ddg: DdgFacts
    auxiliary: tuple
    calls: tuple[CallFact, ...] = ()
    ast: AstFacts = field(default_factory=_default_ast_facts)
