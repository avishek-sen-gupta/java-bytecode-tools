"""Tests for extra_cp — cross-module classpath dependency resolution."""

import io
import shutil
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
    JarScan,
    extra_cp_for,
    main,
    ClassInfo,
    RemoteIndex,
    conflicting_definitions,
    parse_class,
    jars_in,
    project_prefixes,
    scan_jar,
    scan_jars,
    webinf_lib_jars,
)

_MAGIC = b"\xca\xfe\xba\xbe"
_VERSION = b"\x00\x00\x00\x3d"  # Java 17
_ACC_PUBLIC_SUPER = b"\x00\x21"
_NO_SUPERCLASS = 0
_EMPTY_TABLE = b"\x00\x00"


def _u2(value: int) -> bytes:
    return struct.pack(">H", value)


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
    """Build a minimal .class file with controlled constant pool: every UTF8 entry
    first, then one Class entry per class name, repeats included."""
    utf8_names = list(
        dict.fromkeys((this_class,) + interfaces + referenced_classes + extra_utf8)
    )
    class_names = (this_class,) + interfaces + referenced_classes
    utf8_index = {name: i + 1 for i, name in enumerate(utf8_names)}
    first_class_index = len(utf8_names) + 1
    class_index = {name: first_class_index + i for i, name in enumerate(class_names)}
    constant_pool = b"".join(_utf8(n.replace(".", "/")) for n in utf8_names) + b"".join(
        _class_ref(utf8_index[n]) for n in class_names
    )
    return (
        _MAGIC
        + _VERSION
        + _u2(first_class_index + len(class_names))
        + constant_pool
        + _ACC_PUBLIC_SUPER
        + _u2(class_index[this_class])
        + _u2(_NO_SUPERCLASS)
        + _u2(len(interfaces))
        + b"".join(_u2(class_index[i]) for i in interfaces)
        + _EMPTY_TABLE  # fields
        + _EMPTY_TABLE  # methods
        + _EMPTY_TABLE  # attributes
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


def test_class_refs_returns_referenced_classes():
    data = _class_file("com.example.Foo", referenced_classes=("com.example.Bar",))
    assert "com.example.Bar" in class_refs(data)


def test_class_refs_excludes_arrays():
    data = _class_file("com.example.Foo", extra_utf8=("[Ljava/lang/String;",))
    refs = class_refs(data)
    assert not any(r.startswith("[") for r in refs)


def test_class_refs_bad_magic_returns_empty():
    assert class_refs(b"\x00\x00\x00\x00") == frozenset()


def test_scan_jar_reads_each_class_once_into_defined_referenced_and_infos(
    tmp_path: Path,
):
    data = _class_file("com.example.Foo", referenced_classes=("com.example.Bar",))
    jar = _make_jar(
        {"com.example.Foo": data, "module-info": _class_file("module-info")}, tmp_path
    )
    scan = scan_jar(jar)
    assert scan.defined == frozenset({"com.example.Foo"})
    assert scan.referenced == frozenset({"com.example.Foo", "com.example.Bar"})
    assert [info.name for info in scan.classes] == ["com.example.Foo"]


def test_scan_jar_of_unreadable_jar_is_empty(tmp_path: Path):
    jar = tmp_path / "broken.jar"
    jar.write_bytes(b"not a zip")
    assert scan_jar(jar) == JarScan(
        defined=frozenset(), referenced=frozenset(), classes=()
    )


def test_jars_in_finds_jars(tmp_path: Path):
    (tmp_path / "a.jar").write_bytes(b"")
    (tmp_path / "b.jar").write_bytes(b"")
    (tmp_path / "notjar.txt").write_bytes(b"")
    found = jars_in(tmp_path)
    assert len(found) == 2
    assert all(p.suffix == ".jar" for p in found)


def test_build_class_index_maps_class_to_jar(tmp_path: Path):
    jar = _make_jar({"com.example.Foo": _class_file("com.example.Foo")}, tmp_path)
    index = build_class_index(scan_jars((jar,)))
    assert index["com.example.Foo"] == jar


def test_project_prefixes_derives_from_reactor(tmp_path: Path):
    jar = _make_jar(
        {"com.example.app.Foo": _class_file("com.example.app.Foo")}, tmp_path
    )
    prefixes = project_prefixes([scan_jar(jar)])
    assert "com.example." in prefixes


def test_extra_cp_for_finds_direct_dependency(tmp_path: Path):
    dep_jar = _make_jar(
        {"com.example.Bar": _class_file("com.example.Bar")}, tmp_path, "dep.jar"
    )
    own_data = _class_file("com.example.Foo", referenced_classes=("com.example.Bar",))
    own_jar = _make_jar({"com.example.Foo": own_data}, tmp_path, "own.jar")

    scans = scan_jars((dep_jar, own_jar))
    index = build_class_index(scans)
    remote = build_remote_index(scans)
    prefixes = project_prefixes([scans[own_jar]])

    extras = extra_cp_for(own_jar, prefixes, index, remote, scans)
    assert dep_jar in extras


def test_extra_cp_does_not_include_own_jar(tmp_path: Path):
    own_data = _class_file("com.example.Foo", referenced_classes=("com.example.Foo",))
    own_jar = _make_jar({"com.example.Foo": own_data}, tmp_path, "own.jar")
    scans = scan_jars((own_jar,))
    index = build_class_index(scans)
    remote = build_remote_index(scans)
    prefixes = project_prefixes([scans[own_jar]])
    extras = extra_cp_for(own_jar, prefixes, index, remote, scans)
    assert own_jar not in extras


def test_extra_cp_for_orders_colliding_class_by_interface_superset(tmp_path: Path):
    """Two deps both define com.example.dto.Shared, with different interfaces. The
    dep whose copy implements a strict superset of the other's interfaces must sort
    first, so SootUp's first-on-classpath resolution picks it — regardless of name."""
    fuller_dep = _make_jar(
        {
            "com.example.a.Alpha": _class_file("com.example.a.Alpha"),
            "com.example.dto.Shared": _class_file(
                "com.example.dto.Shared", interfaces=("com.example.dto.Iface",)
            ),
        },
        tmp_path,
        "zzz-fuller.jar",  # sorts AFTER thinner_dep alphabetically
    )
    thinner_dep = _make_jar(
        {
            "com.example.b.Beta": _class_file("com.example.b.Beta"),
            "com.example.dto.Shared": _class_file("com.example.dto.Shared"),
        },
        tmp_path,
        "aaa-thinner.jar",  # sorts BEFORE fuller_dep alphabetically
    )
    own_data = _class_file(
        "com.example.Foo",
        referenced_classes=("com.example.a.Alpha", "com.example.b.Beta"),
    )
    own_jar = _make_jar({"com.example.Foo": own_data}, tmp_path, "own.jar")

    scans = scan_jars((fuller_dep, thinner_dep, own_jar))
    index = build_class_index(scans)
    remote = build_remote_index(scans)
    prefixes = project_prefixes([scans[own_jar]])

    extras = extra_cp_for(own_jar, prefixes, index, remote, scans)
    assert extras.index(fuller_dep) < extras.index(thinner_dep)


def test_extra_cp_for_falls_back_to_alphabetical_when_interfaces_identical(
    tmp_path: Path,
):
    """Two deps define the same class with the same interfaces (a jar copied
    byte-identical into two WEB-INF/lib dirs) — no signal to prefer one, so the
    existing alphabetical order is kept."""
    dep_a = _make_jar(
        {
            "com.example.a.Alpha": _class_file("com.example.a.Alpha"),
            "com.example.dto.Shared": _class_file(
                "com.example.dto.Shared", interfaces=("com.example.dto.Iface",)
            ),
        },
        tmp_path,
        "zzz-a.jar",
    )
    dep_b = _make_jar(
        {
            "com.example.b.Beta": _class_file("com.example.b.Beta"),
            "com.example.dto.Shared": _class_file(
                "com.example.dto.Shared", interfaces=("com.example.dto.Iface",)
            ),
        },
        tmp_path,
        "aaa-b.jar",
    )
    own_data = _class_file(
        "com.example.Foo",
        referenced_classes=("com.example.a.Alpha", "com.example.b.Beta"),
    )
    own_jar = _make_jar({"com.example.Foo": own_data}, tmp_path, "own.jar")

    scans = scan_jars((dep_a, dep_b, own_jar))
    index = build_class_index(scans)
    remote = build_remote_index(scans)
    prefixes = project_prefixes([scans[own_jar]])

    extras = extra_cp_for(own_jar, prefixes, index, remote, scans)
    assert extras.index(dep_b) < extras.index(dep_a)


def test_extra_cp_for_falls_back_to_alphabetical_when_interfaces_incomparable(
    tmp_path: Path,
):
    """Two deps define the same class with different, unrelated interfaces —
    neither a superset of the other. No signal to prefer either, so this must not
    crash and must fall back to alphabetical order for the tied pair."""
    dep_a = _make_jar(
        {
            "com.example.a.Alpha": _class_file("com.example.a.Alpha"),
            "com.example.dto.Shared": _class_file(
                "com.example.dto.Shared", interfaces=("com.example.dto.IfaceX",)
            ),
        },
        tmp_path,
        "zzz-a.jar",
    )
    dep_b = _make_jar(
        {
            "com.example.b.Beta": _class_file("com.example.b.Beta"),
            "com.example.dto.Shared": _class_file(
                "com.example.dto.Shared", interfaces=("com.example.dto.IfaceY",)
            ),
        },
        tmp_path,
        "aaa-b.jar",
    )
    own_data = _class_file(
        "com.example.Foo",
        referenced_classes=("com.example.a.Alpha", "com.example.b.Beta"),
    )
    own_jar = _make_jar({"com.example.Foo": own_data}, tmp_path, "own.jar")

    scans = scan_jars((dep_a, dep_b, own_jar))
    index = build_class_index(scans)
    remote = build_remote_index(scans)
    prefixes = project_prefixes([scans[own_jar]])

    extras = extra_cp_for(own_jar, prefixes, index, remote, scans)
    assert extras.index(dep_b) < extras.index(dep_a)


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
    scans = scan_jars(tuple(sorted(set(jars_in(root / "lib")) | set(reactor))))
    extras = extra_cp_for(
        root / "reactor" / "web.jar",
        project_prefixes([scans[jar] for jar in reactor]),
        build_class_index(scans),
        build_remote_index(scans),
        scans,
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
        references=_javap_refs(compiled_jars, "com.example.api.OrderService"),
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
        references=_javap_refs(compiled_jars, "com.example.pay.PayBean"),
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
        references=frozenset(),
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


def _javap_refs(root: Path, fqcn: str) -> frozenset[str]:
    """What class_refs should return, per javap: named, non-array classes."""
    return frozenset(
        n
        for n in _javap_class_entries(root, fqcn)
        if "." in n and not n.startswith("[")
    )


def test_class_refs_agrees_with_javap_across_every_constant_kind(compiled_jars: Path):
    """Consts has long, double, float, int, string, method handle, method type and
    invokedynamic entries: a wrong skip width for any of them garbles what follows."""
    refs = class_refs(_compiled_class(compiled_jars, "com.example.plain.Consts"))
    expected = _javap_refs(compiled_jars, "com.example.plain.Consts")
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
    assert build_class_index(scan_jars((first, second))) == {"com.example.Foo": first}
    assert build_class_index(scan_jars((second, first))) == {"com.example.Foo": second}


_REFERENCED_EXTRAS = ["api.jar", "deep.jar", "plain.jar", "stub.jar", "util.jar"]
_IMPLEMENTOR_ONLY_EXTRAS = [
    "aaa-other.jar",
    "audit.jar",
    "auditbase.jar",
    "ejb.jar",
    "ejb2.jar",
    "inv.jar",
    "jk.jar",
    "legacy.jar",
    "pay.jar",
    "ship.jar",
]


def _expected_jsonl(lib: Path) -> str:
    extras = [str(lib / name) for name in _REFERENCED_EXTRAS + _IMPLEMENTOR_ONLY_EXTRAS]
    return json.dumps({"jar": "web.jar", "extra_jars": extras}) + "\n"


def _run_main(monkeypatch: pytest.MonkeyPatch, *args: str) -> None:
    monkeypatch.setattr(sys, "argv", ["extra-cp", *args])
    main()


def _search_args(root: Path) -> list[str]:
    return ["--reactor-dir", str(root / "reactor"), "--search-dir", str(root / "lib")]


def test_main_writes_one_line_per_reactor_jar_with_extras_to_output(
    compiled_jars: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
):
    output = tmp_path / "out.jsonl"
    _run_main(monkeypatch, *_search_args(compiled_jars), "--output", str(output))
    assert output.read_text() == _expected_jsonl(compiled_jars / "lib")


def test_main_prints_the_same_lines_to_stdout(
    compiled_jars: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    _run_main(monkeypatch, *_search_args(compiled_jars))
    assert capsys.readouterr().out == _expected_jsonl(compiled_jars / "lib")


def test_main_searches_every_webinf_lib_under_a_corpus_root(
    compiled_jars: Path,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    webinf_lib = tmp_path / "corpus" / "app" / "WebContent" / "WEB-INF" / "lib"
    shutil.copytree(compiled_jars / "lib", webinf_lib)
    (tmp_path / "corpus" / "stray.jar").write_bytes(b"")
    reactor = str(compiled_jars / "reactor")
    corpus = str(tmp_path / "corpus")
    _run_main(monkeypatch, "--reactor-dir", reactor, "--webinf-lib", corpus)
    assert capsys.readouterr().out == _expected_jsonl(webinf_lib)


_API = "com.example.client.Api"
_DELEGATE = "com.example.client.Delegate"
_SHARED = "com.example.dto.Shared"


def _stale_and_owning_client_jars(tmp_path: Path) -> tuple[Path, Path]:
    """Two same-shaped client jars. The stale one is found only by the @Remote
    implementor sweep, sorts first alphabetically, and also holds a copy of
    Shared implementing a strict superset of the owning copy's interfaces."""
    owning = _make_jar(
        {
            _API: _class_file(_API),
            _DELEGATE: _class_file(_DELEGATE, referenced_classes=("java.util.List",)),
            _SHARED: _class_file(_SHARED),
        },
        tmp_path,
        "zzz-owning.jar",
    )
    stale = _make_jar(
        {
            _DELEGATE: _class_file(_DELEGATE),
            _SHARED: _class_file(_SHARED, interfaces=("com.example.dto.Iface",)),
        },
        tmp_path,
        "aaa-stale.jar",
    )
    return owning, stale


def test_extra_cp_for_orders_implementor_only_jar_after_referenced_jar(tmp_path: Path):
    """A jar the own JAR references outranks one found only because it implements a
    @Remote interface: the sweep adds jars for CHA to see, it must never let one
    shadow the copy the code was actually compiled against."""
    owning, stale = _stale_and_owning_client_jars(tmp_path)
    own_jar = _make_jar(
        {
            "com.example.Foo": _class_file(
                "com.example.Foo", referenced_classes=(_DELEGATE,)
            )
        },
        tmp_path,
        "own.jar",
    )
    scans = scan_jars((owning, stale, own_jar))
    remote = RemoteIndex(
        interfaces=frozenset({_API}), implementors={_API: frozenset({stale})}
    )
    extras = extra_cp_for(
        own_jar,
        project_prefixes([scans[own_jar]]),
        build_class_index(scans),
        remote,
        scans,
    )
    assert extras == (owning, stale)


def test_conflicting_definitions_reports_only_differing_copies_in_classpath_order(
    tmp_path: Path,
):
    identical = _class_file("com.example.dto.Same")
    jar_b = _make_jar(
        {
            "com.example.dto.Same": identical,
            _SHARED: _class_file(_SHARED, interfaces=("com.example.dto.Iface",)),
        },
        tmp_path,
        "b.jar",
    )
    jar_a = _make_jar(
        {"com.example.dto.Same": identical, _SHARED: _class_file(_SHARED)},
        tmp_path,
        "a.jar",
    )
    scans = scan_jars((jar_a, jar_b))
    assert conflicting_definitions((jar_b, jar_a), scans) == {_SHARED: (jar_b, jar_a)}


def test_main_warns_on_stderr_about_each_class_defined_differently_in_extras(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
):
    reactor, lib = tmp_path / "reactor", tmp_path / "lib"
    reactor.mkdir()
    lib.mkdir()
    _make_jar(
        {
            "com.example.Foo": _class_file(
                "com.example.Foo",
                referenced_classes=("com.example.a.Alpha", "com.example.b.Beta"),
            )
        },
        reactor,
        "own.jar",
    )
    _make_jar(
        {
            "com.example.a.Alpha": _class_file("com.example.a.Alpha"),
            _SHARED: _class_file(_SHARED, interfaces=("com.example.dto.Iface",)),
        },
        lib,
        "a.jar",
    )
    _make_jar(
        {
            "com.example.b.Beta": _class_file("com.example.b.Beta"),
            _SHARED: _class_file(_SHARED),
        },
        lib,
        "b.jar",
    )
    _run_main(monkeypatch, *_search_args(tmp_path))
    warnings = [
        line for line in capsys.readouterr().err.splitlines() if "warning" in line
    ]
    assert len(warnings) == 1
    assert "own.jar" in warnings[0] and _SHARED in warnings[0]
    assert warnings[0].index("a.jar") < warnings[0].index("b.jar")
