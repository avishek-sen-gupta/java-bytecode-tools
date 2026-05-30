"""Tree-sitter parsing and class scoping for AST emission (pure functions).

Parses Java source files using Tree-sitter and produces AstOutput models.
"""

import logging
import re as _re
from itertools import count as counter
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

from org.mojo.tools.ast_model import (
    AstClass,
    AstMetadata,
    AstNode,
    AstOutput,
    ClassDeclarations,
    FieldDecl,
    ImportDecl,
    LocalVarDecl,
    MethodDecl,
    ParamDecl,
)

_log = logging.getLogger(__name__)

JAVA_LANGUAGE = Language(tsjava.language())

# Map Tree-sitter node types to spec Kind values
_KIND_MAP = {
    "class_declaration": "class",
    "interface_declaration": "interface",
    "enum_declaration": "enum",
    "record_declaration": "record",
    "annotation_type_declaration": "annotation_type",
    "method_declaration": "method_declaration",
    "constructor_declaration": "constructor_declaration",
    "for_statement": "for_loop",
    "enhanced_for_statement": "enhanced_for",
    "while_statement": "while_loop",
    "do_statement": "do_while_loop",
    "if_statement": "if",
    "switch_expression": "switch_stmt",
    "switch_statement": "switch_stmt",
    "switch_block_statement_group": "switch_case",
    "switch_rule": "switch_case",
    "try_statement": "try",
    "try_with_resources_statement": "try_with_resources",
    "catch_clause": "catch",
    "finally_clause": "finally",
    "synchronized_statement": "synchronized",
    "labeled_statement": "labeled",
    "block": "block",
    "return_statement": "return",
    "throw_statement": "throw",
    "break_statement": "break",
    "continue_statement": "continue",
    "yield_statement": "yield",
    "assert_statement": "assert",
    "method_invocation": "method_invocation",
    "object_creation_expression": "object_creation",
    "array_creation_expression": "array_creation",
    "assignment_expression": "assignment",
    "update_expression": "unary_op",
    "lambda_expression": "lambda",
    "method_reference": "method_reference",
    "ternary_expression": "ternary",
    "instanceof_expression": "instanceof",
    "cast_expression": "cast",
    "field_access": "field_access",
    "array_access": "array_access",
    "binary_expression": "binary_op",
    "unary_expression": "unary_op",
    "static_initializer": "static_initializer",
    "class_body": "block",
    "enum_constant": "enum_constant",
    "explicit_constructor_invocation": "constructor_invocation",
}

# Structural noise nodes to skip (but still recurse children)
_SKIP_TYPES = frozenset(
    {
        "program",
        "package_declaration",
        "import_declaration",
        "modifiers",
        "marker_annotation",
        "annotation",
        "line_comment",
        "block_comment",
        "formal_parameters",
        "formal_parameter",
        "type_identifier",
        "identifier",
        "scoped_identifier",
        "generic_type",
        "array_type",
        "integral_type",
        "floating_point_type",
        "boolean_type",
        "void_type",
        "string_literal",
        "string_fragment",
        "decimal_integer_literal",
        "parenthesized_expression",
        "catch_formal_parameter",
        "catch_type",
        "switch_block",
        "switch_label",
        ",",
        ";",
        "(",
        ")",
        "{",
        "}",
        "[",
        "]",
        ".",
        "=",
        ":",
        "++",
        "--",
        "+",
        "-",
        "*",
        "/",
        "%",
        "&",
        "|",
        "^",
        "!",
        "?",
        "<",
        ">",
        "==",
        "!=",
        "<=",
        ">=",
        "&&",
        "||",
        "<<",
        ">>",
        ">>>",
        "+=",
        "-=",
        "*=",
        "/=",
        "%=",
        "&=",
        "|=",
        "^=",
        "<<=",
        ">>=",
        ">>>=",
        "->",
        "=>",
        '"',
        "'",
        "public",
        "private",
        "protected",
        "static",
        "final",
        "abstract",
        "synchronized",
        "volatile",
        "transient",
        "native",
        "strictfp",
        "class",
        "interface",
        "enum",
        "extends",
        "implements",
        "throws",
        "new",
        "this",
        "super",
        "void",
        "int",
        "default",
        "case",
        "do",
        "else",
        "for",
        "if",
        "switch",
        "while",
        "break",
        "case",
        "continue",
        "return",
        "throw",
        "try",
        "catch",
        "finally",
        "local_variable_declaration",
        "expression_statement",
        "variable_declarator",
        "argument_list",
        "type_arguments",
    }
)


