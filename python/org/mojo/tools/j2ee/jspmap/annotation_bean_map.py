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

_DEFAULT_SCOPE = (
    "request"  # JSF 2's default for a @ManagedBean with no scope annotation
)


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
        c
        for c in modifiers.named_children
        if c.type in ("marker_annotation", "annotation")
    ]


def _string_literal_value(node) -> str:
    """The text inside a Java string literal's quotes."""
    return node.text.decode("utf-8", "replace").strip('"')


def _annotation_value(node, key: str):
    """The value node of one `key = ...` pair in an annotation's argument list, or None.

    The node rather than its text, because whether the value is a string literal is the
    caller's business: `name = "orderMB"` is a name, `name = Consts.NAME` is an expression this
    scan cannot evaluate, and the two want different treatment.
    """
    args = node.child_by_field_name("arguments")
    if args is None:
        return None
    for pair in args.named_children:
        if pair.type != "element_value_pair":
            continue
        key_node = pair.child_by_field_name("key")
        value_node = pair.child_by_field_name("value")
        if key_node is None or value_node is None:
            continue
        if key_node.text == key.encode():
            return value_node
    return None


def _decapitalize(name: str) -> str:
    """JSF 2's default managed-bean name for a class with no explicit `name`.

    java.beans.Introspector.decapitalize, which is the method JSF calls. Its one irregularity
    is the one that would matter here: a name whose first two characters are both upper case
    comes back unchanged, so `XYValidation` stays itself rather than becoming
    `dMValidation`, which no view binds.

    Untaken by the corpus this was written against -- all 363 of its `@ManagedBean` annotations name their bean
    explicitly -- so this is right for the next corpus rather than a fix to an emitted
    artifact.
    """
    if len(name) > 1 and name[0].isupper() and name[1].isupper():
        return name
    return name[:1].lower() + name[1:] if name else name


def _package(root_node) -> str:
    for child in root_node.named_children:
        if child.type == "package_declaration":
            name = next(
                (
                    c
                    for c in child.named_children
                    if c.type in ("identifier", "scoped_identifier")
                ),
                None,
            )
            if name is not None:
                return name.text.decode("utf-8", "replace")
    return ""


def _declared_name(managed, fqcn: str, default: str) -> str:
    """The bean name the @ManagedBean asked for, or `default` when it did not ask for one.

    A `name` that is not a bare string literal -- `name = Consts.BEAN_NAME`,
    `name = "pend" + "KeyIssue"` -- is a name this scan cannot know: the AST holds the
    expression, and evaluating it would mean resolving the constant's own source. The default
    name stands in for it, which is very probably wrong -- it is a name the application never
    declared, and the real one is simply missing from the registry -- so it is announced rather
    than substituted quietly. Zero of the corpus's 362 annotation sites do this today; the
    warning is for the next corpus.
    """
    if managed.type != "annotation":
        return default
    value = _annotation_value(managed, "name")
    if value is None:
        return default
    if value.type != "string_literal":
        print(
            f"Warning: @ManagedBean on '{fqcn}' sets name to "
            f"'{value.text.decode('utf-8', 'replace')}', which is not a string literal; "
            f"using the default name '{default}'",
            file=sys.stderr,
        )
        return default
    return _string_literal_value(value) or default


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
    fqcn = f"{package}.{class_name}" if package else class_name

    bean_name = _declared_name(managed, fqcn, _decapitalize(class_name))

    scope = next(
        (_SCOPES[n] for n in names if n in _SCOPES),
        _DEFAULT_SCOPE,
    )
    return bean_name, BeanInfo(name=bean_name, fqcn=fqcn, scope=scope)


def _beans_in_source(source: bytes) -> dict[str, BeanInfo]:
    """Top-level classes only. Every live @ManagedBean in the corpus this was written against is on one."""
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


def _warn_on_duplicate(name: str, previous: BeanInfo, current: BeanInfo) -> None:
    """Two annotated classes claiming one bean name: the later file wins, and says so.

    The winner is deterministic, because the walk is over sorted(rglob), but it is decided by
    filename rather than by intent. In one production application two classes in one package,
    XYCaseDetails and XYPendingIssueMB, both carry
    @ManagedBean(name = "XYPendingIssueMB"); XYCaseDetails.java sorts first, so it is the
    one dropped, and nothing about the source says that is the right way round. Which of the two
    the author meant is not something this scan can know, so the order stands and the ambiguity
    is reported instead -- there the FQCN happens to be the one that application's
    faces-config.xml declares for the name anyway, which is luck, and the next application to do
    this may have no faces-config entry to correct it.

    Not an entry in metadata.collisions: find_collisions compares the three sources against
    each other, and this is a collision inside one of them.
    """
    if previous.fqcn == current.fqcn:
        return
    print(
        f"Warning: bean '{name}' is declared by two annotated classes, "
        f"'{current.fqcn}' wins by source-file order and '{previous.fqcn}' is dropped",
        file=sys.stderr,
    )


class AnnotationBeanResolver:
    """Implements BeanResolver for JSF @ManagedBean annotations in Java source."""

    def __init__(self, source_roots: list[Path]) -> None:
        self._source_roots = list(source_roots)

    def resolve(self) -> dict[str, BeanInfo]:
        beans: dict[str, BeanInfo] = {}
        for root in self._source_roots:
            if not root.is_dir():
                print(
                    f"Warning: source root '{root}' not found, skipping",
                    file=sys.stderr,
                )
                continue
            for path in sorted(root.rglob("*.java")):
                try:
                    found = _beans_in_source(path.read_bytes())
                except OSError as e:
                    print(f"Warning: could not read '{path}': {e}", file=sys.stderr)
                    continue
                # Merged a name at a time rather than with dict.update, which is the same
                # last-write-wins over sorted order but cannot see what it overwrote.
                for name, info in found.items():
                    if name in beans:
                        _warn_on_duplicate(name, beans[name], info)
                    beans[name] = info
        return beans
