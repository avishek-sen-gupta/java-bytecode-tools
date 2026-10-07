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
from collections.abc import Callable, Iterator, Mapping
from dataclasses import dataclass
from functools import cache
from itertools import accumulate, groupby, repeat, takewhile
from operator import itemgetter
from pathlib import Path
from types import MappingProxyType

_MAGIC = b"\xca\xfe\xba\xbe"
_CP_COUNT_OFFSET = 8
_TAG_WIDTH = 1
_UTF8_HEADER = 3
_CP_START = 10

_TAG_UTF8 = 1
_TAG_INTEGER = 3
_TAG_FLOAT = 4
_TAG_LONG = 5
_TAG_DOUBLE = 6
_TAG_CLASS = 7
_TAG_STRING = 8
_TAG_FIELDREF = 9
_TAG_METHODREF = 10
_TAG_INTERFACE_METHODREF = 11
_TAG_NAME_AND_TYPE = 12
_TAG_METHOD_HANDLE = 15
_TAG_METHOD_TYPE = 16
_TAG_DYNAMIC = 17
_TAG_INVOKE_DYNAMIC = 18
_TAG_MODULE = 19
_TAG_PACKAGE = 20

# Bytes after the tag, for every tag but UTF8, whose length is in the entry.
_CP_PAYLOAD_WIDTH: dict[int, int] = {
    _TAG_INTEGER: 4,
    _TAG_FLOAT: 4,
    _TAG_LONG: 8,
    _TAG_DOUBLE: 8,
    _TAG_CLASS: 2,
    _TAG_STRING: 2,
    _TAG_FIELDREF: 4,
    _TAG_METHODREF: 4,
    _TAG_INTERFACE_METHODREF: 4,
    _TAG_NAME_AND_TYPE: 4,
    _TAG_METHOD_HANDLE: 3,
    _TAG_METHOD_TYPE: 2,
    _TAG_DYNAMIC: 4,
    _TAG_INVOKE_DYNAMIC: 4,
    _TAG_MODULE: 2,
    _TAG_PACKAGE: 2,
}
# JVMS 4.4.5: a long or double takes two constant-pool indices.
_TWO_SLOT_TAGS: frozenset[int] = frozenset({_TAG_LONG, _TAG_DOUBLE})

_ACCESS_FLAGS_OFFSET = 0
_THIS_CLASS_OFFSET = 2
_SUPER_CLASS_OFFSET = 4
_INTERFACES_COUNT_OFFSET = 6
_INTERFACES_OFFSET = 8
_ACC_INTERFACE = 0x0200

_MEMBER_HEADER = 6
_ATTRIBUTE_HEADER = 6
_ANNOTATION_PAIRS_OFFSET = 4

_ELEMENT_CLASS = "c"
_ELEMENT_ENUM = "e"
_ELEMENT_ANNOTATION = "@"
_ELEMENT_ARRAY = "["
_ENUM_ELEMENT_WIDTH = 4
_CONST_ELEMENT_WIDTH = 2

_REMOTE_ANNOTATIONS: frozenset[str] = frozenset(
    {"Ljavax/ejb/Remote;", "Ljakarta/ejb/Remote;"}
)
_RUNTIME_VISIBLE_ANNOTATIONS = "RuntimeVisibleAnnotations"


def _u2(data: bytes, pos: int) -> int:
    return struct.unpack_from(">H", data, pos)[0]


def _u4(data: bytes, pos: int) -> int:
    return struct.unpack_from(">I", data, pos)[0]


def _starts(start: int, count: int, end_of: Callable[[int], int]) -> list[int]:
    """Start of each of count consecutive entries from start, then the end of the last."""
    return list(accumulate(range(count), lambda pos, _: end_of(pos), initial=start))


@dataclass(frozen=True)
class _CpEntry:
    index: int
    pos: int


def _cp_entry_end(data: bytes, pos: int) -> int:
    tag = data[pos]
    if tag == _TAG_UTF8:
        return pos + _UTF8_HEADER + _u2(data, pos + _TAG_WIDTH)
    return pos + _TAG_WIDTH + _CP_PAYLOAD_WIDTH.get(tag, 0)


