"""extra-cp — resolve cross-module classpath dependencies for Java EE JARs.

For every JAR in --reactor-dir, emits a JSONL record listing the additional
JARs needed on the buildcg classpath so that cross-module calls (EJB delegates,
CICS links, etc.) are visible to CHA.

Fixpoint from each own JAR. Every JAR added in one round contributes, in the
next:

  - the search-path JARs defining the project-prefix classes it references
    that no JAR added so far defines;
  - every JAR holding an implementor of a @Remote interface it defines.

It stops when a round adds nothing, so an implementor JAR's own references
are followed too.

Usage:
    extra-cp --reactor-dir build/jars \\
             --search-dir src/APP/WebContent/WEB-INF/lib \\
             --search-dir build/jars \\
             [--output extra-cp.jsonl]
"""

import argparse
import json
import struct
import sys
import zipfile
from collections.abc import Callable
from dataclasses import dataclass
from functools import cache, reduce
from itertools import accumulate, groupby
from operator import itemgetter
from pathlib import Path

_MAGIC = b"\xca\xfe\xba\xbe"

# ---------------------------------------------------------------------------
# Constant pool parsing
# ---------------------------------------------------------------------------

_TAG_UTF8 = 1
_TAG_CLASS = 7
_SKIP2: frozenset[int] = frozenset({8, 16, 19, 20})
_SKIP4: frozenset[int] = frozenset({9, 10, 11, 12, 17, 18, 3, 4})
_SKIP3: frozenset[int] = frozenset({15})
_SKIP8: frozenset[int] = frozenset({5, 6})


def _parse_cp(data: bytes) -> tuple[dict[int, str], dict[int, int], int]:
    """Parse constant pool; return (utf8_table, class_to_utf8, end_offset)."""
    if data[:4] != _MAGIC:
        return {}, {}, 10
    cp_count = struct.unpack_from(">H", data, 8)[0]
    utf8: dict[int, str] = {}
    class_to_utf8: dict[int, int] = {}
    pos = 10
    i = 1
    while i < cp_count:
        tag = data[pos]
        pos += 1
        if tag == _TAG_UTF8:
            length = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            utf8[i] = data[pos : pos + length].decode("utf-8", errors="replace")
            pos += length
        elif tag == _TAG_CLASS:
            class_to_utf8[i] = struct.unpack_from(">H", data, pos)[0]
            pos += 2
        elif tag in _SKIP2:
            pos += 2
        elif tag in _SKIP4:
            pos += 4
        elif tag in _SKIP3:
            pos += 3
        elif tag in _SKIP8:
            pos += 8
            i += 1
        i += 1
    return utf8, class_to_utf8, pos


def class_refs(data: bytes) -> frozenset[str]:
    """Class names referenced in a .class file's constant pool."""
    utf8, class_to_utf8, _ = _parse_cp(data)
    return frozenset(
        utf8[name_idx].replace("/", ".")
        for name_idx in class_to_utf8.values()
        if name_idx in utf8
        and not utf8[name_idx].startswith("[")
        and "/" in utf8[name_idx]
    )


_REMOTE_ANNOTATIONS: frozenset[str] = frozenset(
    {"Ljavax/ejb/Remote;", "Ljakarta/ejb/Remote;"}
)
_RUNTIME_VISIBLE_ANNOTATIONS = "RuntimeVisibleAnnotations"
_ACC_INTERFACE = 0x0200
_MEMBER_HEADER = 6
_ATTRIBUTE_HEADER = 6


@dataclass(frozen=True)
class ClassInfo:
    name: str
    superclass: str
    interfaces: frozenset[str]
    is_interface: bool
    remote: bool
    remote_values: frozenset[str]


@dataclass(frozen=True)
class _Annotation:
    descriptor: str
    class_values: frozenset[str]


_EMPTY_CLASS_INFO = ClassInfo(
    name="",
    superclass="",
    interfaces=frozenset(),
    is_interface=False,
    remote=False,
    remote_values=frozenset(),
)


def _u2(data: bytes, pos: int) -> int:
    return struct.unpack_from(">H", data, pos)[0]


def _u4(data: bytes, pos: int) -> int:
    return struct.unpack_from(">I", data, pos)[0]


