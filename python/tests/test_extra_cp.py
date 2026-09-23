"""Tests for extra_cp — cross-module classpath dependency resolution."""

import io
import json
import struct
import subprocess
import sys
import zipfile
from pathlib import Path

import pytest

from org.mojo.tools.j2ee.extra_cp import (
    build_class_index,
    build_remote_index,
    class_refs,
    defined_in,
    extra_cp_for,
    main,
    ClassInfo,
    parse_class,
    jars_in,
    project_prefixes,
    referenced_in,
    webinf_lib_jars,
)

# ---------------------------------------------------------------------------
# Minimal class file builders
# ---------------------------------------------------------------------------

_MAGIC = b"\xca\xfe\xba\xbe"
_VERSION = b"\x00\x00\x00\x3d"  # Java 17


def _utf8(s: str) -> bytes:
    encoded = s.encode("utf-8")
    return b"\x01" + struct.pack(">H", len(encoded)) + encoded


def _class_ref(name_idx: int) -> bytes:
    return b"\x07" + struct.pack(">H", name_idx)


def _class_file(
    this_class: str,
    interfaces: tuple[str, ...] = (),
    extra_utf8: tuple[str, ...] = (),
    referenced_classes: tuple[str, ...] = (),
) -> bytes:
    """Build a minimal .class file with controlled constant pool."""
    entries: list[tuple[int, bytes]] = []
    idx = 1

    def add(data: bytes) -> int:
        nonlocal idx
        entries.append((idx, data))
        idx += 1
        return idx - 1

    # Build utf8 and class entries
    class_names = (this_class,) + interfaces + referenced_classes + extra_utf8
    name_to_utf8_idx: dict[str, int] = {}
    for name in class_names:
        if name not in name_to_utf8_idx:
            name_to_utf8_idx[name] = add(_utf8(name.replace(".", "/")))

    name_to_class_idx: dict[str, int] = {}
    for name in (this_class,) + interfaces + referenced_classes:
        name_to_class_idx[name] = add(_class_ref(name_to_utf8_idx[name]))

    cp_count = struct.pack(">H", idx)
    cp_bytes = b"".join(data for _, data in entries)

    this_idx = struct.pack(">H", name_to_class_idx[this_class])
    super_idx = struct.pack(">H", 0)
    iface_count = struct.pack(">H", len(interfaces))
    iface_refs = b"".join(struct.pack(">H", name_to_class_idx[i]) for i in interfaces)

    return (
        _MAGIC
        + _VERSION
        + cp_count
        + cp_bytes
        + b"\x00\x21"  # access_flags: public
        + this_idx
        + super_idx
        + iface_count
        + iface_refs
        + b"\x00\x00"  # fields_count
        + b"\x00\x00"  # methods_count
        + b"\x00\x00"  # attributes_count
    )


def _make_jar(
    classes: dict[str, bytes], tmp_path: Path, name: str = "test.jar"
) -> Path:
    jar_path = tmp_path / name
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for cls, data in classes.items():
            z.writestr(cls.replace(".", "/") + ".class", data)
    jar_path.write_bytes(buf.getvalue())
    return jar_path


# ---------------------------------------------------------------------------
# Unit tests: bytecode parsing
# ---------------------------------------------------------------------------


def test_class_refs_returns_referenced_classes():
    data = _class_file("com.example.Foo", referenced_classes=("com.example.Bar",))
    assert "com.example.Bar" in class_refs(data)


def test_class_refs_excludes_arrays():
    data = _class_file("com.example.Foo", extra_utf8=("[Ljava/lang/String;",))
    refs = class_refs(data)
    assert not any(r.startswith("[") for r in refs)


def test_class_refs_bad_magic_returns_empty():
    assert class_refs(b"\x00\x00\x00\x00") == frozenset()


# ---------------------------------------------------------------------------
# Unit tests: JAR scanning
# ---------------------------------------------------------------------------


def test_defined_in_returns_class_names(tmp_path: Path):
    jar = _make_jar({"com.example.Foo": _class_file("com.example.Foo")}, tmp_path)
    assert "com.example.Foo" in defined_in(jar)


def test_referenced_in_returns_cross_refs(tmp_path: Path):
    data = _class_file("com.example.Foo", referenced_classes=("com.example.Bar",))
    jar = _make_jar({"com.example.Foo": data}, tmp_path)
    assert "com.example.Bar" in referenced_in(jar)