def _next_cp_entry(data: bytes, entry: _CpEntry) -> _CpEntry:
    slots = 2 if data[entry.pos] in _TWO_SLOT_TAGS else 1
    return _CpEntry(entry.index + slots, _cp_entry_end(data, entry.pos))


def _cp_walk(data: bytes) -> Iterator[_CpEntry]:
    """Consecutive constant-pool entries from the first, without end."""
    return accumulate(
        repeat(None),
        lambda entry, _: _next_cp_entry(data, entry),
        initial=_CpEntry(1, _CP_START),
    )


def _in_pool(data: bytes) -> Callable[[_CpEntry], bool]:
    count = _u2(data, _CP_COUNT_OFFSET)
    return lambda entry: entry.index < count


def _decode_utf8_entry(data: bytes, pos: int) -> str:
    text_at = pos + _UTF8_HEADER
    length = _u2(data, pos + _TAG_WIDTH)
    return data[text_at : text_at + length].decode("utf-8", errors="replace")


def _parse_cp(data: bytes) -> tuple[dict[int, str], dict[int, int], int]:
    """Parse constant pool; return (utf8_table, class_to_utf8, end_offset)."""
    if not data.startswith(_MAGIC):
        return {}, {}, _CP_START
    entries = list(takewhile(_in_pool(data), _cp_walk(data)))
    end = _cp_entry_end(data, entries[-1].pos) if entries else _CP_START
    utf8 = {
        e.index: _decode_utf8_entry(data, e.pos)
        for e in entries
        if data[e.pos] == _TAG_UTF8
    }
    class_to_utf8 = {
        e.index: _u2(data, e.pos + _TAG_WIDTH)
        for e in entries
        if data[e.pos] == _TAG_CLASS
    }
    return utf8, class_to_utf8, end


def class_refs(data: bytes) -> frozenset[str]:
    """Class names referenced in a .class file's constant pool."""
    utf8, class_to_utf8, _ = _parse_cp(data)
    return _named_classes(utf8, class_to_utf8)


def _named_classes(
    utf8: dict[int, str], class_to_utf8: dict[int, int]
) -> frozenset[str]:
    return frozenset(
        utf8[name_idx].replace("/", ".")
        for name_idx in class_to_utf8.values()
        if name_idx in utf8
        and not utf8[name_idx].startswith("[")
        and "/" in utf8[name_idx]
    )


@dataclass(frozen=True)
class ClassInfo:
    name: str
    superclass: str
    interfaces: frozenset[str]
    is_interface: bool
    remote: bool
    remote_values: frozenset[str]
    references: frozenset[str]


_EMPTY_CLASS_INFO = ClassInfo(
    name="",
    superclass="",
    interfaces=frozenset(),
    is_interface=False,
    remote=False,
    remote_values=frozenset(),
    references=frozenset(),
)


@dataclass(frozen=True)
class _Annotation:
    descriptor: str
    class_values: frozenset[str]