def _attribute_offsets(data: bytes, pos: int) -> list[int]:
    """Start of each attribute in an attributes table at pos, then the table's end."""
    return list(
        accumulate(
            range(_u2(data, pos)),
            lambda p, _: p + _ATTRIBUTE_HEADER + _u4(data, p + 2),
            initial=pos + 2,
        )
    )


def _skip_members(data: bytes, pos: int) -> int:
    """End of a fields or methods table at pos."""
    return reduce(
        lambda p, _: _attribute_offsets(data, p + _MEMBER_HEADER)[-1],
        range(_u2(data, pos)),
        pos + 2,
    )


def _element_value(
    data: bytes, pos: int, utf8: dict[int, str]
) -> tuple[frozenset[str], int]:
    """Class descriptors in the element_value at pos, and its end."""
    tag = chr(data[pos])
    if tag == "c":
        return frozenset({utf8.get(_u2(data, pos + 1), "")}), pos + 3
    if tag == "e":
        return frozenset(), pos + 5
    if tag == "@":
        nested = _annotation(data, pos + 1, utf8)
        return nested[0].class_values, nested[1]
    if tag == "[":
        return reduce(
            lambda acc, _: _union_with(_element_value(data, acc[1], utf8), acc[0]),
            range(_u2(data, pos + 1)),
            (frozenset[str](), pos + 3),
        )
    return frozenset(), pos + 3


def _union_with(
    parsed: tuple[frozenset[str], int], seen: frozenset[str]
) -> tuple[frozenset[str], int]:
    return seen | parsed[0], parsed[1]


def _annotation(data: bytes, pos: int, utf8: dict[int, str]) -> tuple[_Annotation, int]:
    """The annotation at pos, and its end."""
    classes, end = reduce(
        lambda acc, _: _union_with(_element_value(data, acc[1] + 2, utf8), acc[0]),
        range(_u2(data, pos + 2)),
        (frozenset[str](), pos + 4),
    )
    return _Annotation(utf8.get(_u2(data, pos), ""), classes), end


def _annotations_in(data: bytes, pos: int, utf8: dict[int, str]) -> list[_Annotation]:
    """Annotations in the RuntimeVisibleAnnotations body at pos."""
    return reduce(
        lambda acc, _: _appended(acc, _annotation(data, acc[1], utf8)),
        range(_u2(data, pos)),
        ([], pos + 2),
    )[0]


def _appended(
    acc: tuple[list[_Annotation], int], parsed: tuple[_Annotation, int]
) -> tuple[list[_Annotation], int]:
    return acc[0] + [parsed[0]], parsed[1]


def _descriptor_to_name(descriptor: str) -> str:
    return descriptor[1:-1].replace("/", ".")


def parse_class(data: bytes) -> ClassInfo:
    """Name, supertypes and @Remote annotation of a class file."""
    utf8, class_to_utf8, pos = _parse_cp(data)
    if not utf8:
        return _EMPTY_CLASS_INFO

    def class_name(idx: int) -> str:
        return utf8.get(class_to_utf8.get(idx, 0), "").replace("/", ".")

    iface_count = _u2(data, pos + 6)
    iface_indices = [_u2(data, pos + 8 + 2 * i) for i in range(iface_count)]
    methods_end = _skip_members(data, _skip_members(data, pos + 8 + 2 * iface_count))
    attributes = _attribute_offsets(data, methods_end)[:-1]
    annotations = [
        annotation
        for offset in attributes
        if utf8.get(_u2(data, offset), "") == _RUNTIME_VISIBLE_ANNOTATIONS
        for annotation in _annotations_in(data, offset + _ATTRIBUTE_HEADER, utf8)
    ]
    remote = [a for a in annotations if a.descriptor in _REMOTE_ANNOTATIONS]
    return ClassInfo(
        name=class_name(_u2(data, pos + 2)),
        superclass=class_name(_u2(data, pos + 4)),
        interfaces=frozenset(class_name(i) for i in iface_indices),
        is_interface=bool(_u2(data, pos) & _ACC_INTERFACE),
        remote=bool(remote),
        remote_values=frozenset(
            _descriptor_to_name(d) for a in remote for d in a.class_values
        ),
    )


# ---------------------------------------------------------------------------
# JAR scanning helpers
# ---------------------------------------------------------------------------