def extract_seed_classes(calltree: dict) -> frozenset[str]:
    """Extract unique class FQCNs from calltree method signatures."""
    nodes = calltree.get("nodes", {})
    return frozenset(
        node_data["class"] for node_data in nodes.values() if "class" in node_data
    )


def locate_source_file(fqcn: str, source_dirs: Path | tuple[Path, ...]) -> Path | str:
    """Locate .java file for a FQCN under one or more source directories.

    Returns the Path if found, empty string if not found.
    Handles inner classes by looking for the outer class file.
    """
    # Strip inner class suffix (Outer$Inner → Outer)
    outer_class = fqcn.split("$")[0] if "$" in fqcn else fqcn
    relative = Path(outer_class.replace(".", "/") + ".java")
    dirs = (source_dirs,) if isinstance(source_dirs, Path) else source_dirs
    return next(
        (candidate for d in dirs if (candidate := d / relative).is_file()),
        "",
    )


def _extract_import(ts_node, imports: list[ImportDecl], source: bytes):
    """Extract import name and static flag from an import_declaration node."""
    text = source[ts_node.start_byte : ts_node.end_byte].decode(
        "utf-8", errors="replace"
    )
    is_static = "static" in text
    name_parts = []
    for child in ts_node.children:
        if child.type in ("scoped_identifier", "identifier"):
            name_parts.append(
                source[child.start_byte : child.end_byte].decode(
                    "utf-8", errors="replace"
                )
            )
    if name_parts:
        imports.append(ImportDecl(name=name_parts[0], is_static=is_static))


