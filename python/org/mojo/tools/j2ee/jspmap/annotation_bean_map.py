"""AnnotationBeanResolver — reads @ManagedBean-declared JSF beans from Java source.

JSF 2 lets a managed bean register itself with @ManagedBean(name = "..."), with no entry in
faces-config.xml. Source rather than bytecode: the annotation is RUNTIME-retained so a
bytecode scan is possible, but there is no class-file reader on the Python side, and the
per-application source roots are already known -- whereas the per-application classpath is
the corpus-wide analysis classpath, which would attribute every application's beans to every
application.

Uses tree-sitter Java AST parsing. No regex is used for source analysis.
"""

import sys
from pathlib import Path

import tree_sitter_java as tsjava
from tree_sitter import Language, Parser

from org.mojo.tools.j2ee.jspmap.protocols import BeanInfo

_JAVA_LANGUAGE = Language(tsjava.language())

_MANAGED_BEAN = "ManagedBean"

# JSF 2's scope annotations, mapped to the strings faces-config.xml uses for the same thing,
# so a bean's scope reads the same whichever way it was declared.
_SCOPES = {
    "RequestScoped": "request",
    "ViewScoped": "view",
    "SessionScoped": "session",
    "ApplicationScoped": "application",
    "NoneScoped": "none",
    "CustomScoped": "custom",
}

_DEFAULT_SCOPE = "request"  # JSF 2's default for a @ManagedBean with no scope annotation


def _simple_name(node) -> str:
    """The last segment of an annotation's name: `ManagedBean` for `@javax.faces.bean.ManagedBean`."""
    return node.text.decode("utf-8", "replace").rsplit(".", 1)[-1]


def _annotations(class_node) -> list:
    """The annotation nodes on a class declaration, marker and argument-bearing alike."""
    modifiers = next(
        (c for c in class_node.named_children if c.type == "modifiers"), None
    )
    if modifiers is None:
        return []
    return [
        c for c in modifiers.named_children if c.type in ("marker_annotation", "annotation")
    ]


def _string_literal_value(node) -> str:
    """The text inside a Java string literal's quotes."""
    return node.text.decode("utf-8", "replace").strip('"')


def _annotation_argument(node, key: str) -> str:
    """The value of one `key = "literal"` pair in an annotation's argument list, or ""."""
    args = node.child_by_field_name("arguments")
    if args is None:
        return ""
    for pair in args.named_children:
        if pair.type != "element_value_pair":
            continue
        key_node = pair.child_by_field_name("key")
        value_node = pair.child_by_field_name("value")
        if key_node is None or value_node is None:
            continue
        if key_node.text == key.encode() and value_node.type == "string_literal":
            return _string_literal_value(value_node)
    return ""


def _decapitalize(name: str) -> str:
    """JSF 2's default managed-bean name for a class with no explicit `name`."""
    return name[:1].lower() + name[1:] if name else name


def _package(root_node) -> str:
    for child in root_node.named_children:
        if child.type == "package_declaration":
            name = next(
                (c for c in child.named_children if c.type in ("identifier", "scoped_identifier")),
                None,
            )
            if name is not None:
                return name.text.decode("utf-8", "replace")
    return ""


def _bean_from_class(class_node, package: str) -> tuple[str, BeanInfo] | None:
    annotations = _annotations(class_node)
    names = {_simple_name(a.child_by_field_name("name")): a for a in annotations}
    managed = names.get(_MANAGED_BEAN)
    if managed is None:
        return None

    class_name_node = class_node.child_by_field_name("name")
    if class_name_node is None:
        return None
    class_name = class_name_node.text.decode("utf-8", "replace")

    bean_name = (
        _annotation_argument(managed, "name") if managed.type == "annotation" else ""
    ) or _decapitalize(class_name)

    scope = next(
        (_SCOPES[n] for n in names if n in _SCOPES),
        _DEFAULT_SCOPE,
    )
    fqcn = f"{package}.{class_name}" if package else class_name
    return bean_name, BeanInfo(name=bean_name, fqcn=fqcn, scope=scope)


def _beans_in_source(source: bytes) -> dict[str, BeanInfo]:
    """Top-level classes only. Every live @ManagedBean in the DEMO corpus is on one."""
    root = Parser(_JAVA_LANGUAGE).parse(source).root_node
    package = _package(root)
    return dict(
        filter(
            None,
            (
                _bean_from_class(child, package)
                for child in root.named_children
                if child.type == "class_declaration"
            ),
        )
    )


class AnnotationBeanResolver:
    """Implements BeanResolver for JSF @ManagedBean annotations in Java source."""

    def __init__(self, source_roots: list[Path]) -> None:
        self._source_roots = list(source_roots)

    def resolve(self) -> dict[str, BeanInfo]:
        beans: dict[str, BeanInfo] = {}
        for root in self._source_roots:
            if not root.is_dir():
                print(f"Warning: source root '{root}' not found, skipping", file=sys.stderr)
                continue
            for path in sorted(root.rglob("*.java")):
                try:
                    beans.update(_beans_in_source(path.read_bytes()))
                except OSError as e:
                    print(f"Warning: could not read '{path}': {e}", file=sys.stderr)
        return beans