@dataclass(frozen=True)
class _ClassFile:
    """A class file's bytes and its constant pool, for reading past the pool."""

    data: bytes
    utf8: dict[int, str]

    def u2(self, pos: int) -> int:
        return _u2(self.data, pos)

    def utf8_at(self, pos: int) -> str:
        return self.utf8.get(self.u2(pos), "")

    def attributes_end(self, pos: int) -> int:
        return self.attribute_starts(pos)[-1]

    def attribute_starts(self, pos: int) -> list[int]:
        return _starts(
            pos + 2,
            self.u2(pos),
            lambda at: at + _ATTRIBUTE_HEADER + _u4(self.data, at + 2),
        )

    def members_end(self, pos: int) -> int:
        """End of a fields or methods table."""
        return _starts(
            pos + 2,
            self.u2(pos),
            lambda at: self.attributes_end(at + _MEMBER_HEADER),
        )[-1]

    def element_end(self, pos: int) -> int:
        tag = chr(self.data[pos])
        if tag == _ELEMENT_ANNOTATION:
            return self.annotation_end(pos + 1)
        if tag == _ELEMENT_ARRAY:
            return self.array_starts(pos)[-1]
        if tag == _ELEMENT_ENUM:
            return pos + 1 + _ENUM_ELEMENT_WIDTH
        return pos + 1 + _CONST_ELEMENT_WIDTH

    def array_starts(self, pos: int) -> list[int]:
        return _starts(pos + 3, self.u2(pos + 1), self.element_end)

    def pair_starts(self, pos: int) -> list[int]:
        """Start of each element_value_pair of the annotation at pos, then its end."""
        return _starts(
            pos + _ANNOTATION_PAIRS_OFFSET,
            self.u2(pos + 2),
            lambda at: self.element_end(at + 2),
        )

    def annotation_end(self, pos: int) -> int:
        return self.pair_starts(pos)[-1]

    def element_classes(self, pos: int) -> frozenset[str]:
        """Class descriptors anywhere in the element_value at pos."""
        tag = chr(self.data[pos])
        if tag == _ELEMENT_CLASS:
            return frozenset({self.utf8_at(pos + 1)})
        if tag == _ELEMENT_ANNOTATION:
            return self.annotation_classes(pos + 1)
        if tag == _ELEMENT_ARRAY:
            return frozenset[str]().union(
                *(self.element_classes(at) for at in self.array_starts(pos)[:-1])
            )
        return frozenset()

    def annotation_classes(self, pos: int) -> frozenset[str]:
        return frozenset[str]().union(
            *(self.element_classes(at + 2) for at in self.pair_starts(pos)[:-1])
        )

    def annotations(self, pos: int) -> list[_Annotation]:
        """Annotations in the RuntimeVisibleAnnotations body at pos."""
        return [
            _Annotation(self.utf8_at(at), self.annotation_classes(at))
            for at in _starts(pos + 2, self.u2(pos), self.annotation_end)[:-1]
        ]


def _descriptor_to_name(descriptor: str) -> str:
    return descriptor[1:-1].replace("/", ".")


def parse_class(data: bytes) -> ClassInfo:
    """Name, supertypes and @Remote annotation of a class file."""
    utf8, class_to_utf8, pos = _parse_cp(data)
    if not utf8:
        return _EMPTY_CLASS_INFO
    cf = _ClassFile(data, utf8)

    def class_name(idx: int) -> str:
        return utf8.get(class_to_utf8.get(idx, 0), "").replace("/", ".")

    iface_count = cf.u2(pos + _INTERFACES_COUNT_OFFSET)
    ifaces_at = pos + _INTERFACES_OFFSET
    fields_at = ifaces_at + 2 * iface_count
    annotations = [
        annotation
        for at in cf.attribute_starts(cf.members_end(cf.members_end(fields_at)))[:-1]
        if cf.utf8_at(at) == _RUNTIME_VISIBLE_ANNOTATIONS
        for annotation in cf.annotations(at + _ATTRIBUTE_HEADER)
    ]
    remote = [a for a in annotations if a.descriptor in _REMOTE_ANNOTATIONS]
    return ClassInfo(
        name=class_name(cf.u2(pos + _THIS_CLASS_OFFSET)),
        superclass=class_name(cf.u2(pos + _SUPER_CLASS_OFFSET)),
        interfaces=frozenset(
            class_name(cf.u2(ifaces_at + 2 * i)) for i in range(iface_count)
        ),
        is_interface=bool(cf.u2(pos + _ACCESS_FLAGS_OFFSET) & _ACC_INTERFACE),
        remote=bool(remote),
        remote_values=frozenset(
            _descriptor_to_name(d) for a in remote for d in a.class_values
        ),
        references=_named_classes(utf8, class_to_utf8),
    )


_CLASS_SUFFIX = ".class"
_MODULE_INFO = "module-info.class"


def _class_entries(jar: Path) -> tuple[tuple[str, bytes], ...]:
    """(fqcn, bytecode) for every .class in a JAR; empty on error."""
    try:
        with zipfile.ZipFile(jar) as z:
            return tuple(
                (entry.removesuffix(_CLASS_SUFFIX).replace("/", "."), z.read(entry))
                for entry in z.namelist()
                if entry.endswith(_CLASS_SUFFIX) and not entry.endswith(_MODULE_INFO)
            )
    except (zipfile.BadZipFile, KeyError):
        return ()


@dataclass(frozen=True)
class JarScan:
    defined: frozenset[str]
    referenced: frozenset[str]
    classes: tuple[ClassInfo, ...]


