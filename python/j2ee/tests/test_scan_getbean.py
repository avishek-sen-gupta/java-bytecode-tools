"""TDD tests for scan_getbean — find implicit getBean() deps across Spring beans.

Uses tree-sitter AST parsing (no regex) to extract string literals passed to
getBean() in each bean's source file.

Input:  parse-spring-beans JSON  ({"beans": {"name": {"class": "FQCN", ...}}})
Output: {"implicit_deps": {"com.example.Foo": ["svc1", "svc2"]}}
"""

import json
from pathlib import Path

from j2ee.scan_getbean import scan_getbean


def _spring_beans(*fqcns: str) -> dict:
    """Build a minimal parse-spring-beans output dict for the given FQCNs."""
    return {
        "beans": {
            fqcn.split(".")[-1]: {"class": fqcn, "scope": "singleton", "properties": {}}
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
        beans = _spring_beans("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'helper.getBean("userService");')
        out = scan_getbean(beans, tmp_path)
        assert "userService" in out["implicit_deps"]["com.example.LoginBean"]

    def test_no_getbean_returns_empty_list(self, tmp_path):
        beans = _spring_beans("com.example.LoginBean")
        _java(tmp_path, "com.example.LoginBean", 'logger.info("hello");')
        out = scan_getbean(beans, tmp_path)
        assert out["implicit_deps"]["com.example.LoginBean"] == []

    def test_multiple_getbean_calls_all_captured(self, tmp_path):
        beans = _spring_beans("com.example.LoginBean")
        _java(
            tmp_path,
            "com.example.LoginBean",
            'helper.getBean("userService"); helper.getBean("authService");',
        )
        out = scan_getbean(beans, tmp_path)
        deps = out["implicit_deps"]["com.example.LoginBean"]
        assert "userService" in deps
        assert "authService" in deps

    def test_deduplicates_bean_names_within_class(self, tmp_path):
        beans = _spring_beans("com.example.LoginBean")
        _java(
            tmp_path,
            "com.example.LoginBean",
            'helper.getBean("userService"); helper.getBean("userService");',
        )
        out = scan_getbean(beans, tmp_path)
        assert out["implicit_deps"]["com.example.LoginBean"].count("userService") == 1

    def test_only_classes_in_spring_beans_scanned(self, tmp_path):
        beans = _spring_beans("com.example.A")
        _java(tmp_path, "com.example.A", 'helper.getBean("fromA");')
        _java(tmp_path, "com.example.B", 'helper.getBean("fromB");')  # not in beans
        out = scan_getbean(beans, tmp_path)
        assert "com.example.A" in out["implicit_deps"]
        assert "com.example.B" not in out["implicit_deps"]

    def test_scans_multiple_beans(self, tmp_path):
        beans = _spring_beans("com.example.A", "com.example.B")
        _java(tmp_path, "com.example.A", 'helper.getBean("svcA");')
        _java(tmp_path, "com.example.B", 'helper.getBean("svcB");')
        out = scan_getbean(beans, tmp_path)
        assert "svcA" in out["implicit_deps"]["com.example.A"]
        assert "svcB" in out["implicit_deps"]["com.example.B"]

    def test_missing_source_file_omitted_from_output(self, tmp_path):
        beans = _spring_beans("com.example.A", "com.example.Missing")
        _java(tmp_path, "com.example.A", 'helper.getBean("svc");')
        out = scan_getbean(beans, tmp_path)
        assert "svc" in out["implicit_deps"]["com.example.A"]
        assert "com.example.Missing" not in out["implicit_deps"]

    def test_getbean_without_object_prefix(self, tmp_path):
        beans = _spring_beans("com.example.A")
        _java(tmp_path, "com.example.A", 'getBean("directCall");')
        out = scan_getbean(beans, tmp_path)
        assert "directCall" in out["implicit_deps"]["com.example.A"]

    def test_empty_spring_beans_returns_empty_implicit_deps(self, tmp_path):
        out = scan_getbean({"beans": {}}, tmp_path)
        assert out["implicit_deps"] == {}

    def test_output_keyed_by_fqcn_not_bean_name(self, tmp_path):
        beans = _spring_beans("com.example.web.LoginBean")
        _java(tmp_path, "com.example.web.LoginBean", 'helper.getBean("svc");')
        out = scan_getbean(beans, tmp_path)
        assert "com.example.web.LoginBean" in out["implicit_deps"]

    def test_output_is_json_serialisable(self, tmp_path):
        beans = _spring_beans("com.example.A")
        _java(tmp_path, "com.example.A", 'helper.getBean("svc");')
        out = scan_getbean(beans, tmp_path)
        assert json.loads(json.dumps(out)) == out

    def test_does_not_mutate_input(self, tmp_path):
        beans = _spring_beans("com.example.A")
        _java(tmp_path, "com.example.A", 'helper.getBean("svc");')
        import copy

        original = copy.deepcopy(beans)
        scan_getbean(beans, tmp_path)
        assert beans == original
