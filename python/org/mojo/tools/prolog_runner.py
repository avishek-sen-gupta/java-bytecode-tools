"""CLI orchestrator for the Prolog micro-pass pipeline.

Usage:
    prolog-runner --input facts.pl --output transformed.pl
    prolog-runner --input facts.pl --output transformed.pl --passes type-simplify,boxing-eliminate
    prolog-runner --input facts.pl --output transformed.pl --keep-intermediates
"""

import argparse
import logging
import shutil
import subprocess
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

_log = logging.getLogger(__name__)


@dataclass(frozen=True)
class Pass:
    name: str
    filename: str
    deps: tuple[str, ...] = ()


PASSES: tuple[Pass, ...] = (
    Pass("type-simplify", "pass01_type_simplify.pl"),
    Pass("boxing-eliminate", "pass02_boxing_eliminate.pl"),
    Pass("string-builder-collapse", "pass03_string_builder_collapse.pl"),
    Pass("null-check-extract", "pass04_null_check_extract.pl"),
    Pass("iterator-canonicalize", "pass05_iterator_canonicalize.pl"),
    Pass("accessor-detect", "pass06_accessor_detect.pl"),
    Pass("accessor-inline", "pass07_accessor_inline.pl", deps=("accessor-detect",)),
    Pass("guard-group", "pass08_guard_group.pl", deps=("null-check-extract",)),
    Pass(
        "entity-shape-extract",
        "pass09_entity_shape_extract.pl",
        deps=("type-simplify",),
    ),
    Pass(
        "data-flow-direction",
        "pass10_data_flow_direction.pl",
        deps=("accessor-inline", "entity-shape-extract"),
    ),
    Pass(
        "delegation-detect",
        "pass11_delegation_detect.pl",
        deps=("type-simplify", "accessor-inline"),
    ),
)


def resolve_passes(
    all_passes: tuple[Pass, ...], selected: tuple[str, ...]
) -> tuple[Pass, ...]:
    """Filter passes to selected subset, preserving dependency order.

    If selected is empty, return all passes.
    Raises ValueError if a selected pass depends on a pass not in the selection.
    """
    if not selected:
        return all_passes

    selected_set = frozenset(selected)
    pass_by_name = {p.name: p for p in all_passes}

    for name in selected:
        if name not in pass_by_name:
            raise ValueError(f"Unknown pass: {name}")

    for name in selected:
        p = pass_by_name[name]
        for dep in p.deps:
            if dep not in selected_set:
                raise ValueError(
                    f"Pass '{name}' depends on '{dep}' which is not in the selected set"
                )

    return tuple(p for p in all_passes if p.name in selected_set)


def default_prolog_dir() -> Path:
    """Locates the repo-root prolog/ directory (lib/driver.pl, passes/*.pl).

    This file lives at python/org/mojo/tools/prolog_runner.py, five directories
    below the repo root — parents[4] from the resolved file path is the root.
    """
    return Path(__file__).resolve().parents[4] / "prolog"


def run_pipeline(
    input_path: Path,
    output_path: Path,
    passes: tuple[Pass, ...],
    prolog_dir: Path,
    keep_intermediates: bool = False,
) -> Path | None:
    """Run the pass pipeline, returning the intermediates dir if kept."""
    tmp_dir = Path(tempfile.mkdtemp(prefix="prolog_passes_"))
    driver_pl = prolog_dir / "lib" / "driver.pl"
    passes_dir = prolog_dir / "passes"

    try:
        # Copy input as step 0
        step_0 = tmp_dir / "pass_00_input.pl"
        shutil.copy2(input_path, step_0)
        prev_output = step_0

        for i, p in enumerate(passes, start=1):
            step_output = tmp_dir / f"pass_{i:02d}_{p.name}.pl"
            pass_file = passes_dir / p.filename

            _log.info("pass %d/%d: %s", i, len(passes), p.name)

            result = subprocess.run(
                [
                    "swipl",
                    "-g",
                    "main",
                    str(driver_pl),
                    "--",
                    str(prev_output),
                    str(pass_file),
                    str(step_output),
                ],
                capture_output=True,
                text=True,
            )

            if result.returncode != 0:
                _log.error(
                    "pass '%s' failed (exit %d): %s",
                    p.name,
                    result.returncode,
                    result.stderr,
                )
                sys.exit(1)

            prev_output = step_output

        # Copy final output
        shutil.copy2(prev_output, output_path)
        _log.info("Wrote %s", output_path)

        if keep_intermediates:
            _log.info("Intermediates kept in %s", tmp_dir)
            return tmp_dir
        return None
    finally:
        if not keep_intermediates:
            shutil.rmtree(tmp_dir, ignore_errors=True)


def main():
    parser = argparse.ArgumentParser(
        description="Run Prolog micro-pass pipeline over a factbase."
    )
    parser.add_argument("--input", required=True, help="Path to input .pl factbase")
    parser.add_argument("--output", required=True, help="Path for output .pl factbase")
    parser.add_argument(
        "--passes",
        default="",
        help="Comma-separated pass names (default: all passes)",
    )
    parser.add_argument(
        "--keep-intermediates",
        action="store_true",
        help="Keep intermediate .pl files in temp directory",
    )
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, stream=sys.stderr, format="%(message)s")

    prolog_dir = default_prolog_dir()

    selected = tuple(s.strip() for s in args.passes.split(",") if s.strip())
    passes = resolve_passes(PASSES, selected)

    _log.info("Running %d passes", len(passes))

    run_pipeline(
        input_path=Path(args.input),
        output_path=Path(args.output),
        passes=passes,
        prolog_dir=prolog_dir,
        keep_intermediates=args.keep_intermediates,
    )


if __name__ == "__main__":
    main()