def scan_jar(jar: Path) -> JarScan:
    """Everything extra-cp needs from a JAR, from one read of it."""
    entries = _class_entries(jar)
    classes = tuple(parse_class(data) for _, data in entries)
    return JarScan(
        defined=frozenset(fqcn for fqcn, _ in entries),
        referenced=frozenset[str]().union(*(info.references for info in classes)),
        classes=classes,
    )


def scan_jars(jars: tuple[Path, ...]) -> Mapping[Path, JarScan]:
    """jar -> its scan, in the order given."""
    return MappingProxyType({jar: scan_jar(jar) for jar in jars})


def jars_in(directory: Path) -> tuple[Path, ...]:
    """JARs directly in a directory."""
    return tuple(sorted(directory.glob("*.jar")))


def webinf_lib_jars(corpus_root: Path) -> tuple[Path, ...]:
    """Every JAR under any WEB-INF/lib in the corpus tree."""
    return tuple(sorted(corpus_root.rglob("WEB-INF/lib/*.jar")))


def build_class_index(scans: Mapping[Path, JarScan]) -> dict[str, Path]:
    """class name -> first JAR, in scans' order, that defines it."""
    return {
        fqcn: jar
        for jar, scan in reversed(list(scans.items()))
        for fqcn in scan.defined
    }


def _simple_name(fqcn: str) -> str:
    return fqcn.split(".")[-1]


@dataclass(frozen=True)
class RemoteIndex:
    interfaces: frozenset[str]
    implementors: Mapping[str, frozenset[Path]]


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


def build_remote_index(scans: Mapping[Path, JarScan]) -> RemoteIndex:
    """@Remote interfaces, and interface name (simple and FQ) -> every implementor JAR."""
    parsed = [(jar, info) for jar, scan in scans.items() for info in scan.classes]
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
        implementors=MappingProxyType(
            {
                name: frozenset(jar for _, jar in group)
                for name, group in groupby(pairs, key=itemgetter(0))
            }
        ),
    )


_PREFIX_DEPTH = 2


def project_prefixes(reactor_scans: list[JarScan]) -> frozenset[str]:
    """Top-two package segments covering all classes compiled from source."""
    pkgs = frozenset(
        fqcn.rsplit(".", 1)[0]
        for scan in reactor_scans
        for fqcn in scan.defined
        if "." in fqcn
    )
    roots = frozenset(".".join(pkg.split(".")[:_PREFIX_DEPTH]) for pkg in pkgs)
    return frozenset(r + "." for r in roots if r)


def _provider_jars(
    scan: JarScan,
    defined: frozenset[str],
    prefixes: frozenset[str],
    class_index: dict[str, Path],
) -> frozenset[Path]:
    """JARs defining the project classes jar references but nothing visited defines."""
    return frozenset(
        class_index[cls]
        for cls in scan.referenced - defined
        if cls in class_index and any(cls.startswith(p) for p in prefixes)
    )


def _implementor_jars(scan: JarScan, remote: RemoteIndex) -> frozenset[Path]:
    """JARs implementing the @Remote interfaces scan's JAR defines."""
    return frozenset(
        impl
        for fqcn in scan.defined
        if fqcn in remote.interfaces
        for name in (fqcn, _simple_name(fqcn))
        for impl in remote.implementors.get(name, frozenset())
    )


def _class_ifaces(scan: JarScan) -> dict[str, frozenset[str]]:
    """fqcn -> interfaces, for every class scan defines."""
    return {ci.name: ci.interfaces for ci in scan.classes}


def _outranks(
    a_ifaces: dict[str, frozenset[str]], b_ifaces: dict[str, frozenset[str]]
) -> bool:
    """True if a defines some class b also defines, with a's copy implementing a strict
    superset of b's interfaces for it — i.e. a's copy is the more complete definition.
    """
    return any(
        ifaces > b_ifaces[fqcn] for fqcn, ifaces in a_ifaces.items() if fqcn in b_ifaces
    )


