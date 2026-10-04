"""Batch el-precompute runner — one EL map per web app in the reactor.

Mirrors buildcg_corpus: iterates reactor JARs, derives the source
project path, and runs bean-registry + el-precompute for each web app.

Usage:
    el-precompute-corpus \\
        --reactor-dir build/jars \\
        --corpus-root /path/to/corpus \\
        --jar-to-source-map jar-to-source.jsonl \\
        --extra-cp extra-cp.jsonl \\
        --platform-cp /path/to/servlet-api.jar:/path/to/jsf-api.jar \\
        --out-dir output/el-maps

--jar-to-source-map is a JSONL file, one row per reactor JAR, mapping it to
every corpus_root subdirectory that contributed to it (a JAR may be built
from more than one source project):
    {"jar": "<reactor JAR filename>", "sources": ["<corpus_root subdirectory name>", ...]}
How a reactor JAR's filename relates to its source project directory names
is a fact about your build's own layout and naming conventions, not
something el-precompute-corpus can assume or derive — compute the mapping
however your build does, and pass it in.

--platform-cp is required for any app that uses server-provided APIs. Bean classes
are loaded to read their properties, and loading fails without the JARs their
signatures mention. You will need the application server's own API JARs — for
WebSphere Application Server, those under its plugins/ directory (JSF, Servlet,
Portlet container, EJB). Add any third-party JARs the beans use that not every
WAR bundles (a UI component library, a logging library), and any shared component
JAR bundled in only some apps' WEB-INF/lib. Give absolute paths: the shell does not
expand ~ inside quotes.
"""

import argparse
import json
import logging
import os
import pathlib
import subprocess
import sys
import tempfile
import time
from collections import Counter
from collections.abc import Sequence
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from enum import Enum

from org.mojo.tools.j2ee.buildcg_corpus import PARTIAL_SUFFIX, jbt_home, load_extra_cp

logger = logging.getLogger(__name__)

WORKERS = 4
DEFAULT_EXTENSIONS = "jsp,jspf,xhtml"
BEAN_REGISTRY_TIMEOUT_S = 60
EL_TIMEOUT_S = 120
_BEAN_REGISTRY_NOTHING_TO_REGISTER = 3
_EL_JAVA_OPTS = (
    "-Xss4m -Xmx4g "
    f"-Dlog4jpath={pathlib.Path(tempfile.gettempdir()) / 'el-precompute-logs'}"
)


class Status(Enum):
    OK = "OK"
    SKIP = "SKIP"
    NOT_IN_MAP = "NOT_IN_MAP"
    NO_SOURCE = "NO_SOURCE"
    NO_WEB = "NO_WEB"
    MULTIPLE_WEB = "MULTIPLE_WEB"
    NO_BEANS = "NO_BEANS"
    FAIL_BEANS = "FAIL_BEANS"
    FAIL_EL = "FAIL_EL"
    FAIL_CP = "FAIL_CP"
    TIMEOUT = "TIMEOUT"

    @property
    def fails_the_run(self) -> bool:
        return self in _FAILURES

    @property
    def is_reported(self) -> bool:
        return self not in _QUIET


_FAILURES = frozenset(
    {
        Status.FAIL_BEANS,
        Status.FAIL_EL,
        Status.FAIL_CP,
        Status.MULTIPLE_WEB,
        Status.TIMEOUT,
    }
)
# NOT_IN_MAP and NO_SOURCE are quiet as statuses because they always carry warnings.
_QUIET = frozenset(
    {
        Status.SKIP,
        Status.NOT_IN_MAP,
        Status.NO_SOURCE,
        Status.NO_WEB,
        Status.NO_BEANS,
    }
)


@dataclass(frozen=True)
class AppResult:
    status: Status
    seconds: float
    warnings: tuple[str, ...] = ()


def load_jar_to_source(path: str) -> dict[str, list[str]]:
    """Jar-to-source mapping as {reactor JAR filename: [corpus_root
    subdirectory name, ...]} -- a JAR may be built from more than one source
    project, one row per JAR: {"jar": ..., "sources": [...]}. A row without
    sources maps to an empty list. A row without a jar, or a second row for a
    jar, is an error: the map would otherwise silently mean something other
    than what it says."""
    with open(path) as f:
        rows = [json.loads(line) for line in f if line.strip()]
    nameless = [row for row in rows if "jar" not in row]
    if nameless:
        sys.exit(f"jar-to-source map: row without a 'jar' field: {nameless[0]}")
    duplicated = sorted(
        jar for jar, n in Counter(row["jar"] for row in rows).items() if n > 1
    )
    if duplicated:
        sys.exit(f"jar-to-source map: more than one row for: {', '.join(duplicated)}")
    return {row["jar"]: row.get("sources", []) for row in rows}


