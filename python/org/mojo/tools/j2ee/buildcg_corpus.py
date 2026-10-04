"""Build a whole-program call graph for every JAR in --reactor-dir.

Runs buildcg for each JAR, writing one JSON call graph per JAR into cg/.
Skips JARs where the output already exists, unless --force is given.

    uv run buildcg-corpus --reactor-dir build/jars --out-dir DIR [--extra-cp extra-cp.jsonl] [--force]

Output:  <--out-dir>/cg/<jar-stem>.json
"""

import argparse
import concurrent.futures
import json
import logging
import os
import pathlib
import subprocess
import sys
import time
from collections import Counter
from enum import Enum

logger = logging.getLogger(__name__)

_DEFAULT_JAVA_OPTS = (
    "-Xss16m -Xmx10g -XX:+UseG1GC "
    "-Dorg.slf4j.simpleLogger.log.sootup.callgraph.AbstractCallGraphAlgorithm=error"
)
_HEAP_FLAG = "-Xmx"
_JAR_SUFFIX = ".jar"
PARTIAL_SUFFIX = ".partial"
WORKERS = 2
HEAP = "6g"
_SECONDS_PER_MINUTE = 60
_SECONDS_PER_HOUR = 3600


class Outcome(Enum):
    OK = "OK"
    FAIL = "FAIL"
    SKIP = "SKIP"


def jbt_home() -> str:
    home = os.environ.get("JBT_HOME", "")
    if not home:
        sys.exit(
            "JBT_HOME is not set — it must point to the java-bytecode-tools repo root"
        )
    return home


def java_opts(heap: str) -> str:
    kept = (a for a in _DEFAULT_JAVA_OPTS.split() if not a.startswith(_HEAP_FLAG))
    return " ".join([*kept, _HEAP_FLAG + heap])


def jar_stem(jar: pathlib.Path) -> str:
    return jar.name.removesuffix(_JAR_SUFFIX)


def buildcg_argv(
    script: str, jar: pathlib.Path, extras: list[str], output: pathlib.Path
) -> list[str]:
    return [script, ":".join([str(jar), *extras]), "buildcg", "--output", str(output)]


def elapsed(seconds: float) -> str:
    whole = round(seconds)
    if whole < _SECONDS_PER_MINUTE:
        return f"{whole}s"
    if whole < _SECONDS_PER_HOUR:
        minutes, secs = divmod(whole, _SECONDS_PER_MINUTE)
        return f"{minutes}m{secs:02d}s"
    return f"{whole // _SECONDS_PER_HOUR}h{whole % _SECONDS_PER_HOUR // _SECONDS_PER_MINUTE:02d}m"


def progress_line(
    outcome: Outcome,
    finished: int,
    total: int,
    stem: str,
    seconds: float,
    log: pathlib.Path,
) -> str:
    head = f"[{finished:>{len(str(total))}}/{total}]"
    if outcome is Outcome.SKIP:
        return f"{head} SKIP {stem}"
    if outcome is Outcome.FAIL:
        return f"{head} FAIL {stem} ({elapsed(seconds)}) — see {log}"
    return f"{head} OK   {stem} ({elapsed(seconds)})"


def _log_path(out_dir: pathlib.Path, jar: pathlib.Path) -> pathlib.Path:
    return out_dir / "logs" / f"{jar_stem(jar)}.buildcg.log"


def _output_path(out_dir: pathlib.Path, jar: pathlib.Path) -> pathlib.Path:
    return out_dir / "cg" / f"{jar_stem(jar)}.json"