def _extract_field(ts_node, fields: list[FieldDecl], source: bytes):
    """Extract field declarations from a field_declaration node."""
    line = ts_node.start_point[0] + 1
    type_name = ""
    for child in ts_node.children:
        if child.type in (
            "type_identifier",
            "generic_type",
            "integral_type",
            "floating_point_type",
            "boolean_type",
            "array_type",
            "scoped_type_identifier",
        ):
            type_name = source[child.start_byte : child.end_byte].decode(
                "utf-8", errors="replace"
            )
        if child.type == "variable_declarator":
            name_node = child.child_by_field_name("name")
            if name_node:
                name = source[name_node.start_byte : name_node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                fields.append(FieldDecl(name=name, type_name=type_name, line=line))


def _extract_local_var(
    ts_node, local_vars: list[LocalVarDecl], method_name: str, source: bytes
):
    """Extract local variable declarations."""
    line = ts_node.start_point[0] + 1
    type_name = ""
    for child in ts_node.children:
        if child.type in (
            "type_identifier",
            "generic_type",
            "integral_type",
            "floating_point_type",
            "boolean_type",
            "array_type",
            "scoped_type_identifier",
        ):
            type_name = source[child.start_byte : child.end_byte].decode(
                "utf-8", errors="replace"
            )
        if child.type == "variable_declarator":
            name_node = child.child_by_field_name("name")
            if name_node:
                name = source[name_node.start_byte : name_node.end_byte].decode(
                    "utf-8", errors="replace"
                )
                local_vars.append(
                    LocalVarDecl(
                        method=method_name, name=name, type_name=type_name, line=line
                    )
                )


def _extract_method_name(ts_node, source: bytes) -> str:
    """Extract method name from method_declaration or constructor_declaration."""
    name_node = ts_node.child_by_field_name("name")
    if name_node:
        return source[name_node.start_byte : name_node.end_byte].decode(
            "utf-8", errors="replace"
        )
    return ""


def _extract_method_decl(ts_node, methods: list[MethodDecl], source: bytes):
    """Extract a method declaration with parameters."""
    name = _extract_method_name(ts_node, source)
    start_line = ts_node.start_point[0] + 1
    end_line = ts_node.end_point[0] + 1

    return_type = "void"
    type_node = ts_node.child_by_field_name("type")
    if type_node:
        return_type = source[type_node.start_byte : type_node.end_byte].decode(
            "utf-8", errors="replace"
        )

    params: list[ParamDecl] = []
    params_node = ts_node.child_by_field_name("parameters")
    if params_node:
        idx = 0
        for child in params_node.children:
            if child.type in ("formal_parameter", "spread_parameter"):
                p_type = ""
                p_name = ""
                for pc in child.children:
                    if pc.type in (
                        "type_identifier",
                        "generic_type",
                        "integral_type",
                        "floating_point_type",
                        "boolean_type",
                        "array_type",
                        "scoped_type_identifier",
                    ):
                        p_type = source[pc.start_byte : pc.end_byte].decode(
                            "utf-8", errors="replace"
                        )
                    if pc.type == "identifier":
                        p_name = source[pc.start_byte : pc.end_byte].decode(
                            "utf-8", errors="replace"
                        )
                if p_name:
                    params.append(
                        ParamDecl(
                            index=idx,
                            name=p_name,
                            type_name=p_type,
                            line=child.start_point[0] + 1,
                        )
                    )
                    idx += 1

    methods.append(
        MethodDecl(
            name=name,
            return_type=return_type,
            start_line=start_line,
            end_line=end_line,
            params=tuple(params),
        )
    )


def _extract_meaningful_text(ts_node, kind: str, source: bytes) -> str:
    """Extract meaningful text for nodes that benefit from it."""
    text_kinds = frozenset(
        {
            "for_loop",
            "enhanced_for",
            "while_loop",
            "do_while_loop",
            "if",
            "switch_stmt",
            "switch_expr",
            "switch_case",
            "return",
            "throw",
            "break",
            "continue",
            "assert",
            "method_invocation",
            "assignment",
            "binary_op",
            "unary_op",
            "ternary",
            "instanceof",
            "cast",
            "labeled",
        }
    )
    if kind not in text_kinds:
        return ""
    condition = ts_node.child_by_field_name("condition")
    if condition:
        return source[condition.start_byte : condition.end_byte].decode(
            "utf-8", errors="replace"
        )
    value = ts_node.child_by_field_name("value")
    if value:
        return source[value.start_byte : value.end_byte].decode(
            "utf-8", errors="replace"
        )
    text = source[ts_node.start_byte : ts_node.end_byte].decode(
        "utf-8", errors="replace"
    )
    first_line = text.split("\n")[0].strip()
    return first_line if len(first_line) <= 200 else first_line[:200]


_PRIMITIVES = frozenset(
    {
        "int",
        "long",
        "short",
        "byte",
        "char",
        "float",
        "double",
        "boolean",
        "void",
        "String",
    }
)

_GENERIC_PATTERN = _re.compile(r"[A-Za-z_][\w.]*")


def extract_type_references(decls: ClassDeclarations) -> frozenset[str]:
    """Extract unique type names referenced in declarations.

    Strips generic wrappers (List<Foo> → {List, Foo}).
    Excludes primitives and void.
    """
    raw_types: list[str] = []

    raw_types.extend(f.type_name for f in decls.fields)
    for m in decls.methods:
        raw_types.append(m.return_type)
        raw_types.extend(p.type_name for p in m.params)
    raw_types.extend(lv.type_name for lv in decls.local_vars)

    extracted = frozenset(
        token
        for raw in raw_types
        for token in _GENERIC_PATTERN.findall(raw)
        if token not in _PRIMITIVES
    )
    return extracted


def parse_java_file(path: Path, class_name: str, scoped_by_calltree: bool) -> AstClass:
    """Parse a Java source file and produce an AstClass model."""
    source = path.read_bytes()
    parser = Parser(JAVA_LANGUAGE)
    tree = parser.parse(source)

    id_gen = counter(0)
    nodes: list[AstNode] = []
    fields: list[FieldDecl] = []
    methods: list[MethodDecl] = []
    local_vars: list[LocalVarDecl] = []
    imports: list[ImportDecl] = []
    current_method: list[str] = []  # stack for nested methods

    def _walk(ts_node, parent_id: str) -> str:
        """Walk a Tree-sitter node, emit AstNodes, return the node's ID."""
        node_type = ts_node.type
        start_line = ts_node.start_point[0] + 1
        end_line = ts_node.end_point[0] + 1

        # Extract imports at top level
        if node_type == "import_declaration":
            _extract_import(ts_node, imports, source)
            return ""

        # Extract field declarations
        if node_type == "field_declaration":
            _extract_field(ts_node, fields, source)

        # Extract local variable declarations
        if node_type == "local_variable_declaration" and current_method:
            _extract_local_var(ts_node, local_vars, current_method[-1], source)

        # Skip structural noise
        if node_type in _SKIP_TYPES:
            for child in ts_node.children:
                _walk(child, parent_id)
            return ""

        kind = _KIND_MAP.get(node_type, node_type)
        node_id = f"n{next(id_gen)}"

        text = _extract_meaningful_text(ts_node, kind, source)

        is_method = kind in ("method_declaration", "constructor_declaration")
        if is_method:
            method_name = _extract_method_name(ts_node, source)
            current_method.append(method_name)
            _extract_method_decl(ts_node, methods, source)

        child_ids = [
            cid for child in ts_node.children if (cid := _walk(child, node_id))
        ]

        if is_method:
            current_method.pop()

        node = AstNode(
            id=node_id,
            kind=kind,
            parent=parent_id,
            start_line=start_line,
            end_line=end_line,
            text=text,
            children=tuple(child_ids),
        )
        nodes.append(node)
        return node_id

    for top_child in tree.root_node.children:
        _walk(top_child, "")

    return AstClass(
        class_name=class_name,
        source_file=str(path),
        scoped_by_calltree=scoped_by_calltree,
        nodes=tuple(nodes),
        declarations=ClassDeclarations(
            fields=tuple(fields),
            methods=tuple(methods),
            local_vars=tuple(local_vars),
        ),
        imports=tuple(imports),
    )


def _resolve_short_name(
    short_name: str, imports: tuple[ImportDecl, ...], package: str
) -> list[str]:
    """Resolve a short class name to possible FQCNs using imports and package."""
    candidates = []
    for imp in imports:
        if not imp.is_static and imp.name.endswith(f".{short_name}"):
            candidates.append(imp.name)
    if not candidates and package:
        candidates.append(f"{package}.{short_name}")
    if not candidates:
        candidates.append(short_name)
    return candidates


def extract_ast(calltree: dict, source_dir: Path | tuple[Path, ...]) -> AstOutput:
    """Full AST extraction pipeline: seed → parse → transitive closure → AstOutput."""
    source_dirs = (
        (Path(source_dir),)
        if isinstance(source_dir, Path)
        else tuple(Path(d) for d in source_dir)
    )
    seed_classes = extract_seed_classes(calltree)

    parsed: dict[str, AstClass] = {}
    to_parse: set[str] = set(seed_classes)
    attempted: set[str] = set()

    while to_parse:
        fqcn = to_parse.pop()
        attempted.add(fqcn)

        path = locate_source_file(fqcn, source_dirs)
        if not path:
            _log.debug("Source not found for %s, skipping", fqcn)
            continue

        is_seed = fqcn in seed_classes
        ast_class = parse_java_file(Path(path), fqcn, is_seed)
        parsed[fqcn] = ast_class

        type_refs = extract_type_references(ast_class.declarations)
        package = fqcn.rsplit(".", 1)[0] if "." in fqcn else ""

        for short_name in type_refs:
            candidates = _resolve_short_name(short_name, ast_class.imports, package)
            for candidate in candidates:
                if candidate not in attempted and candidate not in to_parse:
                    if locate_source_file(candidate, source_dirs):
                        to_parse.add(candidate)
                        break

    calltree_count = len(seed_classes)
    transitive_count = len(parsed) - sum(
        1 for c in parsed.values() if c.scoped_by_calltree
    )

    return AstOutput(
        classes=tuple(parsed.values()),
        metadata=AstMetadata(
            source_dir=(
                str(source_dirs[0])
                if len(source_dirs) == 1
                else str([str(d) for d in source_dirs])
            ),
            calltree_classes=calltree_count,
            transitive_classes=transitive_count,
            total_classes=len(parsed),
        ),
    )
