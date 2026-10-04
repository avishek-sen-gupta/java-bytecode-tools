"""Build a whole-program call graph for every JAR in --reactor-dir.

Runs buildcg for each JAR, writing one JSON call graph per JAR into cg/.
Skips JARs where the output already exists, unless --force is given.

    uv run buildcg-corpus --reactor-dir build/jars --out-dir DIR [--extra-cp extra-cp.jsonl] [--force]

Output:  <--out-dir>/cg/<jar-stem>.json
"""

import argparse
import concurrent.futures
import json
import os
import pathlib
import subprocess
import sys
import time

_DEFAULT_JAVA_OPTS = (
    "-Xss16m -Xmx10g -XX:+UseG1GC "
    "-Dorg.slf4j.simpleLogger.log.sootup.callgraph.AbstractCallGraphAlgorithm=error"
)


def _jbt_home() -> str:
    home = os.environ.get("JBT_HOME")
    if not home:
        sys.exit(
            "JBT_HOME is not set — it must point to the java-bytecode-tools repo root"
        )
    return home


PARTIAL_SUFFIX = ".partial"
WORKERS = 2
HEAP = "6g"


def java_opts(heap):
    return " ".join(
        arg for arg in _DEFAULT_JAVA_OPTS.split() if not arg.startswith("-Xmx")
    ) + (" -Xmx%s" % heap)


def _build_one(jar, out_dir, heap, extra_cp, force=False):
    stem = jar.name[: -len(".jar")]
    out = out_dir / "cg" / (stem + ".json")
    if out.exists() and not force:
        return "SKIP", 0.0
    out.parent.mkdir(parents=True, exist_ok=True)

    log = out_dir / "logs" / (stem + ".buildcg.log")
    log.parent.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env["BYTECODE_JAVA_OPTS"] = java_opts(heap)

    extras = extra_cp.get(jar.name, [])
    cp = ":".join([str(jar)] + extras)

    script = os.path.join(_jbt_home(), "scripts", "bytecode.sh")
    partial = out.with_name(out.name + PARTIAL_SUFFIX)
    argv = [script, cp, "buildcg", "--output", str(partial)]

    started = time.monotonic()
    with open(log, "w") as f:
        code = subprocess.run(
            argv, env=env, stdout=f, stderr=subprocess.STDOUT
        ).returncode
    seconds = time.monotonic() - started
    if code != 0 or not partial.exists():
        partial.unlink(missing_ok=True)
        return "FAIL", seconds
    partial.replace(out)
    return "OK", seconds


def _elapsed(seconds):
    seconds = round(seconds)
    if seconds < 60:
        return "%ds" % seconds
    if seconds < 3600:
        return "%dm%02ds" % divmod(seconds, 60)
    return "%dh%02dm" % (seconds // 3600, seconds % 3600 // 60)


def _fanout(jars, out_dir, workers, heap, extra_cp, force=False):
    total = len(jars)
    counts = {}
    started = time.monotonic()

    def work(jar):
        stem = jar.name[: -len(".jar")]
        if force or not (out_dir / "cg" / (stem + ".json")).exists():
            print("START %s" % stem, flush=True)
        return _build_one(jar, out_dir, heap, extra_cp, force=force)

    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = {pool.submit(work, jar): jar for jar in jars}
        for finished, future in enumerate(concurrent.futures.as_completed(futures), 1):
            jar = futures[future]
            stem = jar.name[: -len(".jar")]
            outcome, seconds = future.result()
            counts[outcome] = counts.get(outcome, 0) + 1
            head = "[%*d/%d]" % (len(str(total)), finished, total)
            if outcome == "SKIP":
                print("%s SKIP %s" % (head, stem), flush=True)
            elif outcome == "FAIL":
                log = out_dir / "logs" / (stem + ".buildcg.log")
                print(
                    "%s FAIL %s (%s) — see %s" % (head, stem, _elapsed(seconds), log),
                    flush=True,
                )
            else:
                print("%s OK   %s (%s)" % (head, stem, _elapsed(seconds)), flush=True)

    print(
        "\n%d jar(s) in %s" % (total, _elapsed(time.monotonic() - started)), flush=True
    )
    return counts


def _load_extra_cp(path: str) -> dict[str, list[str]]:
    """Load extra-cp JSONL into a dict keyed by own JAR filename."""
    result: dict[str, list[str]] = {}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            row = json.loads(line)
            result[row["jar"]] = row.get("extra_jars", [])
    return result


def main():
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
        help="Rebuild every JAR's call graph even if its output already exists.",
    )
    parser.add_argument(
        "--extra-cp",
        metavar="FILE",
        help="JSONL from extra-cp: extra JARs to add per reactor JAR.",
    )
    parser.add_argument(
        "--out-dir",
        required=True,
        metavar="DIR",
        help="Directory to write cg/ and logs/ into. No implicit default.",
    )
    args = parser.parse_args()
    out_dir = pathlib.Path(args.out_dir)
    extra_cp = _load_extra_cp(args.extra_cp) if args.extra_cp else {}
    jars = sorted(pathlib.Path(args.reactor_dir).glob("*.jar"))
    print(
        "buildcg-corpus: %d jar(s), %d worker(s), heap %s, out %s"
        % (len(jars), args.workers, args.heap, out_dir),
        flush=True,
    )
    counts = _fanout(jars, out_dir, args.workers, args.heap, extra_cp, force=args.force)
    if counts.get("FAIL"):
        sys.exit(1)


if __name__ == "__main__":
    main()