def test_jars_in_finds_jars(tmp_path: Path):
    (tmp_path / "a.jar").write_bytes(b"")
    (tmp_path / "b.jar").write_bytes(b"")
    (tmp_path / "notjar.txt").write_bytes(b"")
    found = jars_in(tmp_path)
    assert len(found) == 2
    assert all(p.suffix == ".jar" for p in found)


# ---------------------------------------------------------------------------
# Integration tests: index building and closure
# ---------------------------------------------------------------------------


def test_build_class_index_maps_class_to_jar(tmp_path: Path):
    jar = _make_jar({"com.example.Foo": _class_file("com.example.Foo")}, tmp_path)
    index = build_class_index((jar,))
    assert index["com.example.Foo"] == jar


def test_project_prefixes_derives_from_reactor(tmp_path: Path):
    jar = _make_jar(
        {"com.example.app.Foo": _class_file("com.example.app.Foo")}, tmp_path
    )
    prefixes = project_prefixes((jar,))
    assert "com.example." in prefixes


def test_extra_cp_for_finds_direct_dependency(tmp_path: Path):
    dep_jar = _make_jar(
        {"com.example.Bar": _class_file("com.example.Bar")}, tmp_path, "dep.jar"
    )
    own_data = _class_file("com.example.Foo", referenced_classes=("com.example.Bar",))
    own_jar = _make_jar({"com.example.Foo": own_data}, tmp_path, "own.jar")

    index = build_class_index((dep_jar, own_jar))
    remote = build_remote_index((dep_jar, own_jar))
    prefixes = project_prefixes((own_jar,))

    extras = extra_cp_for(own_jar, prefixes, index, remote)
    assert dep_jar in extras


def test_extra_cp_does_not_include_own_jar(tmp_path: Path):
    own_data = _class_file("com.example.Foo", referenced_classes=("com.example.Foo",))
    own_jar = _make_jar({"com.example.Foo": own_data}, tmp_path, "own.jar")
    index = build_class_index((own_jar,))
    remote = build_remote_index((own_jar,))
    prefixes = project_prefixes((own_jar,))
    extras = extra_cp_for(own_jar, prefixes, index, remote)
    assert own_jar not in extras


def test_webinf_lib_jars_finds_jars_under_webinf_lib(tmp_path: Path):
    lib = tmp_path / "APP" / "WebContent" / "WEB-INF" / "lib"
    lib.mkdir(parents=True)
    (lib / "dep.jar").write_bytes(b"")
    (tmp_path / "other.jar").write_bytes(b"")  # not under WEB-INF/lib
    found = webinf_lib_jars(tmp_path)
    assert len(found) == 1
    assert found[0].name == "dep.jar"


_FIXTURE_SRC = Path(__file__).parent / "fixtures" / "extra_cp" / "src"

_JAR_OF_PACKAGE = {
    "javax.ejb": "lib/api.jar",
    "jakarta.ejb": "lib/api.jar",
    "com.example.api": "lib/api.jar",
    "com.example.web": "reactor/web.jar",
    "com.example.lonely": "reactor/lonely.jar",
    "com.example.plain": "lib/plain.jar",
    "com.example.deep": "lib/deep.jar",
    "com.example.ejb": "lib/ejb.jar",
    "com.example.util": "lib/util.jar",
    "com.example.ejb2": "lib/ejb2.jar",
    "com.example.pay": "lib/pay.jar",
    "com.example.ship": "lib/ship.jar",
    "com.example.auditbase": "lib/auditbase.jar",
    "com.example.audit": "lib/audit.jar",
    "com.example.inv": "lib/inv.jar",
    "com.example.jk": "lib/jk.jar",
    "com.example.stub": "lib/stub.jar",
    "com.example.legacy": "lib/legacy.jar",
    "org.other": "lib/aaa-other.jar",
    "org.thirdparty": "lib/thirdparty.jar",
}