def _webcontent_roots(
    source_projects: Sequence[pathlib.Path],
) -> tuple[pathlib.Path, ...]:
    """Every WebContent/ subtree with a web.xml, across all of this JAR's
    mapped source projects."""
    return tuple(
        wc
        for project in source_projects
        for wc in sorted(project.rglob("WebContent"))
        if (wc / "WEB-INF" / "web.xml").exists()
    )


def _find_src_roots(source_projects: Sequence[pathlib.Path]) -> list[str]:
    """Every Java source root directory across all of this JAR's mapped
    source projects."""
    return [
        str(p)
        for project in source_projects
        for p in sorted(project.rglob("src"))
        if p.is_dir() and any(p.rglob("*.java"))
    ]


def _classpath(jar: pathlib.Path, extras: list[str], platform_cp: str) -> str:
    return ":".join([str(jar), *extras, *(p for p in platform_cp.split(":") if p)])


def _no_bean_loaded(meta: dict[str, int]) -> bool:
    """True when every bean failed to load, which means the classpath is wrong."""
    bean_count = meta.get("bean_count", 0)
    return bean_count > 0 and meta.get("bean_load_failures", 0) >= bean_count


def _bean_registry_argv(
    jbt_python: str,
    web_xml: pathlib.Path,
    beans_path: pathlib.Path,
    src_roots: list[str],
) -> list[str]:
    binary = str(pathlib.Path(jbt_python) / ".venv" / "bin" / "bean-registry")
    base = [binary, "--web-xml", str(web_xml), "--output", str(beans_path)]
    return base + (["--source-roots", ",".join(src_roots)] if src_roots else [])


def _el_precompute_argv(
    cp: str,
    beans_path: pathlib.Path,
    webcontent: pathlib.Path,
    extensions: str,
    output: pathlib.Path,
) -> list[str]:
    return [
        str(pathlib.Path(jbt_home()) / "scripts" / "bytecode.sh"),
        cp,
        "el-precompute",
        "--app-classpath",
        cp,
        "--bean-registry",
        str(beans_path),
        "--jsps",
        str(webcontent),
        "--extensions",
        extensions,
        "--output",
        str(output),
    ]


def _mapped_projects(
    jar_name: str, corpus_root: pathlib.Path, jar_to_source: dict[str, list[str]]
) -> tuple[list[pathlib.Path], tuple[str, ...]]:
    """The mapped source directories that exist, and a warning for each way the
    map fails to give this JAR a source."""
    if jar_name not in jar_to_source:
        return [], (f"{jar_name} is not in the jar-to-source map",)
    names = jar_to_source[jar_name]
    if not names:
        return [], (f"{jar_name} has no sources in the jar-to-source map",)
    missing = tuple(
        f"{jar_name}: mapped source '{name}' does not exist under {corpus_root}"
        for name in names
        if not (corpus_root / name).is_dir()
    )
    return [corpus_root / n for n in names if (corpus_root / n).is_dir()], missing


def _multiple_web_warning(jar_name: str, roots: tuple[pathlib.Path, ...]) -> str:
    return (
        f"{jar_name} has {len(roots)} web apps ({', '.join(map(str, roots))}); "
        "map it to sources holding exactly one"
    )


def _run_pipeline(
    jar: pathlib.Path,
    projects: list[pathlib.Path],
    webcontent: pathlib.Path,
    out_file: pathlib.Path,
    extra_cp: dict[str, list[str]],
    jbt_python: str,
    platform_cp: str,
    extensions: str,
) -> Status:
    cp = _classpath(jar, extra_cp.get(jar.name, []), platform_cp)

    with tempfile.TemporaryDirectory() as tmp:
        beans_path = pathlib.Path(tmp) / "beans.json"
        registry = subprocess.run(
            _bean_registry_argv(
                jbt_python,
                webcontent / "WEB-INF" / "web.xml",
                beans_path,
                _find_src_roots(projects),
            ),
            capture_output=True,
            timeout=BEAN_REGISTRY_TIMEOUT_S,
        )
        if registry.returncode == _BEAN_REGISTRY_NOTHING_TO_REGISTER:
            return Status.NO_BEANS
        if registry.returncode != 0:
            return Status.FAIL_BEANS

        out_file.parent.mkdir(parents=True, exist_ok=True)
        # A file at out_file must mean a usable map, because the next run skips it.
        partial = out_file.with_name(out_file.name + PARTIAL_SUFFIX)
        try:
            el = subprocess.run(
                _el_precompute_argv(cp, beans_path, webcontent, extensions, partial),
                capture_output=True,
                timeout=EL_TIMEOUT_S,
                env={
                    **os.environ,
                    "JBT_HOME": jbt_home(),
                    "BYTECODE_JAVA_OPTS": _EL_JAVA_OPTS,
                },
            )
            if el.returncode != 0:
                return Status.FAIL_EL
            try:
                meta = json.loads(partial.read_text(encoding="utf-8")).get(
                    "metadata", {}
                )
            except (OSError, ValueError):
                return Status.FAIL_EL
            if _no_bean_loaded(meta):
                return Status.FAIL_CP
            partial.replace(out_file)
            return Status.OK
        finally:
            partial.unlink(missing_ok=True)