def _build_one(
    jar: pathlib.Path,
    out_dir: pathlib.Path,
    heap: str,
    extra_cp: dict[str, list[str]],
    force: bool = False,
) -> tuple[Outcome, float]:
    out = _output_path(out_dir, jar)
    if force:
        out.unlink(missing_ok=True)
    if out.exists():
        return Outcome.SKIP, 0.0
    out.parent.mkdir(parents=True, exist_ok=True)
    log = _log_path(out_dir, jar)
    log.parent.mkdir(parents=True, exist_ok=True)

    # A file at `out` must mean a complete graph, because the next run skips it.
    partial = out.with_name(out.name + PARTIAL_SUFFIX)
    script = os.path.join(jbt_home(), "scripts", "bytecode.sh")
    argv = buildcg_argv(script, jar, extra_cp.get(jar.name, []), partial)

    started = time.monotonic()
    with open(log, "w") as f:
        code = subprocess.run(
            argv,
            env={**os.environ, "BYTECODE_JAVA_OPTS": java_opts(heap)},
            stdout=f,
            stderr=subprocess.STDOUT,
        ).returncode
    seconds = time.monotonic() - started
    if code != 0 or not partial.exists():
        partial.unlink(missing_ok=True)
        return Outcome.FAIL, seconds
    partial.replace(out)
    return Outcome.OK, seconds


def _fanout(
    jars: list[pathlib.Path],
    out_dir: pathlib.Path,
    workers: int,
    heap: str,
    extra_cp: dict[str, list[str]],
    force: bool = False,
) -> Counter[Outcome]:
    started = time.monotonic()

    def work(jar: pathlib.Path) -> tuple[Outcome, float]:
        if force or not _output_path(out_dir, jar).exists():
            logger.info("START %s", jar_stem(jar))
        return _build_one(jar, out_dir, heap, extra_cp, force=force)

    outcomes: Counter[Outcome] = Counter()
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(work, jar): jar for jar in jars}
        for finished, future in enumerate(concurrent.futures.as_completed(futures), 1):
            jar = futures[future]
            outcome, seconds = future.result()
            outcomes[outcome] += 1
            logger.info(
                progress_line(
                    outcome,
                    finished,
                    len(jars),
                    jar_stem(jar),
                    seconds,
                    _log_path(out_dir, jar),
                )
            )
    logger.info("\n%d jar(s) in %s", len(jars), elapsed(time.monotonic() - started))
    return outcomes


def load_extra_cp(path: str) -> dict[str, list[str]]:
    """Extra-cp JSONL as {own JAR filename: extra JARs}."""
    with open(path) as f:
        rows = [json.loads(line) for line in f if line.strip()]
    return {row["jar"]: row.get("extra_jars", []) for row in rows}


def main() -> None:
    parser = argparse.ArgumentParser(
        description=__doc__,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    parser.add_argument(
        "--reactor-dir",
        required=True,
        metavar="DIR",
        help="Directory of compiled JARs; one buildcg run per JAR.",
    )
    parser.add_argument(
        "--workers", type=int, default=int(os.environ.get("WORKERS") or WORKERS)
    )
    parser.add_argument("--heap", default=os.environ.get("HEAP") or HEAP)
    parser.add_argument(
        "--force",
        action="store_true",
        help="Delete every existing call graph and rebuild it; a failed JAR is left with no output.",
    )
    parser.add_argument(
        "--extra-cp",
        metavar="FILE",
        default="",
        help="JSONL from extra-cp: extra JARs to add per reactor JAR.",
    )
    parser.add_argument(
        "--out-dir",
        required=True,
        metavar="DIR",
        help="Directory to write cg/ and logs/ into. No implicit default.",
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(message)s", stream=sys.stdout, force=True
    )
    out_dir = pathlib.Path(args.out_dir)
    extra_cp = load_extra_cp(args.extra_cp) if args.extra_cp else {}
    jars = sorted(pathlib.Path(args.reactor_dir).glob("*" + _JAR_SUFFIX))
    logger.info(
        "buildcg-corpus: %d jar(s), %d worker(s), heap %s, out %s",
        len(jars),
        args.workers,
        args.heap,
        out_dir,
    )
    counts = _fanout(jars, out_dir, args.workers, args.heap, extra_cp, force=args.force)
    if counts[Outcome.FAIL]:
        sys.exit(1)


if __name__ == "__main__":
    main()