@pytest.fixture(scope="module")
def compiled_jars(tmp_path_factory: pytest.TempPathFactory) -> Path:
    """javac-compiled fixture sources, packed into one JAR per _JAR_OF_PACKAGE entry."""
    root = tmp_path_factory.mktemp("extra_cp")
    classes = root / "classes"
    sources = sorted(str(p) for p in _FIXTURE_SRC.rglob("*.java"))
    subprocess.run(
        ["javac", "--release", "21", "-d", str(classes), *sources], check=True
    )
    class_files = sorted(classes.rglob("*.class"))
    jar_of = {
        f: _JAR_OF_PACKAGE[".".join(f.relative_to(classes).parent.parts)]
        for f in class_files
    }
    for jar in sorted(set(jar_of.values())):
        (root / jar).parent.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(root / jar, "w") as z:
            for f in (f for f in class_files if jar_of[f] == jar):
                z.write(f, f.relative_to(classes).as_posix())
    return root


def _extras_for_web(root: Path) -> frozenset[str]:
    reactor = jars_in(root / "reactor")
    search = tuple(sorted(set(jars_in(root / "lib")) | set(reactor)))
    extras = extra_cp_for(
        root / "reactor" / "web.jar",
        project_prefixes(reactor),
        build_class_index(search),
        build_remote_index(search),
    )
    return frozenset(p.name for p in extras)


def test_follows_project_references_transitively(compiled_jars: Path):
    extras = _extras_for_web(compiled_jars)
    assert {"api.jar", "plain.jar", "deep.jar"} <= extras


def test_ignores_references_outside_project_prefixes(compiled_jars: Path):
    assert "thirdparty.jar" not in _extras_for_web(compiled_jars)


def test_includes_direct_implementor_of_annotated_remote_interface(
    compiled_jars: Path,
):
    extras = _extras_for_web(compiled_jars)
    assert {"ejb.jar", "auditbase.jar"} <= extras


def test_includes_every_implementor_of_a_remote_interface(compiled_jars: Path):
    assert {"ejb.jar", "ejb2.jar"} <= _extras_for_web(compiled_jars)


def test_follows_the_project_references_of_implementor_jars(compiled_jars: Path):
    assert {"util.jar", "stub.jar"} <= _extras_for_web(compiled_jars)


def test_includes_bean_naming_its_remote_interface_in_the_annotation(
    compiled_jars: Path,
):
    assert "pay.jar" in _extras_for_web(compiled_jars)


def test_includes_bean_with_bare_remote_annotation(compiled_jars: Path):
    assert "ship.jar" in _extras_for_web(compiled_jars)


def test_includes_bean_inheriting_remote_interface_from_its_superclass(
    compiled_jars: Path,
):
    assert {"auditbase.jar", "audit.jar"} <= _extras_for_web(compiled_jars)


def test_includes_bean_implementing_a_subinterface_of_remote_interface(
    compiled_jars: Path,
):
    assert "inv.jar" in _extras_for_web(compiled_jars)


def test_includes_implementor_of_jakarta_remote_interface(compiled_jars: Path):
    assert "jk.jar" in _extras_for_web(compiled_jars)


def test_matches_remote_implementors_by_simple_name_across_packages(
    compiled_jars: Path,
):
    """Deliberate: a bean may implement a same-named copy of the remote interface in
    another package, as client stubs do. The price is that an unrelated class with the
    same simple name also matches."""
    extras = _extras_for_web(compiled_jars)
    assert {"legacy.jar", "aaa-other.jar"} <= extras


def test_extra_cp_for_web_jar_is_exactly(compiled_jars: Path):
    assert _extras_for_web(compiled_jars) == {
        "aaa-other.jar",
        "api.jar",
        "audit.jar",
        "auditbase.jar",
        "deep.jar",
        "ejb.jar",
        "ejb2.jar",
        "inv.jar",
        "jk.jar",
        "legacy.jar",
        "pay.jar",
        "plain.jar",
        "ship.jar",
        "stub.jar",
        "util.jar",
    }


def _compiled_class(root: Path, fqcn: str) -> bytes:
    return (root / "classes" / (fqcn.replace(".", "/") + ".class")).read_bytes()


def test_parse_class_reads_annotated_remote_interface(compiled_jars: Path):
    info = parse_class(_compiled_class(compiled_jars, "com.example.api.OrderService"))
    assert info == ClassInfo(
        name="com.example.api.OrderService",
        superclass="java.lang.Object",
        interfaces=frozenset(),
        is_interface=True,
        remote=True,
        remote_values=frozenset(),
    )


def test_parse_class_reads_remote_values_past_fields_and_methods(compiled_jars: Path):
    info = parse_class(_compiled_class(compiled_jars, "com.example.pay.PayBean"))
    assert info == ClassInfo(
        name="com.example.pay.PayBean",
        superclass="java.lang.Object",
        interfaces=frozenset({"com.example.api.PayService"}),
        is_interface=False,
        remote=True,
        remote_values=frozenset({"com.example.api.PayService"}),
    )


