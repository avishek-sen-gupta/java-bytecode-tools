# tests/test_buildcg_corpus.py
from unittest.mock import MagicMock, patch

from org.mojo.tools.j2ee.buildcg_corpus import _build_one


def test_build_one_skips_when_output_exists_and_not_forced(tmp_path):
    out_dir = tmp_path / "out"
    jar = tmp_path / "foo.jar"
    jar.write_bytes(b"")
    cg = out_dir / "cg" / "foo.json"
    cg.parent.mkdir(parents=True)
    cg.write_text("{}")

    with patch("org.mojo.tools.j2ee.buildcg_corpus.subprocess.run") as run:
        outcome, _ = _build_one(jar, out_dir, "2g", {})

    run.assert_not_called()
    assert outcome == "SKIP"


def test_build_one_rebuilds_when_forced(tmp_path, monkeypatch):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    out_dir = tmp_path / "out"
    jar = tmp_path / "foo.jar"
    jar.write_bytes(b"")
    cg = out_dir / "cg" / "foo.json"
    cg.parent.mkdir(parents=True)
    cg.write_text("{}")

    with patch(
        "org.mojo.tools.j2ee.buildcg_corpus.subprocess.run",
        return_value=MagicMock(returncode=0),
    ) as run:
        outcome, _ = _build_one(jar, out_dir, "2g", {}, force=True)

    run.assert_called_once()
    assert outcome == "OK"


def test_build_one_still_builds_when_output_absent_and_not_forced(
    tmp_path, monkeypatch
):
    """force=False must not skip a genuinely-missing output -- only an existing one."""
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    out_dir = tmp_path / "out"
    jar = tmp_path / "foo.jar"
    jar.write_bytes(b"")

    with patch(
        "org.mojo.tools.j2ee.buildcg_corpus.subprocess.run",
        return_value=MagicMock(returncode=0),
    ) as run:
        outcome, _ = _build_one(jar, out_dir, "2g", {}, force=False)

    run.assert_called_once()
    assert outcome == "OK"
