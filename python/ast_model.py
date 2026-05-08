"""Frozen dataclasses for AST intermediate model.

All types are immutable. Collections use tuples.
No Optional, no None — empty strings and empty tuples as defaults.
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class AstNode:
    """A single AST node."""

    id: str
    kind: str
    parent: str  # empty string for root nodes
    start_line: int
    end_line: int
    text: str  # empty string if no meaningful text
    children: tuple[str, ...]


@dataclass(frozen=True)
class FieldDecl:
    """A field declaration."""

    name: str
    type_name: str
    line: int


@dataclass(frozen=True)
class ParamDecl:
    """A method parameter declaration."""

    index: int
    name: str
    type_name: str
    line: int


@dataclass(frozen=True)
class MethodDecl:
    """A method declaration with parameters."""

    name: str
    return_type: str
    start_line: int
    end_line: int
    params: tuple[ParamDecl, ...]


@dataclass(frozen=True)
class LocalVarDecl:
    """A local variable declaration."""

    method: str
    name: str
    type_name: str
    line: int


@dataclass(frozen=True)
class ImportDecl:
    """An import statement."""

    name: str
    is_static: bool


@dataclass(frozen=True)
class ClassDeclarations:
    """Aggregated declarations within a class."""

    fields: tuple[FieldDecl, ...]
    methods: tuple[MethodDecl, ...]
    local_vars: tuple[LocalVarDecl, ...]


@dataclass(frozen=True)
class AstClass:
    """Complete AST representation of a single class."""

    class_name: str
    source_file: str
    scoped_by_calltree: bool
    nodes: tuple[AstNode, ...]
    declarations: ClassDeclarations
    imports: tuple[ImportDecl, ...]


@dataclass(frozen=True)
class AstMetadata:
    """Metadata about the ast-emit run."""

    source_dir: str
    calltree_classes: int
    transitive_classes: int
    total_classes: int


@dataclass(frozen=True)
class AstOutput:
    """Top-level output of ast-emit: classes + metadata."""

    classes: tuple[AstClass, ...]
    metadata: AstMetadata