def _class_entries(jar: Path) -> tuple[tuple[str, bytes], ...]:
    """(fqcn, bytecode) for every .class in a JAR; empty on error."""
    try:
        with zipfile.ZipFile(jar) as z:
            return tuple(
                (entry[:-6].replace("/", "."), z.read(entry))
                for entry in z.namelist()
                if entry.endswith(".class") and not entry.endswith("module-info.class")
            )
    except (zipfile.BadZipFile, KeyError):
        return ()


def defined_in(jar: Path) -> frozenset[str]:
    """Class names defined in a JAR."""
    return frozenset(fqcn for fqcn, _ in _class_entries(jar))


def referenced_in(jar: Path) -> frozenset[str]:
    """Class names referenced from any class in a JAR."""
    return frozenset(ref for _, data in _class_entries(jar) for ref in class_refs(data))


def jars_in(directory: Path, recursive: bool = False) -> tuple[Path, ...]:
    """JARs in a directory, optionally recursive."""
    pattern = "**/*.jar" if recursive else "*.jar"
    return tuple(sorted(directory.glob(pattern)))


def webinf_lib_jars(corpus_root: Path) -> tuple[Path, ...]:
    """Every JAR under any WEB-INF/lib in the corpus tree."""
    return tuple(sorted(corpus_root.rglob("WEB-INF/lib/*.jar")))


# ---------------------------------------------------------------------------
# Index construction
# ---------------------------------------------------------------------------


def build_class_index(search_jars: tuple[Path, ...]) -> dict[str, Path]:
    """class name -> first JAR in search_jars that defines it."""
    index: dict[str, Path] = {}
    for jar in search_jars:
        for fqcn in defined_in(jar):
            if fqcn not in index:
                index[fqcn] = jar
    return index


def _simple_name(fqcn: str) -> str:
    return fqcn.split(".")[-1]


@dataclass(frozen=True)
class RemoteIndex:
    interfaces: frozenset[str]
    implementors: dict[str, frozenset[Path]]


def _remote_interfaces_of(info: ClassInfo) -> frozenset[str]:
    """Interfaces info's @Remote annotation makes remote."""
    if not info.remote:
        return frozenset()
    if info.is_interface:
        return frozenset({info.name})
    return info.remote_values or info.interfaces


def _direct_supertypes(info: ClassInfo) -> frozenset[str]:
    return (info.interfaces | {info.superclass}) - {""}


def _ancestors(
    info: ClassInfo, supertypes: Callable[[str], frozenset[str]]
) -> frozenset[str]:
    """Every superclass and superinterface of info, transitively."""
    direct = _direct_supertypes(info)
    return direct.union(*(supertypes(s) for s in direct))


def build_remote_index(search_jars: tuple[Path, ...]) -> RemoteIndex:
    """@Remote interfaces, and interface name (simple and FQ) -> every implementor JAR."""
    parsed = [
        (jar, parse_class(data))
        for jar in search_jars
        for _, data in _class_entries(jar)
    ]
    remote_ifaces = frozenset(
        iface for _, info in parsed for iface in _remote_interfaces_of(info)
    )
    remote_simples = frozenset(_simple_name(n) for n in remote_ifaces)
    by_name = {info.name: info for _, info in reversed(parsed)}

    @cache
    def supertypes(name: str) -> frozenset[str]:
        return _ancestors(by_name.get(name, _EMPTY_CLASS_INFO), supertypes)

    implemented = (
        (iface, jar)
        for jar, info in parsed
        if not info.is_interface
        for iface in _ancestors(info, supertypes) | info.remote_values
    )
    pairs = sorted(
        (name, jar)
        for iface, jar in implemented
        if iface in remote_ifaces or _simple_name(iface) in remote_simples
        for name in (iface, _simple_name(iface))
    )
    return RemoteIndex(
        interfaces=remote_ifaces,
        implementors={
            name: frozenset(jar for _, jar in group)
            for name, group in groupby(pairs, key=itemgetter(0))
        },
    )


