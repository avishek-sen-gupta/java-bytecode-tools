# tests/test_buildcg_corpus.py
import pathlib
from unittest.mock import MagicMock, patch

from org.mojo.tools.j2ee.buildcg_corpus import Outcome, _build_one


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
    assert outcome == Outcome.SKIP


def test_build_one_rebuilds_when_forced(tmp_path, monkeypatch):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    out_dir = tmp_path / "out"
    jar = tmp_path / "foo.jar"
    jar.write_bytes(b"")
    cg = out_dir / "cg" / "foo.json"
    cg.parent.mkdir(parents=True)
    cg.write_text("{}")

    with patch(
        "org.mojo.tools.j2ee.buildcg_corpus.subprocess.run", _fake_buildcg(0)
    ) as run:
        outcome, _ = _build_one(jar, out_dir, "2g", {}, force=True)

    run.assert_called_once()
    assert outcome == Outcome.OK


def test_build_one_still_builds_when_output_absent_and_not_forced(
    tmp_path, monkeypatch
):
    """force=False must not skip a genuinely-missing output -- only an existing one."""
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    out_dir = tmp_path / "out"
    jar = tmp_path / "foo.jar"
    jar.write_bytes(b"")

    with patch(
        "org.mojo.tools.j2ee.buildcg_corpus.subprocess.run", _fake_buildcg(0)
    ) as run:
        outcome, _ = _build_one(jar, out_dir, "2g", {}, force=False)

    run.assert_called_once()
    assert outcome == Outcome.OK


def _fake_buildcg(code: int, content: str = '{"partial": true}'):
    """A subprocess.run stand-in that writes content to the --output path, as the
    real buildcg does before it is known whether the run succeeded."""

    def run(argv, **_):
        pathlib.Path(argv[argv.index("--output") + 1]).write_text(content)
        return MagicMock(returncode=code)

    return MagicMock(side_effect=run)


def test_build_one_failed_run_leaves_no_output_so_a_rerun_rebuilds(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    out_dir = tmp_path / "out"
    jar = tmp_path / "foo.jar"
    jar.write_bytes(b"")

    with patch("org.mojo.tools.j2ee.buildcg_corpus.subprocess.run", _fake_buildcg(1)):
        failed, _ = _build_one(jar, out_dir, "2g", {})
    assert (failed, list((out_dir / "cg").iterdir())) == (Outcome.FAIL, [])

    with patch(
        "org.mojo.tools.j2ee.buildcg_corpus.subprocess.run",
        _fake_buildcg(0, '{"complete": true}'),
    ):
        rerun, _ = _build_one(jar, out_dir, "2g", {})
    assert rerun == Outcome.OK
    assert [p.name for p in (out_dir / "cg").iterdir()] == ["foo.json"]
    assert (out_dir / "cg" / "foo.json").read_text() == '{"complete": true}'


def test_build_one_run_that_exits_zero_without_output_is_a_failure(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    jar = tmp_path / "foo.jar"
    jar.write_bytes(b"")
    with patch(
        "org.mojo.tools.j2ee.buildcg_corpus.subprocess.run",
        return_value=MagicMock(returncode=0),
    ):
        outcome, _ = _build_one(jar, tmp_path / "out", "2g", {})
    assert outcome == Outcome.FAIL


def test_build_one_forced_run_that_fails_leaves_no_old_output(tmp_path, monkeypatch):
    monkeypatch.setenv("JBT_HOME", str(tmp_path))
    out_dir = tmp_path / "out"
    jar = tmp_path / "foo.jar"
    jar.write_bytes(b"")
    cg = out_dir / "cg" / "foo.json"
    cg.parent.mkdir(parents=True)
    cg.write_text("old graph")

    with patch("org.mojo.tools.j2ee.buildcg_corpus.subprocess.run", _fake_buildcg(1)):
        outcome, _ = _build_one(jar, out_dir, "2g", {}, force=True)

    assert (outcome, list(cg.parent.iterdir())) == (Outcome.FAIL, [])
