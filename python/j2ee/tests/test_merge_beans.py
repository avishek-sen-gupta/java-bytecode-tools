"""TDD tests for merge-beans — merge multiple UnifiedBeans inputs."""

import copy
import json

from org.mojo.tools.j2ee.merge_beans import merge_beans


def _jsf_bean(fqcn: str) -> dict:
    return {
        "fqcn": fqcn,
        "scope": "session",
        "framework": "jsf",
        "wiring": {},
        "metadata": {"entry_points": []},
    }


def _spring_bean(
    fqcn: str, wiring: dict | None = None, metadata: dict | None = None
) -> dict:
    return {
        "fqcn": fqcn,
        "scope": "singleton",
        "framework": "spring",
        "wiring": dict(wiring) if wiring is not None else {},
        "metadata": dict(metadata) if metadata is not None else {},
    }


def _ub(beans: dict) -> dict:
    return {"beans": beans}


class TestMergeBeans:
    def test_single_input_passthrough(self):
        inp = _ub({"loginBean": _jsf_bean("com.example.Login")})
        out = merge_beans([inp])
        assert "loginBean" in out["beans"]
        assert out["beans"]["loginBean"]["fqcn"] == "com.example.Login"

    def test_merges_disjoint_beans(self):
        jsf = _ub({"loginBean": _jsf_bean("com.example.Login")})
        spring = _ub({"userService": _spring_bean("com.example.UserSvc")})
        out = merge_beans([jsf, spring])
        assert "loginBean" in out["beans"]
        assert "userService" in out["beans"]

    def test_jsf_wins_on_name_conflict(self):
        jsf = _ub({"svc": _jsf_bean("com.example.JsfSvc")})
        spring = _ub({"svc": _spring_bean("com.example.SpringSvc")})
        out = merge_beans([jsf, spring])
        assert out["beans"]["svc"]["fqcn"] == "com.example.JsfSvc"
        assert out["beans"]["svc"]["framework"] == "jsf"

    def test_conflict_emits_warning(self, capsys):
        jsf = _ub({"svc": _jsf_bean("com.example.JsfSvc")})
        spring = _ub({"svc": _spring_bean("com.example.SpringSvc")})
        merge_beans([jsf, spring])
        captured = capsys.readouterr()
        assert "svc" in captured.err

    def test_wiring_is_unioned(self):
        b1 = _ub(
            {
                "svc": _spring_bean(
                    "com.example.Svc",
                    wiring={
                        "depA": {"source": "explicit", "via": '<property ref="depA"/>'}
                    },
                )
            }
        )
        b2 = _ub(
            {
                "svc": _spring_bean(
                    "com.example.Svc",
                    wiring={"depB": {"source": "implicit", "via": 'getBean("depB")'}},
                )
            }
        )
        out = merge_beans([b1, b2])
        assert "depA" in out["beans"]["svc"]["wiring"]
        assert "depB" in out["beans"]["svc"]["wiring"]

    def test_metadata_last_writer_wins(self):
        b1 = _ub(
            {
                "svc": _spring_bean(
                    "com.example.Svc",
                    metadata={"serviceUrl": {"value": "http://a/svc"}},
                )
            }
        )
        b2 = _ub(
            {
                "svc": _spring_bean(
                    "com.example.Svc",
                    metadata={"serviceUrl": {"value": "http://b/svc"}},
                )
            }
        )
        out = merge_beans([b1, b2])
        assert out["beans"]["svc"]["metadata"]["serviceUrl"]["value"] == "http://b/svc"

    def test_metadata_conflict_emits_warning(self, capsys):
        b1 = _ub(
            {
                "svc": _spring_bean(
                    "com.example.Svc",
                    metadata={"serviceUrl": {"value": "http://a/svc"}},
                )
            }
        )
        b2 = _ub(
            {
                "svc": _spring_bean(
                    "com.example.Svc",
                    metadata={"serviceUrl": {"value": "http://b/svc"}},
                )
            }
        )
        merge_beans([b1, b2])
        captured = capsys.readouterr()
        assert "serviceUrl" in captured.err or "svc" in captured.err

    def test_multiple_spring_inputs(self):
        s1 = _ub({"beanA": _spring_bean("com.example.A")})
        s2 = _ub({"beanB": _spring_bean("com.example.B")})
        s3 = _ub({"beanC": _spring_bean("com.example.C")})
        out = merge_beans([s1, s2, s3])
        assert "beanA" in out["beans"]
        assert "beanB" in out["beans"]
        assert "beanC" in out["beans"]

    def test_empty_inputs_returns_empty(self):
        out = merge_beans([])
        assert out == {"beans": {}}

    def test_output_is_json_serialisable(self):
        jsf = _ub({"loginBean": _jsf_bean("com.example.Login")})
        spring = _ub({"userService": _spring_bean("com.example.UserSvc")})
        out = merge_beans([jsf, spring])
        assert json.loads(json.dumps(out)) == out

    def test_does_not_mutate_inputs(self):
        jsf = _ub({"loginBean": _jsf_bean("com.example.Login")})
        spring = _ub({"userService": _spring_bean("com.example.UserSvc")})
        original_jsf = copy.deepcopy(jsf)
        original_spring = copy.deepcopy(spring)
        merge_beans([jsf, spring])
        assert jsf == original_jsf
        assert spring == original_spring
