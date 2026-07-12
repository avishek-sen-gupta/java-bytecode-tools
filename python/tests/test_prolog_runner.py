"""Tests for prolog_runner orchestration logic."""

import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest

from org.mojo.tools.prolog_runner import (
    Pass,
    resolve_passes,
    run_pipeline,
    default_prolog_dir,
    PASSES,
)


class TestPassStructure:
    """Tests for Pass dataclass and PASSES tuple structure."""

    def test_all_passes_have_unique_names(self):
        names = [p.name for p in PASSES]
        assert len(names) == len(set(names))

    def test_all_passes_have_unique_filenames(self):
        filenames = [p.filename for p in PASSES]
        assert len(filenames) == len(set(filenames))

    def test_pass_deps_reference_existing_passes(self):
        names = frozenset(p.name for p in PASSES)
        for p in PASSES:
            for dep in p.deps:
                assert dep in names, f"{p.name} depends on unknown pass {dep}"

    def test_pass_is_frozen(self):
        p = Pass(name="test", filename="test.pl", deps=())
        with pytest.raises(AttributeError):
            p.name = "changed"


class TestResolvePass:
    """Tests for resolve_passes function."""

    def test_resolve_all_passes_preserves_order(self):
        resolved = resolve_passes(PASSES, selected=())
        assert resolved == PASSES

    def test_resolve_subset_returns_topological_dependency_order(self):
        resolved = resolve_passes(
            PASSES, selected=("boxing-eliminate", "type-simplify")
        )
        names = tuple(p.name for p in resolved)
        assert names == ("type-simplify", "boxing-eliminate")

    def test_resolve_subset_missing_dep_raises(self):
        with pytest.raises(ValueError, match="accessor-detect"):
            resolve_passes(PASSES, selected=("accessor-inline",))

    def test_resolve_single_no_deps(self):
        resolved = resolve_passes(PASSES, selected=("type-simplify",))
        assert len(resolved) == 1
        assert resolved[0].name == "type-simplify"


class TestDefaultPrologDir:
    """Tests for default_prolog_dir, which locates the repo-root prolog/ directory."""

    def test_resolves_to_repo_root_prolog_dir(self):
        prolog_dir = default_prolog_dir()
        assert prolog_dir.name == "prolog"
        assert (prolog_dir / "lib" / "driver.pl").exists()
        assert (prolog_dir / "passes" / "pass01_type_simplify.pl").exists()


class TestRunPipeline:
    """Tests for subprocess invocation and pipeline orchestration."""

    def _make_pass(self, name="test", filename="test.pl", deps=()):
        return Pass(name=name, filename=filename, deps=deps)

    def test_run_pipeline_calls_swipl_per_pass(self, tmp_path):
        input_pl = tmp_path / "input.pl"
        input_pl.write_text('method_id(m1, "sig").\n')
        output_pl = tmp_path / "output.pl"

        passes = (
            self._make_pass("p1", "pass01.pl"),
            self._make_pass("p2", "pass02.pl"),
        )

        with patch("org.mojo.tools.prolog_runner.subprocess.run") as mock_run:

            def side_effect(*args, **kwargs):
                cmd = args[0]
                out_path = cmd[-1]  # last arg is output path
                Path(out_path).write_text('method_id(m1, "sig").\n')
                return subprocess.CompletedProcess(args=cmd, returncode=0)

            mock_run.side_effect = side_effect
            run_pipeline(
                input_path=input_pl,
                output_path=output_pl,
                passes=passes,
                prolog_dir=tmp_path,
                keep_intermediates=False,
            )

        assert mock_run.call_count == 2

    def test_run_pipeline_aborts_on_failure(self, tmp_path):
        input_pl = tmp_path / "input.pl"
        input_pl.write_text('method_id(m1, "sig").\n')
        output_pl = tmp_path / "output.pl"

        passes = (self._make_pass("p1", "pass01.pl"),)

        with patch("org.mojo.tools.prolog_runner.subprocess.run") as mock_run:
            mock_run.return_value = subprocess.CompletedProcess(
                args=[], returncode=1, stderr="Error in pass"
            )

            with pytest.raises(SystemExit):
                run_pipeline(
                    input_path=input_pl,
                    output_path=output_pl,
                    passes=passes,
                    prolog_dir=tmp_path,
                    keep_intermediates=False,
                )

    def test_keep_intermediates_preserves_temp_dir(self, tmp_path):
        input_pl = tmp_path / "input.pl"
        input_pl.write_text('method_id(m1, "sig").\n')
        output_pl = tmp_path / "output.pl"

        passes = (self._make_pass("p1", "pass01.pl"),)

        with patch("org.mojo.tools.prolog_runner.subprocess.run") as mock_run:

            def side_effect(*args, **kwargs):
                cmd = args[0]
                out_path = cmd[-1]
                Path(out_path).write_text('method_id(m1, "sig").\n')
                return subprocess.CompletedProcess(args=cmd, returncode=0)

            mock_run.side_effect = side_effect
            result_dir = run_pipeline(
                input_path=input_pl,
                output_path=output_pl,
                passes=passes,
                prolog_dir=tmp_path,
                keep_intermediates=True,
            )

        assert result_dir is not None
        assert result_dir.exists()