def _status_of(
    jar: pathlib.Path,
    corpus_root: pathlib.Path,
    out_dir: pathlib.Path,
    extra_cp: dict[str, list[str]],
    jar_to_source: dict[str, list[str]],
    jbt_python: str,
    platform_cp: str,
    extensions: str,
    force: bool,
) -> tuple[Status, tuple[str, ...]]:
    out_file = out_dir / f"{jar.stem}.json"
    if force:
        out_file.unlink(missing_ok=True)
    if out_file.exists():
        return Status.SKIP, ()
    projects, warnings = _mapped_projects(jar.name, corpus_root, jar_to_source)
    if jar.name not in jar_to_source:
        return Status.NOT_IN_MAP, warnings
    if not projects:
        return Status.NO_SOURCE, warnings
    roots = _webcontent_roots(projects)
    match roots:
        case ():
            return Status.NO_WEB, warnings
        case (webcontent,):
            pass
        case _:
            return Status.MULTIPLE_WEB, (
                *warnings,
                _multiple_web_warning(jar.name, roots),
            )
    try:
        status = _run_pipeline(
            jar,
            projects,
            webcontent,
            out_file,
            extra_cp,
            jbt_python,
            platform_cp,
            extensions,
        )
    except subprocess.TimeoutExpired:
        status = Status.TIMEOUT
    return status, warnings


def _build_one_app(
    jar: pathlib.Path,
    corpus_root: pathlib.Path,
    out_dir: pathlib.Path,
    extra_cp: dict[str, list[str]],
    jar_to_source: dict[str, list[str]],
    jbt_python: str,
    platform_cp: str = "",
    extensions: str = DEFAULT_EXTENSIONS,
    force: bool = False,
) -> AppResult:
    started = time.monotonic()
    status, warnings = _status_of(
        jar,
        corpus_root,
        out_dir,
        extra_cp,
        jar_to_source,
        jbt_python,
        platform_cp,
        extensions,
        force,
    )
    return AppResult(status, time.monotonic() - started, warnings)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reactor-dir", required=True, metavar="DIR")
    parser.add_argument("--corpus-root", required=True, metavar="DIR")
    parser.add_argument(
        "--jar-to-source-map",
        required=True,
        metavar="FILE",
        help="JSONL file mapping each reactor JAR to every corpus_root subdirectory "
        'that contributed to it (one row per JAR: {"jar": "<filename>", '
        '"sources": ["<subdirectory name>", ...]}).',
    )
    parser.add_argument("--extra-cp", metavar="FILE", default="")
    parser.add_argument(
        "--extensions",
        metavar="PATTERNS",
        default=DEFAULT_EXTENSIONS,
        help="Comma-separated extension patterns forwarded to el-precompute. "
        "Each value is a regex matched against the whole extension (jspx? covers .jsp and .jspx).",
    )
    parser.add_argument(
        "--platform-cp",
        metavar="JARS",
        default="",
        help="Colon-separated platform JARs (e.g. the application server's JSF API) appended to every app classpath.",
    )
    parser.add_argument(
        "--force",
        action="store_true",
        help="Delete every existing EL map and rebuild it; a failed app is left with no map.",
    )
    parser.add_argument("--workers", type=int, default=WORKERS)
    parser.add_argument(
        "--out-dir",
        required=True,
        metavar="DIR",
        help="Directory to write one JSON EL map per web app into.",
    )
    args = parser.parse_args()
    logging.basicConfig(
        level=logging.INFO, format="%(message)s", stream=sys.stdout, force=True
    )

    out_dir = pathlib.Path(args.out_dir)
    extra_cp = load_extra_cp(args.extra_cp) if args.extra_cp else {}
    jar_to_source = load_jar_to_source(args.jar_to_source_map)
    jbt_python = str(pathlib.Path(jbt_home()) / "python")
    jars = sorted(pathlib.Path(args.reactor_dir).glob("*.jar"))
    logger.info(
        "el-precompute-corpus: %d jar(s), %d worker(s)", len(jars), args.workers
    )

    counts: Counter[Status] = Counter()
    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(
                _build_one_app,
                jar,
                pathlib.Path(args.corpus_root),
                out_dir,
                extra_cp,
                jar_to_source,
                jbt_python,
                args.platform_cp,
                args.extensions,
                args.force,
            ): jar
            for jar in jars
        }
        for future in as_completed(futures):
            result = future.result()
            counts[result.status] += 1
            if result.status.is_reported:
                logger.info(
                    "  %s %s (%.1fs)",
                    result.status.value,
                    futures[future].name[:50],
                    result.seconds,
                )
            for warning in result.warnings:
                logger.warning("WARNING %s", warning)

    logger.info("Done: %s", {s.value: n for s, n in counts.items()})
    if any(status.fails_the_run for status in counts):
        sys.exit(1)


if __name__ == "__main__":
    main()