def test_parse_class_reads_bare_remote_on_bean_class(compiled_jars: Path):
    info = parse_class(_compiled_class(compiled_jars, "com.example.ship.ShipBean"))
    assert (info.remote, info.remote_values, info.is_interface) == (
        True,
        frozenset(),
        False,
    )


def test_parse_class_reads_superclass_of_unannotated_class(compiled_jars: Path):
    info = parse_class(_compiled_class(compiled_jars, "com.example.audit.AuditBean"))
    assert (info.superclass, info.interfaces, info.remote) == (
        "com.example.auditbase.AbstractAuditBean",
        frozenset(),
        False,
    )


def test_parse_class_bad_magic_is_empty():
    assert parse_class(b"\x00\x00\x00\x00") == ClassInfo(
        name="",
        superclass="",
        interfaces=frozenset(),
        is_interface=False,
        remote=False,
        remote_values=frozenset(),
    )


def _javap_class_entries(root: Path, fqcn: str) -> frozenset[str]:
    """CONSTANT_Class names per javap, independent of our constant-pool parser."""
    listing = subprocess.run(
        ["javap", "-v", "-cp", str(root / "classes"), fqcn],
        check=True,
        capture_output=True,
        text=True,
    ).stdout
    return frozenset(
        line.split("// ")[-1].strip().strip('"').replace("/", ".")
        for line in listing.splitlines()
        if "= Class " in line
    )


def test_class_refs_agrees_with_javap_across_every_constant_kind(compiled_jars: Path):
    """Consts has long, double, float, int, string, method handle, method type and
    invokedynamic entries: a wrong skip width for any of them garbles what follows."""
    refs = class_refs(_compiled_class(compiled_jars, "com.example.plain.Consts"))
    expected = frozenset(
        n
        for n in _javap_class_entries(compiled_jars, "com.example.plain.Consts")
        if "." in n and not n.startswith("[")
    )
    assert "com.example.deep.Deep" in expected
    assert refs == expected


def test_parse_class_reads_remote_after_annotation_of_every_element_kind(
    compiled_jars: Path,
):
    info = parse_class(
        _compiled_class(compiled_jars, "com.example.ship.TaggedShipBean")
    )
    assert (info.remote, info.remote_values) == (
        True,
        frozenset({"com.example.api.ShipService"}),
    )


def test_build_class_index_keeps_first_jar_defining_a_class(tmp_path: Path):
    first = _make_jar(
        {"com.example.Foo": _class_file("com.example.Foo")}, tmp_path, "first.jar"
    )
    second = _make_jar(
        {"com.example.Foo": _class_file("com.example.Foo")}, tmp_path, "second.jar"
    )
    assert build_class_index((first, second)) == {"com.example.Foo": first}
    assert build_class_index((second, first)) == {"com.example.Foo": second}


def _expected_jsonl(root: Path) -> str:
    extras = [
        str(root / "lib" / name)
        for name in sorted(
            [
                "aaa-other.jar",
                "api.jar",
                "audit.jar",
                "auditbase.jar",
                "deep.jar",
                "ejb.jar",
                "ejb2.jar",
                "inv.jar",
                "jk.jar",
                "legacy.jar",
                "pay.jar",
                "plain.jar",
                "ship.jar",
                "stub.jar",
                "util.jar",
            ]
        )
    ]
    return json.dumps({"jar": "web.jar", "extra_jars": extras}) + "\n"


def _run_main(root: Path, monkeypatch: pytest.MonkeyPatch, *extra_args: str) -> None:
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "extra-cp",
            "--reactor-dir",
            str(root / "reactor"),
            "--search-dir",
            str(root / "lib"),
            *extra_args,
        ],
    )
    main()


def test_main_writes_one_line_per_reactor_jar_with_extras_to_output(
    compiled_jars: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    output = tmp_path / "out.jsonl"
    _run_main(compiled_jars, monkeypatch, "--output", str(output))
    assert output.read_text() == _expected_jsonl(compiled_jars)


def test_main_prints_the_same_lines_to_stdout(
    compiled_jars: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    _run_main(compiled_jars, monkeypatch)
    assert capsys.readouterr().out == _expected_jsonl(compiled_jars)
