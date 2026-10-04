"""Batch el-precompute runner — one EL map per web app in the reactor.

Mirrors buildcg_corpus: iterates reactor JARs, derives the source
project path, and runs bean-registry + el-precompute for each web app.

Usage:
    el-precompute-corpus \\
        --reactor-dir build/jars \\
        --corpus-root /path/to/corpus \\
        --extra-cp extra-cp.jsonl \\
        --platform-cp /path/to/servlet-api.jar:/path/to/jsf-api.jar \\
        --out-dir output/el-maps

Reactor JARs are named <project>-<hash>_masked--<module>-1.0.jar, and the source
project is the corpus directory named <project>@<hash>_masked.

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
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

from org.mojo.tools.j2ee.buildcg_corpus import (
    _jbt_home,
    _load_extra_cp,
)

PARTIAL_SUFFIX = ".partial"
WORKERS = 4

# strip the --<module>-1.0 suffix
_MODULE_SUFFIX_RE = re.compile(r"--[^-].+-1\.0$")
# turn the trailing -<hash>_masked into @<hash>_masked
_HASH_RE = re.compile(r"-([a-f0-9]{11,}_masked)$")


def _source_slug(jar: pathlib.Path) -> str:
    """Source project directory name for a reactor JAR filename.

    'project-abc123def456_masked--module-1.0.jar' -> 'project@abc123def456_masked'
    """
    stem = _MODULE_SUFFIX_RE.sub("", jar.stem)
    return _HASH_RE.sub(r"@\1", stem)


def _find_webcontent(source_project: pathlib.Path) -> pathlib.Path | None:
    """Return the first WebContent/ subtree that contains WEB-INF/web.xml."""
    for wc in sorted(source_project.rglob("WebContent")):
        if (wc / "WEB-INF" / "web.xml").exists():
            return wc
    return None


def _find_src_roots(source_project: pathlib.Path) -> list[str]:
    """Return all Java source root directories under the source project."""
    return [
        str(p)
        for p in sorted(source_project.rglob("src"))
        if p.is_dir() and any(p.rglob("*.java"))
    ]


def _build_one_app(
    jar: pathlib.Path,
    corpus_root: pathlib.Path,
    out_dir: pathlib.Path,
    extra_cp: dict[str, list[str]],
    jbt_python: str,
    platform_cp: str = "",
    extensions: str = "jsp,jspf,xhtml",
) -> tuple[str, float]:
    slug = _source_slug(jar)
    out_file = out_dir / f"{slug}.json"
    partial = out_file.with_name(out_file.name + PARTIAL_SUFFIX)

    if out_file.exists():
        return "SKIP", 0.0

    # Locate source project
    source_project = next(corpus_root.glob(slug + "*"), None)
    if source_project is None:
        return "NO_SOURCE", 0.0

    webcontent = _find_webcontent(source_project)
    if webcontent is None:
        return "NO_WEB", 0.0

    web_xml = webcontent / "WEB-INF" / "web.xml"

    # Build classpath
    extras = extra_cp.get(jar.name, [])
    cp_parts = [str(jar)] + extras
    if platform_cp:
        cp_parts += [p for p in platform_cp.split(":") if p]
    cp = ":".join(cp_parts)

    jbt_venv = str(pathlib.Path(jbt_python) / ".venv" / "bin")
    bean_registry_bin = str(pathlib.Path(jbt_venv) / "bean-registry")
    bytecode_sh = str(pathlib.Path(_jbt_home()) / "scripts" / "bytecode.sh")

    started = time.monotonic()
    beans_path = None
    try:
        with tempfile.NamedTemporaryFile(suffix=".json", delete=False, mode="w") as f:
            beans_path = f.name

        # Step 1: bean-registry — try faces-config first, fall back to source annotation scan
        src_roots = _find_src_roots(source_project)
        bean_cmd = [
            bean_registry_bin,
            "--web-xml",
            str(web_xml),
            "--output",
            beans_path,
        ]
        if src_roots:
            bean_cmd += ["--source-roots", ",".join(src_roots)]
        result = subprocess.run(bean_cmd, capture_output=True, timeout=60)
        if result.returncode == 3:  # nothing to register at all — skip
            return "NO_BEANS", time.monotonic() - started
        if result.returncode != 0:
            return "FAIL_BEANS", time.monotonic() - started

        # Step 2: el-precompute
        out_dir.mkdir(parents=True, exist_ok=True)
        result = subprocess.run(
            [
                bytecode_sh,
                cp,
                "el-precompute",
                "--app-classpath",
                cp,
                "--bean-registry",
                beans_path,
                "--jsps",
                str(webcontent),
                "--extensions",
                extensions,
                "--output",
                str(partial),
            ],
            capture_output=True,
            timeout=120,
            env={
                **os.environ,
                "JBT_HOME": _jbt_home(),
                "BYTECODE_JAVA_OPTS": "-Xss4m -Xmx4g -Dlog4jpath=/tmp/el-precompute-logs",
            },
        )
        if result.returncode != 0:
            return "FAIL_EL", time.monotonic() - started

        try:
            meta = json.loads(partial.read_text(encoding="utf-8")).get("metadata", {})
        except (OSError, ValueError):
            return "FAIL_EL", time.monotonic() - started
        bean_count = meta.get("bean_count", 0)
        # every bean failing to load means the --classpath is wrong
        if bean_count > 0 and meta.get("bean_load_failures", 0) >= bean_count:
            return "FAIL_CP", time.monotonic() - started

        partial.replace(out_file)
        return "OK", time.monotonic() - started
    except subprocess.TimeoutExpired:
        return "TIMEOUT", time.monotonic() - started
    finally:
        partial.unlink(missing_ok=True)
        if beans_path is not None:
            pathlib.Path(beans_path).unlink(missing_ok=True)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reactor-dir", required=True, metavar="DIR")
    parser.add_argument("--corpus-root", required=True, metavar="DIR")
    parser.add_argument("--extra-cp", metavar="FILE")
    parser.add_argument(
        "--extensions",
        metavar="PATTERNS",
        default="jsp,jspf,xhtml",
        help="Comma-separated extension patterns forwarded to el-precompute. "
        "Each value is a regex matched against the whole extension (jspx? covers .jsp and .jspx).",
    )
    parser.add_argument(
        "--platform-cp",
        metavar="JARS",
        default="",
        help="Colon-separated platform JARs (e.g. the application server's JSF API) appended to every app classpath.",
    )
    parser.add_argument("--workers", type=int, default=WORKERS)
    parser.add_argument(
        "--out-dir",
        required=True,
        metavar="DIR",
        help="Directory to write one JSON EL map per web app into.",
    )
    args = parser.parse_args()

    out_dir = pathlib.Path(args.out_dir)
    extra_cp = _load_extra_cp(args.extra_cp) if args.extra_cp else {}
    jbt_python = str(pathlib.Path(_jbt_home()) / "python")
    platform_cp: str = args.platform_cp
    extensions: str = args.extensions

    jars = sorted(pathlib.Path(args.reactor_dir).glob("*.jar"))
    print(
        f"el-precompute-corpus: {len(jars)} jar(s), {args.workers} worker(s)",
        flush=True,
    )

    counts: dict[str, int] = {}
    corpus_root = pathlib.Path(args.corpus_root)

    with ProcessPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(
                _build_one_app,
                jar,
                corpus_root,
                out_dir,
                extra_cp,
                jbt_python,
                platform_cp,
                extensions,
            ): jar
            for jar in jars
        }
        for future in as_completed(futures):
            jar = futures[future]
            status, secs = future.result()
            counts[status] = counts.get(status, 0) + 1
            if status not in ("SKIP", "NO_WEB", "NO_SOURCE", "NO_BEANS"):
                print(f"  {status} {jar.name[:50]} ({secs:.1f}s)", flush=True)

    print("Done:", counts, flush=True)
    if (
        counts.get("FAIL_BEANS")
        or counts.get("FAIL_EL")
        or counts.get("TIMEOUT")
        or counts.get("FAIL_CP")
    ):
        sys.exit(1)


if __name__ == "__main__":
    main()
