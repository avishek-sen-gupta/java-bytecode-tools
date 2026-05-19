"""TDD tests for scan_getbean — find implicit getBean() deps across Spring beans.

Uses tree-sitter AST parsing (no regex) to extract string literals passed to
getBean() in each bean's source file.

Input:  UnifiedBeans  ({"beans": {"name": {"fqcn": "FQCN", "scope": ..., "wiring": {}, ...}}})
Output: UnifiedBeans  — same structure with wiring populated from getBean() calls.
"""

import json
from pathlib import Path

from j2ee.scan_getbean import scan_getbean


def _unified_beans_legacy(*fqcns: str) -> dict:
    """Build a minimal UnifiedBeans input dict for the given FQCNs."""
    return {
        "beans": {
            fqcn.split(".")[-1]: {
                "fqcn": fqcn,
                "scope": "singleton",
                "framework": "spring",
                "wiring": {},
                "metadata": {},
            }
            for fqcn in fqcns
        }
    }


def _java(tmp_path: Path, fqcn: str, source: str) -> None:
    """Write a fake .java source file under tmp_path for the given FQCN."""
    parts = fqcn.split(".")
    pkg_dir = tmp_path.joinpath(*parts[:-1])
    pkg_dir.mkdir(parents=True, exist_ok=True)
    (pkg_dir / f"{parts[-1]}.java").write_text(source)


