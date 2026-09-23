"""extra-cp — resolve cross-module classpath dependencies for Java EE JARs.

For every JAR in --reactor-dir, emits a JSONL record listing the additional
JARs needed on the buildcg classpath so that cross-module calls (EJB delegates,
CICS links, etc.) are visible to CHA.

Three-pass closure:

  Pass 1+2 (fixpoint): scan each own JAR's constant pool for project-prefix
  class references not defined locally; locate their provider JARs in the
  search paths; repeat until stable.

  Pass 3: find @Remote-annotated interfaces visible in the current classpath;
  add the JAR containing each interface's implementor.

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
from pathlib import Path

_MAGIC = b"\xca\xfe\xba\xbe"
_REMOTE_DESC = b"Ljavax/ejb/Remote;"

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


def is_remote_interface(data: bytes) -> bool:
    """True if the class file's constant pool contains the @Remote annotation descriptor."""
    if data[:4] != _MAGIC:
        return False
    cp_count = struct.unpack_from(">H", data, 8)[0]
    pos = 10
    i = 1
    while i < cp_count:
        tag = data[pos]
        pos += 1
        if tag == _TAG_UTF8:
            length = struct.unpack_from(">H", data, pos)[0]
            pos += 2
            if data[pos : pos + length] == _REMOTE_DESC:
                return True
            pos += length
        elif tag == _TAG_CLASS:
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
    return False


def declared_interfaces(data: bytes) -> tuple[str, ...]:
    """Interface names in the implements[] clause of a class file."""
    utf8, class_to_utf8, pos = _parse_cp(data)
    if not utf8:
        return ()
    pos += 6  # skip access_flags, this_class, super_class
    iface_count = struct.unpack_from(">H", data, pos)[0]
    pos += 2
    result: list[str] = []
    for _ in range(iface_count):
        idx = struct.unpack_from(">H", data, pos)[0]
        pos += 2
        utf8_idx = class_to_utf8.get(idx, 0)
        name: str = utf8.get(utf8_idx, "")
        if name:
            result.append(name.replace("/", "."))
    return tuple(result)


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


def build_implementors(search_jars: tuple[Path, ...]) -> dict[str, Path]:
    """@Remote interface name (simple and FQ) -> first JAR containing an implementor."""
    remote_ifaces: frozenset[str] = frozenset(
        fqcn
        for jar in search_jars
        for fqcn, data in _class_entries(jar)
        if is_remote_interface(data)
    )
    remote_simples: frozenset[str] = frozenset(n.split(".")[-1] for n in remote_ifaces)
    implementors: dict[str, Path] = {}
    for jar in search_jars:
        for _, data in _class_entries(jar):
            for iface in declared_interfaces(data):
                simple = iface.split(".")[-1]
                if iface in remote_ifaces or simple in remote_simples:
                    if iface not in implementors:
                        implementors[iface] = jar
                    if simple not in implementors:
                        implementors[simple] = jar
    return implementors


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


def extra_cp_for(
    own_jar: Path,
    prefixes: frozenset[str],
    class_index: dict[str, Path],
    implementors: dict[str, Path],
) -> tuple[Path, ...]:
    """Three-pass closure: fixpoint reference scan + @Remote implementor resolution."""
    result: set[Path] = set()
    all_defined: set[str] = set(defined_in(own_jar))
    pending: set[Path] = {own_jar}

    while pending:
        new_providers: set[Path] = set()
        for jar in pending:
            all_defined |= defined_in(jar)
            unresolved = {
                cls
                for cls in referenced_in(jar) - all_defined
                if any(cls.startswith(p) for p in prefixes)
            }
            new_providers |= {
                class_index[cls]
                for cls in unresolved
                if cls in class_index
                and class_index[cls] != own_jar
                and class_index[cls] not in result
            }
        result |= new_providers
        pending = new_providers

    for jar in tuple(result) + (own_jar,):
        for fqcn, data in _class_entries(jar):
            if not is_remote_interface(data):
                continue
            for key in (fqcn, fqcn.split(".")[-1]):
                impl_jar = implementors.get(key, own_jar)
                if impl_jar != own_jar and impl_jar not in result:
                    result.add(impl_jar)

    return tuple(sorted(result))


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
    implementors = build_implementors(search_jars)
    prefixes = project_prefixes(reactor_jars)

    print(
        f"indexed: {len(class_index):,} classes, "
        f"{len(implementors):,} @Remote implementors",
        file=sys.stderr,
    )
    print(f"prefixes: {len(prefixes)}", file=sys.stderr)

    lines = [
        json.dumps({"jar": jar.name, "extra_jars": [str(p) for p in extras]})
        for jar in reactor_jars
        for extras in (extra_cp_for(jar, prefixes, class_index, implementors),)
        if extras
    ]

    if args.output:
        Path(args.output).write_text("\n".join(lines) + ("\n" if lines else ""))
    else:
        print("\n".join(lines))


if __name__ == "__main__":
    main()
