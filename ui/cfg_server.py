"""FastAPI server for interactive CFG navigation.

Entry point:
    cd ui && uv run python -m cfg_server --source-root /path/to/src [--jar lib.jar] [--port 8080]

API:
    GET /cfg?class=com.example.Foo&method=bar
        Returns an HTML page with an inline SVG CFG for the named method.
        Links on statement cells navigate to the CFG of the called method.
"""

import argparse
import html
import json
import subprocess
from itertools import groupby as _groupby
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse

from cfg_dot import build_dot

app = FastAPI()

_REPO_ROOT = Path(__file__).parent.parent
_BYTECODE_CMD = str(_REPO_ROOT / "scripts" / "bytecode.sh")
_config: dict = {"source_root": Path("."), "jars": [], "callgraph_index": {}}
_TRACE_KEY = "trace"


def configure(source_root: Path, jars: list[Path], callgraph_index: dict = {}) -> None:
    _config["source_root"] = source_root
    _config["jars"] = list(jars)
    _config["callgraph_index"] = callgraph_index


def _parse_sig(sig: str) -> tuple[str, str]:
    """'<com.example.Foo: void bar(X, Y)>' → ('com.example.Foo', 'bar')"""
    inner = sig.strip("<>")
    cls, rest = inner.split(": ", 1)
    method_name = rest.split("(")[0].split()[-1]
    return cls, method_name


def _load_callgraph_index(path: Path) -> dict[tuple[str, str, int], list[tuple[str, str]]]:
    """Build (caller_class, caller_method, line) → [(callee_class, callee_method)] index."""
    callsites = json.loads(path.read_text()).get("callsites", {})
    pairs = sorted(
        [
            ((caller_cls, caller_method, line), _parse_sig(callee_sig))
            for caller_sig, callee_lines in callsites.items()
            for callee_sig, line in callee_lines.items()
            for caller_cls, caller_method in (_parse_sig(caller_sig),)
        ],
        key=lambda p: p[0],
    )
    return {
        key: [callee for _, callee in group]
        for key, group in _groupby(pairs, key=lambda p: p[0])
    }


def _cg_by_line(callgraph_index: dict, cls: str, method: str) -> dict[int, list[tuple[str, str]]]:
    """Extract call graph entries for a specific class+method, keyed by line."""
    return {
        line: candidates
        for (c, m, line), candidates in callgraph_index.items()
        if c == cls and m == method
    }


def _find_source_file(source_root: Path, cls: str) -> Path:
    suffix = cls.replace(".", "/") + ".java"
    matches = [p for p in source_root.rglob("*.java") if p.as_posix().endswith(suffix)]
    if not matches:
        raise FileNotFoundError(f"Source not found for class: {cls}")
    return matches[0]