def _order_preferring_fuller_definitions(
    jars: frozenset[Path], scans: Mapping[Path, JarScan]
) -> tuple[Path, ...]:
    """Order jars so that, for any class name more than one of them defines, the copy
    implementing the fuller (superset) interface set sorts first.

    A classpath assembled from many independently-deployed EJB modules routinely
    contains more than one differently-compiled class under the same fully-qualified
    name — an EJB client jar copied into many WEB-INF/lib directories that has drifted
    out of sync, or two unrelated classes that happen to collide. SootUp resolves a
    class name to whichever jar comes first on the classpath, exactly like a
    classloader would; alphabetical order carries no signal about which copy is
    correct. Interface conformance does — virtual/interface dispatch needs whichever
    copy actually implements the target interface, and a class exposing more interfaces
    elsewhere on the classpath is objectively the more complete definition.

    Ties (identical interface sets, or sets that are neither a superset of the other)
    fall back to alphabetical order, matching the previous behaviour.
    """
    ifaces = {jar: _class_ifaces(scans[jar]) for jar in jars}
    remaining = set(jars)
    ordered: list[Path] = []
    while remaining:
        eligible = [
            jar
            for jar in remaining
            if not any(
                _outranks(ifaces[other], ifaces[jar])
                for other in remaining
                if other != jar
            )
        ]
        pick = min(eligible or remaining, key=str)
        ordered.append(pick)
        remaining.discard(pick)
    return tuple(ordered)


def extra_cp_for(
    own_jar: Path,
    prefixes: frozenset[str],
    class_index: dict[str, Path],
    remote: RemoteIndex,
    scans: Mapping[Path, JarScan],
) -> tuple[Path, ...]:
    """Fixpoint over reference providers and @Remote implementors, from own_jar."""

    def closure(
        frontier: frozenset[Path],
        visited: frozenset[Path],
        referenced: frozenset[Path],
    ) -> tuple[frozenset[Path], frozenset[Path]]:
        if not frontier:
            return visited, referenced
        defined = frozenset[str]().union(*(scans[jar].defined for jar in visited))
        provided = frozenset[Path]().union(
            *(
                _provider_jars(scans[jar], defined, prefixes, class_index)
                for jar in frontier
            )
        )
        implemented = frozenset[Path]().union(
            *(_implementor_jars(scans[jar], remote) for jar in frontier)
        )
        found = (provided | implemented) - visited
        return closure(found, visited | found, referenced | provided)

    start = frozenset({own_jar})
    reached, referenced = closure(start, start, frozenset())
    extras = reached - start
    return _order_preferring_fuller_definitions(
        extras & referenced, scans
    ) + _order_preferring_fuller_definitions(extras - referenced, scans)


def conflicting_definitions(
    jars: tuple[Path, ...], scans: Mapping[Path, JarScan]
) -> dict[str, tuple[Path, ...]]:
    """class name -> the jars defining it, in jars' order, for every class that more
    than one jar defines and not all of them define the same way."""
    copies = sorted(
        ((info.name, jar, info) for jar in jars for info in scans[jar].classes),
        key=itemgetter(0),
    )
    by_name = {name: list(group) for name, group in groupby(copies, key=itemgetter(0))}
    return {
        name: tuple(jar for _, jar, _ in group)
        for name, group in by_name.items()
        if len({info for _, _, info in group}) > 1
    }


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

    scans = scan_jars(search_jars)
    class_index = build_class_index(scans)
    remote = build_remote_index(scans)
    prefixes = project_prefixes([scans[jar] for jar in reactor_jars])

    print(
        f"indexed: {len(class_index):,} classes, "
        f"{len(remote.interfaces):,} @Remote interfaces",
        file=sys.stderr,
    )
    print(f"prefixes: {len(prefixes)}", file=sys.stderr)

    extras_by_jar = [
        (jar, extra_cp_for(jar, prefixes, class_index, remote, scans))
        for jar in reactor_jars
    ]
    for jar, extras in extras_by_jar:
        for fqcn, defining in conflicting_definitions(extras, scans).items():
            print(
                f"warning: {jar.name}: {fqcn} is defined differently in "
                f"{' > '.join(p.name for p in defining)}; the first wins",
                file=sys.stderr,
            )
    lines = [
        json.dumps({"jar": jar.name, "extra_jars": [str(p) for p in extras]})
        for jar, extras in extras_by_jar
        if extras
    ]

    if args.output:
        out = Path(args.output)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text("\n".join(lines) + ("\n" if lines else ""))
    else:
        print("\n".join(lines))


if __name__ == "__main__":
    main()
