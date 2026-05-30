"""FastAPI server for interactive CFG navigation.

Entry point:
    cd ui && uv run python -m cfg_server --source-root /path/to/src [--jar lib.jar] [--port 8080]

API:
    GET /cfg?class=com.example.Foo&method=bar
        Returns an HTML page with an inline SVG CFG for the named method.
        Links on statement cells navigate to the CFG of the called method.
"""

import argparse
from pathlib import Path

import uvicorn
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import HTMLResponse

from cfg_dot import build_dot, render_svg
from cfg_html import cfg_page, no_cfg_page, overloads_page
from cfg_lookup import (
    cg_by_line,
    extract_calls,
    find_concrete_implementations,
    find_overload_lines,
    find_source_file,
    load_callgraph_index,
    run_java_src_cfg,
    run_symbol_types,
)

app = FastAPI()

_config: dict = {"source_root": Path("."), "jars": [], "callgraph_index": {}}
_TRACE_KEY = "trace"


def configure(source_root: Path, jars: list[Path], callgraph_index: dict = {}) -> None:
    _config["source_root"] = source_root
    _config["jars"] = list(jars)
    _config["callgraph_index"] = callgraph_index


@app.get("/dot")
def dot_endpoint(
    cls: str = Query(..., alias="class"),
    method: str = Query(...),
    line: int = Query(default=0),
) -> HTMLResponse:
    """Debug endpoint: returns the raw enriched DOT source and call count as plain text."""
    source_root: Path = _config["source_root"]
    jars: list[Path] = _config["jars"]

    try:
        source_file = find_source_file(source_root, cls)
    except FileNotFoundError:
        return HTMLResponse(content=no_cfg_page(cls, method, "Source file not found."))

    if line == 0:
        overload_lines = find_overload_lines(source_file, cls, method)
        if len(overload_lines) > 1:
            return HTMLResponse(content=overloads_page(cls, method, overload_lines))

    try:
        cfg_data = run_java_src_cfg(source_file, cls, method, line)
    except RuntimeError:
        return HTMLResponse(content=no_cfg_page(cls, method, "No CFG available (interface or abstract method)."))

    symbols = run_symbol_types(source_root, cls, jars)
    calls = extract_calls(symbols, method)

    trace = cfg_data.get(_TRACE_KEY, cfg_data)
    cg_index = _config.get("callgraph_index", {})
    cg = cg_by_line(cg_index, trace.get("class", ""), trace.get("method", ""))
    dot_src = build_dot(trace, calls, source_root, cg)

    header = f"// source_file: {source_file}\n// calls found: {len(calls)}\n// HREFs in DOT: {'HREF' in dot_src}\n\n"
    return HTMLResponse(content=header + dot_src, media_type="text/plain")


@app.get("/cfg")
def cfg_endpoint(
    cls: str = Query(..., alias="class"),
    method: str = Query(...),
    line: int = Query(default=0),
) -> HTMLResponse:
    source_root: Path = _config["source_root"]
    jars: list[Path] = _config["jars"]

    try:
        source_file = find_source_file(source_root, cls)
    except FileNotFoundError:
        return HTMLResponse(content=no_cfg_page(cls, method, "Source file not found."))

    if line == 0:
        overload_lines = find_overload_lines(source_file, cls, method)
        if len(overload_lines) > 1:
            return HTMLResponse(content=overloads_page(cls, method, overload_lines))

    try:
        cfg_data = run_java_src_cfg(source_file, cls, method, line)
    except RuntimeError:
        cg_index = _config.get("callgraph_index", {})
        impls = find_concrete_implementations(cg_index, method)
        return HTMLResponse(content=no_cfg_page(cls, method, "No CFG available (interface or abstract method).", impls))

    symbols = run_symbol_types(source_root, cls, jars)
    calls = extract_calls(symbols, method)

    trace = cfg_data.get(_TRACE_KEY, cfg_data)
    cg_index = _config.get("callgraph_index", {})
    cg = cg_by_line(cg_index, trace.get("class", ""), trace.get("method", ""))
    dot_src = build_dot(trace, calls, source_root, cg)

    try:
        svg = render_svg(dot_src)
    except RuntimeError as e:
        raise HTTPException(status_code=500, detail=str(e))

    return HTMLResponse(content=cfg_page(svg, cls, method))


def main() -> None:
    parser = argparse.ArgumentParser(description="Interactive CFG web UI")
    parser.add_argument("--source-root", required=True, type=Path, help="Java source root")
    parser.add_argument("--jar", dest="jars", type=Path, action="append", default=[])
    parser.add_argument("--call-graph", dest="call_graph", type=Path, default=None)
    parser.add_argument("--port", type=int, default=8080)
    parser.add_argument("--host", default="127.0.0.1")
    args = parser.parse_args()
    cg_index = load_callgraph_index(args.call_graph) if args.call_graph else {}
    configure(args.source_root, args.jars, cg_index)
    uvicorn.run(app, host=args.host, port=args.port)


if __name__ == "__main__":
    main()
