"""Tests for scan_getbean — find implicit getBean() deps in a calltree."""

import json

from j2ee.scan_getbean import scan_getbean


def _calltree(entry_class, entry_method, *class_names):
    """Build a minimal calltree dict with the given class names in nodes."""
    nodes = {
        f"<{cls}: void method()>": {"class": cls, "method": "method"}
        for cls in class_names
    }
    return {
        "nodes": nodes,
        "calls": [],
        "metadata": {
            "entryClass": entry_class,
            "entryMethod": entry_method,
        },
    }


def _java(tmp_path, fqcn, source):
    """Write a fake .java source file under tmp_path for the given FQCN."""
    parts = fqcn.split(".")
    pkg_dir = tmp_path.joinpath(*parts[:-1])
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / f"{parts[-1]}.java").write_text(source)


class TestScanGetBean:
    def test_finds_getbean_literal_in_source(self, tmp_path):
        ct = _calltree("com.example.LoginBean", "doLogin", "com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("userService");')
        out = scan_getbean(ct, tmp_path)
        assert "userService" in out["implicit_deps"]

    def test_no_getbean_returns_empty_list(self, tmp_path):
        ct = _calltree("com.example.LoginBean", "doLogin", "com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", "logger.info('hello');")
        out = scan_getbean(ct, tmp_path)
        assert out["implicit_deps"] == []

    def test_multiple_getbean_calls_all_captured(self, tmp_path):
        ct = _calltree("com.example.LoginBean", "doLogin", "com.example.LoginBean")
        _java(
            tmp_path,
            "com.example.LoginBean",
            'helper.getBean("userService"); helper.getBean("authService");',
        )
        out = scan_getbean(ct, tmp_path)
        assert "userService" in out["implicit_deps"]
        assert "authService" in out["implicit_deps"]

    def test_deduplicates_bean_names(self, tmp_path):
        ct = _calltree("com.example.LoginBean", "doLogin", "com.example.LoginBean")
        _java(
            tmp_path,
            "com.example.LoginBean",
            'helper.getBean("userService"); helper.getBean("userService");',
        )
        out = scan_getbean(ct, tmp_path)
        assert out["implicit_deps"].count("userService") == 1

    def test_only_classes_in_calltree_are_scanned(self, tmp_path):
        ct = _calltree("com.example.A", "run", "com.example.A")
        _java(tmp_path, "com.example.A", 'helper.getBean("fromA");')
        _java(tmp_path, "com.example.B", 'helper.getBean("fromB");')  # not in calltree
        out = scan_getbean(ct, tmp_path)
        assert "fromA" in out["implicit_deps"]
        assert "fromB" not in out["implicit_deps"]

    def test_scans_multiple_classes_in_calltree(self, tmp_path):
        ct = _calltree(
            "com.example.A",
            "run",
            "com.example.A",
            "com.example.B",
        )
        _java(tmp_path, "com.example.A", 'helper.getBean("svcA");')
        _java(tmp_path, "com.example.B", 'helper.getBean("svcB");')
        out = scan_getbean(ct, tmp_path)
        assert "svcA" in out["implicit_deps"]
        assert "svcB" in out["implicit_deps"]

    def test_missing_source_file_skipped_silently(self, tmp_path):
        ct = _calltree("com.example.A", "run", "com.example.A", "com.example.Missing")
        _java(tmp_path, "com.example.A", 'helper.getBean("svc");')
        # com.example.Missing has no source file
        out = scan_getbean(ct, tmp_path)
        assert "svc" in out["implicit_deps"]

    def test_getbean_with_spaces_around_arg(self, tmp_path):
        ct = _calltree("com.example.A", "run", "com.example.A")
        _java(tmp_path, "com.example.A", 'helper.getBean( "svcSpaced" );')
        out = scan_getbean(ct, tmp_path)
        assert "svcSpaced" in out["implicit_deps"]

    def test_entry_field_is_fqcn_dot_method(self, tmp_path):
        ct = _calltree("com.example.Foo", "doIt")
        out = scan_getbean(ct, tmp_path)
        assert out["entry"] == "com.example.Foo.doIt"

    def test_empty_calltree_returns_empty_implicit_deps(self, tmp_path):
        out = scan_getbean(
            {
                "nodes": {},
                "calls": [],
                "metadata": {"entryClass": "", "entryMethod": ""},
            },
            tmp_path,
        )
        assert out["implicit_deps"] == []

    def test_output_is_json_serialisable(self, tmp_path):
        ct = _calltree("com.example.A", "run", "com.example.A")
        _java(tmp_path, "com.example.A", 'helper.getBean("svc");')
        out = scan_getbean(ct, tmp_path)
        assert json.loads(json.dumps(out)) == out