def _run_java_src_cfg(source_file: Path, cls: str, method: str) -> dict:
    try:
        result = subprocess.run(
            ["java-src-cfg", "--source-file", str(source_file), "--class", cls, "--method", method],
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        raise RuntimeError("java-src-cfg not found — is bytecode-tools installed in this venv?")
    if result.returncode != 0:
        raise RuntimeError(f"java-src-cfg failed for {cls}.{method}")
    return json.loads(result.stdout)


def _run_symbol_types(source_root: Path, cls: str, jars: list[Path]) -> dict:
    jar_args = [arg for jar in jars for arg in ("--jar", str(jar))]
    try:
        result = subprocess.run(
            [_BYTECODE_CMD, "symbol-types", "--source-root", str(source_root), "--class", cls] + jar_args,
            capture_output=True,
            text=True,
        )
    except FileNotFoundError:
        return {"class": cls, "methods": []}
    if result.returncode != 0:
        return {"class": cls, "methods": []}
    return json.loads(result.stdout)


def _extract_calls(symbols: dict, method: str) -> list[dict]:
    return next(
        (m.get("calls", []) for m in symbols.get("methods", []) if m.get("method", "") == method),
        [],
    )


def _render_svg(dot_src: str) -> str:
    result = subprocess.run(
        ["dot", "-Tsvg"],
        input=dot_src.encode(),
        capture_output=True,
    )
    if result.returncode != 0:
        raise RuntimeError(f"dot failed: {result.stderr.decode()}")
    return result.stdout.decode()


def _find_concrete_implementations(
    callgraph_index: dict, method: str
) -> list[tuple[str, str]]:
    """Find classes that implement the given method name.

    Searches both caller keys (classes whose method body is indexed — the
    concrete implementations) and callee entries (dispatch targets recorded
    by the call graph).  Caller keys are the primary source: a class appears
    as a caller key only when its method body was analysed, so these are
    always concrete implementations.
    """
    seen: set[tuple[str, str]] = set()
    results: list[tuple[str, str]] = []

    def _add(cls: str, meth: str) -> None:
        if (cls, meth) not in seen:
            seen.add((cls, meth))
            results.append((cls, meth))

    # Caller keys: (cls, meth, line) — meth == method means this class implements it
    for caller_cls, caller_meth, _line in callgraph_index:
        if caller_meth == method:
            _add(caller_cls, caller_meth)

    # Callee entries: dispatch targets recorded by the CG
    for callees in callgraph_index.values():
        for callee_cls, callee_meth in callees:
            if callee_meth == method:
                _add(callee_cls, callee_meth)

    return results


def _no_cfg_page(
    cls: str, method: str, reason: str, impls: list[tuple[str, str]] = []
) -> str:
    impl_html = ""
    if impls:
        links = "".join(
            f'<li><a href="/cfg?class={c}&amp;method={html.escape(m)}">{c}.{m}()</a></li>'
            for c, m in impls
        )
        impl_html = f"<div class='impls'><b>Known implementations:</b><ul>{links}</ul></div>"
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>{cls}.{method}()</title>
  <style>
    body {{ margin: 0; background: #fff; font-family: monospace; }}
    .header {{ padding: 8px 16px; background: #f5f5f5; border-bottom: 1px solid #ddd; }}
    .msg {{ padding: 16px; color: #888; }}
    .impls {{ padding: 0 16px 16px; }}
    .impls ul {{ margin: 4px 0; padding-left: 20px; }}
    .impls a {{ color: #0066cc; }}
  </style>
</head>
<body>
  <div class="header">{cls}.{method}()</div>
  <div class="msg">{reason}</div>
  {impl_html}
</body>
</html>"""


def _wrap_svg(svg: str, cls: str, method: str) -> str:
    return f"""<!DOCTYPE html>
<html>
<head>
  <meta charset="utf-8">
  <title>{cls}.{method}()</title>
  <style>
    body {{ margin: 0; background: #fff; font-family: monospace; }}
    .header {{ padding: 8px 16px; background: #f5f5f5; border-bottom: 1px solid #ddd; }}
    .cfg {{ padding: 16px; }}
  </style>
</head>
<body>
  <div class="header">{cls}.{method}()</div>
  <div class="cfg">{svg}</div>
</body>
</html>"""


@app.get("/dot")
def dot_endpoint(
    cls: str = Query(..., alias="class"),
    method: str = Query(...),
) -> HTMLResponse:
    """Debug endpoint: returns the raw enriched DOT source and call count as plain text."""
    source_root: Path = _config["source_root"]
    jars: list[Path] = _config["jars"]

    try:
        source_file = _find_source_file(source_root, cls)
    except FileNotFoundError:
        return HTMLResponse(content=_no_cfg_page(cls, method, "Source file not found."))

    try:
        cfg_data = _run_java_src_cfg(source_file, cls, method)
    except RuntimeError:
        return HTMLResponse(content=_no_cfg_page(cls, method, "No CFG available (interface or abstract method)."))

    symbols = _run_symbol_types(source_root, cls, jars)
    calls = _extract_calls(symbols, method)

    trace = cfg_data.get(_TRACE_KEY, cfg_data)
    cg_index = _config.get("callgraph_index", {})
    trace_cls = trace.get("class", "")
    trace_method = trace.get("method", "")
    cg = _cg_by_line(cg_index, trace_cls, trace_method)
    dot_src = build_dot(trace, calls, source_root, cg)

    header = f"// source_file: {source_file}\n// calls found: {len(calls)}\n// HREFs in DOT: {'HREF' in dot_src}\n\n"
    return HTMLResponse(content=header + dot_src, media_type="text/plain")


@app.get("/cfg")
def cfg_endpoint(
    cls: str = Query(..., alias="class"),
    method: str = Query(...),
) -> HTMLResponse:
    source_root: Path = _config["source_root"]
    jars: list[Path] = _config["jars"]

    try:
        source_file = _find_source_file(source_root, cls)
    except FileNotFoundError:
        return HTMLResponse(content=_no_cfg_page(cls, method, "Source file not found."))

    try:
        cfg_data = _run_java_src_cfg(source_file, cls, method)
    except RuntimeError:
        cg_index = _config.get("callgraph_index", {})
        impls = _find_concrete_implementations(cg_index, method)
        return HTMLResponse(content=_no_cfg_page(cls, method, "No CFG available (interface or abstract method).", impls))

    symbols = _run_symbol_types(source_root, cls, jars)
    calls = _extract_calls(symbols, method)

    trace = cfg_data.get(_TRACE_KEY, cfg_data)
    cg_index = _config.get("callgraph_index", {})
    trace_cls = trace.get("class", "")
    trace_method = trace.get("method", "")
    cg = _cg_by_line(cg_index, trace_cls, trace_method)
    dot_src = build_dot(trace, calls, source_root, cg)

    try:
        svg = _render_svg(dot_src)
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))

    html_content = _wrap_svg(svg, cls, method)
    return HTMLResponse(content=html_content)


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive CFG web UI")
    parser.add_argument("--source-root", required=True, type=Path, help="Java source root")
    parser.add_argument("--jar", dest="jars", type=Path, action="append", default=[])
    parser.add_argument("--call-graph", dest="call_graph", type=Path, default=None)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    cg_index = _load_callgraph_index(args.call_graph) if args.call_graph else {}
    configure(args.source_root, args.jars, cg_index)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
