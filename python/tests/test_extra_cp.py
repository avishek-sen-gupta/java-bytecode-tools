"""Tests for extra_cp — cross-module classpath dependency resolution."""

import io
import struct
import zipfile
from pathlib import Path


from org.mojo.tools.j2ee.extra_cp import (
    build_class_index,
    build_implementors,
    class_refs,
    declared_interfaces,
    defined_in,
    extra_cp_for,
    is_remote_interface,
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


def _remote_interface_file(name: str) -> bytes:
    return _class_file(name, extra_utf8=("Ljavax/ejb/Remote;",))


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


def test_is_remote_interface_detects_annotation():
    data = _remote_interface_file("com.example.MyRemote")
    assert is_remote_interface(data)


def test_is_remote_interface_absent():
    data = _class_file("com.example.Foo")
    assert not is_remote_interface(data)


def test_declared_interfaces_extracts_names():
    data = _class_file("com.example.Bean", interfaces=("com.example.BeanRemote",))
    assert "com.example.BeanRemote" in declared_interfaces(data)


def test_declared_interfaces_empty_when_none():
    data = _class_file("com.example.Foo")
    assert declared_interfaces(data) == ()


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


def test_build_implementors_finds_remote_impl(tmp_path: Path):
    iface_jar = _make_jar(
        {"com.example.MyRemote": _remote_interface_file("com.example.MyRemote")},
        tmp_path,
        "client.jar",
    )
    impl_jar = _make_jar(
        {
            "com.example.MyBean": _class_file(
                "com.example.MyBean", interfaces=("com.example.MyRemote",)
            )
        },
        tmp_path,
        "impl.jar",
    )
    impls = build_implementors((iface_jar, impl_jar))
    assert impls.get("com.example.MyRemote") == impl_jar
    assert impls.get("MyRemote") == impl_jar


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
    impls = build_implementors((dep_jar, own_jar))
    prefixes = project_prefixes((own_jar,))

    extras = extra_cp_for(own_jar, prefixes, index, impls)
    assert dep_jar in extras


def test_extra_cp_for_resolves_remote_implementor(tmp_path: Path):
    iface_jar = _make_jar(
        {"com.example.MyRemote": _remote_interface_file("com.example.MyRemote")},
        tmp_path,
        "client.jar",
    )
    impl_jar = _make_jar(
        {
            "com.example.MyBean": _class_file(
                "com.example.MyBean", interfaces=("com.example.MyRemote",)
            )
        },
        tmp_path,
        "impl.jar",
    )
    # own references MyRemote (via client jar)
    own_data = _class_file(
        "com.example.Foo", referenced_classes=("com.example.MyRemote",)
    )
    own_jar = _make_jar({"com.example.Foo": own_data}, tmp_path, "own.jar")

    search = (iface_jar, impl_jar, own_jar)
    index = build_class_index(search)
    impls = build_implementors(search)
    prefixes = project_prefixes((own_jar,))

    extras = extra_cp_for(own_jar, prefixes, index, impls)
    assert impl_jar in extras


def test_extra_cp_does_not_include_own_jar(tmp_path: Path):
    own_data = _class_file("com.example.Foo", referenced_classes=("com.example.Foo",))
    own_jar = _make_jar({"com.example.Foo": own_data}, tmp_path, "own.jar")
    index = build_class_index((own_jar,))
    impls = build_implementors((own_jar,))
    prefixes = project_prefixes((own_jar,))
    extras = extra_cp_for(own_jar, prefixes, index, impls)
    assert own_jar not in extras


def test_webinf_lib_jars_finds_jars_under_webinf_lib(tmp_path: Path):
    lib = tmp_path / "APP" / "WebContent" / "WEB-INF" / "lib"
    lib.mkdir(parents=True)
    (lib / "dep.jar").write_bytes(b"")
    (tmp_path / "other.jar").write_bytes(b"")  # not under WEB-INF/lib
    found = webinf_lib_jars(tmp_path)
    assert len(found) == 1
    assert found[0].name == "dep.jar"