def project_prefixes(reactor_jars: tuple[Path, ...]) -> frozenset[str]:
    """Top-two package segments covering all classes compiled from source."""
    pkgs = frozenset(
        fqcn.rsplit(".", 1)[0]
        for jar in reactor_jars
        for fqcn in defined_in(jar)
        if "." in fqcn
    )
    roots = frozenset(
        ".".join(pkg.split(".")[:2]) if pkg.count(".") >= 1 else pkg for pkg in pkgs
    )
    return frozenset(r + "." for r in roots if r)


# ---------------------------------------------------------------------------
# Core computation
# ---------------------------------------------------------------------------


def _provider_jars(
    jar: Path,
    defined: frozenset[str],
    prefixes: frozenset[str],
    class_index: dict[str, Path],
) -> frozenset[Path]:
    """JARs defining the project classes jar references but nothing visited defines."""
    return frozenset(
        class_index[cls]
        for cls in referenced_in(jar) - defined
        if cls in class_index and any(cls.startswith(p) for p in prefixes)
    )


def _implementor_jars(jar: Path, remote: RemoteIndex) -> frozenset[Path]:
    """JARs implementing the @Remote interfaces jar defines."""
    return frozenset(
        impl
        for fqcn in defined_in(jar)
        if fqcn in remote.interfaces
        for name in (fqcn, _simple_name(fqcn))
        for impl in remote.implementors.get(name, frozenset())
    )


def extra_cp_for(
    own_jar: Path,
    prefixes: frozenset[str],
    class_index: dict[str, Path],
    remote: RemoteIndex,
) -> tuple[Path, ...]:
    """Fixpoint over reference providers and @Remote implementors, from own_jar."""

    def closure(frontier: frozenset[Path], visited: frozenset[Path]) -> frozenset[Path]:
        if not frontier:
            return visited
        defined = frozenset[str]().union(*(defined_in(jar) for jar in visited))
        found = (
            frozenset[Path]().union(
                *(
                    _provider_jars(jar, defined, prefixes, class_index)
                    | _implementor_jars(jar, remote)
                    for jar in frontier
                )
            )
            - visited
        )
        return closure(found, visited | found)

    start = frozenset({own_jar})
    return tuple(sorted(closure(start, start) - start))


# ---------------------------------------------------------------------------
# CLI
# ---------------------------------------------------------------------------


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--reactor-dir",
        required=True,
        metavar="DIR",
        help="Directory containing the own compiled JARs to analyse.",
    )
    parser.add_argument(
        "--search-dir",
        action="append",
        default=[],
        metavar="DIR",
        dest="search_dirs",
        help="Directory to search recursively for dependency JARs. Repeatable.",
    )
    parser.add_argument(
        "--webinf-lib",
        action="append",
        default=[],
        metavar="DIR",
        dest="webinf_roots",
        help="Corpus root whose WEB-INF/lib directories are searched for JARs. "
        "Equivalent to passing every WEB-INF/lib subdirectory as --search-dir. Repeatable.",
    )
    parser.add_argument(
        "--output",
        metavar="FILE",
        default="",
        help="Write JSONL here instead of stdout.",
    )
    args = parser.parse_args()

    reactor_dir = Path(args.reactor_dir)
    reactor_jars = jars_in(reactor_dir)
    search_jars = tuple(
        sorted(
            {jar for d in args.search_dirs for jar in Path(d).rglob("*.jar")}
            | {jar for r in args.webinf_roots for jar in webinf_lib_jars(Path(r))}
            | set(reactor_jars)
        )
    )
    print(f"reactor: {len(reactor_jars)} JARs", file=sys.stderr)
    print(f"search:  {len(search_jars)} JARs", file=sys.stderr)

    class_index = build_class_index(search_jars)
    remote = build_remote_index(search_jars)
    prefixes = project_prefixes(reactor_jars)

    print(
        f"indexed: {len(class_index):,} classes, "
        f"{len(remote.interfaces):,} @Remote interfaces",
        file=sys.stderr,
    )
    print(f"prefixes: {len(prefixes)}", file=sys.stderr)

    lines = [
        json.dumps({"jar": jar.name, "extra_jars": [str(p) for p in extras]})
        for jar in reactor_jars
        for extras in (extra_cp_for(jar, prefixes, class_index, remote),)
        if extras
    ]

    if args.output:
        Path(args.output).write_text("\n".join(lines) + ("\n" if lines else ""))
    else:
        print("\n".join(lines))


if __name__ == "__main__":
    main()