class TestScanGetbean:
    def test_finds_getbean_literal_in_source(self, tmp_path):
        beans = _unified_beans_legacy("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("userService");')
        out = scan_getbean(beans, tmp_path)
        assert "userService" in out["beans"]["LoginBean"]["wiring"]

    def test_no_getbean_returns_empty_wiring(self, tmp_path):
        beans = _unified_beans_legacy("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'logger.info("hello");')
        out = scan_getbean(beans, tmp_path)
        assert out["beans"]["LoginBean"]["wiring"] == {}

    def test_multiple_getbean_calls_all_captured(self, tmp_path):
        beans = _unified_beans_legacy("com.example.LoginBean")
        _java(
            tmp_path,
            "com.example.LoginBean",
            'helper.getBean("userService"); helper.getBean("authService");',
        )
        out = scan_getbean(beans, tmp_path)
        wiring = out["beans"]["LoginBean"]["wiring"]
        assert "userService" in wiring
        assert "authService" in wiring

    def test_deduplicates_bean_names_within_class(self, tmp_path):
        beans = _unified_beans_legacy("com.example.LoginBean")
        _java(
            tmp_path,
            "com.example.LoginBean",
            'helper.getBean("userService"); helper.getBean("userService");',
        )
        out = scan_getbean(beans, tmp_path)
        assert (
            list(out["beans"]["LoginBean"]["wiring"].keys()).count("userService") == 1
        )

    def test_only_classes_in_beans_scanned(self, tmp_path):
        beans = _unified_beans_legacy("com.example.A")
        _java(tmp_path, "com.example.A", 'helper.getBean("fromA");')
        _java(tmp_path, "com.example.B", 'helper.getBean("fromB");')  # not in beans
        out = scan_getbean(beans, tmp_path)
        assert "A" in out["beans"]
        assert "B" not in out["beans"]

    def test_scans_multiple_beans(self, tmp_path):
        beans = _unified_beans_legacy("com.example.A", "com.example.B")
        _java(tmp_path, "com.example.A", 'helper.getBean("svcA");')
        _java(tmp_path, "com.example.B", 'helper.getBean("svcB");')
        out = scan_getbean(beans, tmp_path)
        assert "svcA" in out["beans"]["A"]["wiring"]
        assert "svcB" in out["beans"]["B"]["wiring"]

    def test_missing_source_file_passes_through(self, tmp_path):
        beans = _unified_beans_legacy("com.example.A", "com.example.Missing")
        _java(tmp_path, "com.example.A", 'helper.getBean("svc");')
        out = scan_getbean(beans, tmp_path)
        assert "svc" in out["beans"]["A"]["wiring"]
        assert "Missing" in out["beans"]
        assert out["beans"]["Missing"]["wiring"] == {}

    def test_getbean_without_object_prefix(self, tmp_path):
        beans = _unified_beans_legacy("com.example.A")
        _java(tmp_path, "com.example.A", 'getBean("directCall");')
        out = scan_getbean(beans, tmp_path)
        assert "directCall" in out["beans"]["A"]["wiring"]

    def test_empty_beans_returns_empty_beans(self, tmp_path):
        out = scan_getbean({"beans": {}}, tmp_path)
        assert out["beans"] == {}

    def test_output_is_json_serialisable(self, tmp_path):
        beans = _unified_beans_legacy("com.example.A")
        _java(tmp_path, "com.example.A", 'helper.getBean("svc");')
        out = scan_getbean(beans, tmp_path)
        assert json.loads(json.dumps(out)) == out

    def test_does_not_mutate_input(self, tmp_path):
        beans = _unified_beans_legacy("com.example.A")
        _java(tmp_path, "com.example.A", 'helper.getBean("svc");')
        import copy

        original = copy.deepcopy(beans)
        scan_getbean(beans, tmp_path)
        assert beans == original


def _unified_beans(*fqcns: str) -> dict:
    return {
        "beans": {
            fqcn.split(".")[-1]: {
                "fqcn": fqcn,
                "scope": "singleton",
                "framework": "spring",
                "wiring": {},
                "metadata": {},
            }
            for fqcn in fqcns
        }
    }


class TestScanGetbeanUnified:
    def test_returns_unified_beans_schema(self, tmp_path):
        beans = _unified_beans("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("userService");')
        out = scan_getbean(beans, tmp_path)
        assert "beans" in out
        assert "implicit_deps" not in out

    def test_passthrough_fqcn_and_scope(self, tmp_path):
        beans = _unified_beans("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("userService");')
        out = scan_getbean(beans, tmp_path)
        bean = out["beans"]["LoginBean"]
        assert bean["fqcn"] == "com.example.LoginBean"
        assert bean["scope"] == "singleton"

    def test_passthrough_framework(self, tmp_path):
        beans = _unified_beans("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("userService");')
        out = scan_getbean(beans, tmp_path)
        assert out["beans"]["LoginBean"]["framework"] == "spring"

    def test_implicit_dep_in_wiring(self, tmp_path):
        beans = _unified_beans("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("svc");')
        out = scan_getbean(beans, tmp_path)
        assert "svc" in out["beans"]["LoginBean"]["wiring"]

    def test_wiring_source_is_implicit(self, tmp_path):
        beans = _unified_beans("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("svcName");')
        out = scan_getbean(beans, tmp_path)
        assert out["beans"]["LoginBean"]["wiring"]["svcName"]["source"] == "implicit"

    def test_wiring_via_format(self, tmp_path):
        beans = _unified_beans("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("svcName");')
        out = scan_getbean(beans, tmp_path)
        assert (
            out["beans"]["LoginBean"]["wiring"]["svcName"]["via"]
            == 'getBean("svcName")'
        )

    def test_bean_with_no_source_file_passes_through(self, tmp_path):
        beans = _unified_beans("com.example.Missing")
        out = scan_getbean(beans, tmp_path)
        assert "Missing" in out["beans"]
        assert out["beans"]["Missing"]["wiring"] == {}
        assert out["beans"]["Missing"]["fqcn"] == "com.example.Missing"

    def test_does_not_mutate_input(self, tmp_path):
        import copy

        beans = _unified_beans("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("svc");')
        original = copy.deepcopy(beans)
        scan_getbean(beans, tmp_path)
        assert beans == original

    def test_metadata_passes_through(self, tmp_path):
        beans = {
            "beans": {
                "LoginBean": {
                    "fqcn": "com.example.LoginBean",
                    "scope": "singleton",
                    "framework": "spring",
                    "wiring": {},
                    "metadata": {"source_file": "beans.xml", "line": 42},
                }
            }
        }
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("svc");')
        out = scan_getbean(beans, tmp_path)
        assert out["beans"]["LoginBean"]["metadata"] == {
            "source_file": "beans.xml",
            "line": 42,
        }
