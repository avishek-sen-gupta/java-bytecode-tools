"""Render a trace outline as a self-contained, collapsible HTML page.

The Markdown outline is a flat tree: reading past a subtree means scrolling past
every line in it, and a real trace renders about two thousand lines. Here every
frame is a nested ``<details>``, closed by default, so a reader opens only the
path that matters and each frame advertises how many events lie below it — which
is how the expensive branch of a run is found without reading the cheap ones.

The page loads nothing: no script tag, no stylesheet link, no font. It therefore
opens from a filesystem path, with no server and no network.
"""

from __future__ import annotations

import html
from dataclasses import dataclass
from pathlib import Path

from org.mojo.tools.trace_md import (
    DEFAULT_MAX_SQL_CHARS,
    ELLIPSIS,
    Branch,
    CodeBlock,
    Frame,
    Outline,
    OutlineItem,
    Query,
    QueryGroup,
    Repeat,
    Throw,
    ThreadGroup,
    clip,
    one_line,
    simple_name,
    source_line,
)

HTML_ELLIPSIS = "&hellip;"

POLARITY_NOTE = (
    "At an <code>IFEQ</code> the jump is taken when the source condition was "
    "false, so <code>taken=True</code> usually means the guarded block was "
    "skipped."
)

OPEN_TO_DEPTH = 1
"""How many levels start expanded.

Zero would make the whole report one closed line, so every read begins with a
click. Deeper than one defeats the format: collapsing is what makes a
two-thousand-line tree readable.
"""

_STYLE = """
:root { color-scheme: light dark; }
body {
  font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
  font-size: 13px;
  line-height: 1.5;
  margin: 1.5rem auto;
  max-width: 100ch;
  padding: 0 1rem;
}
h1 { font-size: 1.2rem; margin-bottom: 0.2rem; }
p.meta, p.note { color: #718096; margin: 0.2rem 0 0.8rem; }
details { margin-left: 1.1rem; }
summary { cursor: pointer; }
div.leaf { margin-left: 1.1rem; }
div.banner {
  /* Pulled back by INDENT_REM per enclosing frame; see _entry_banner. */
  border-bottom: 3px solid #2c7a7b;
  border-top: 3px solid #2c7a7b;
  color: #2c7a7b;
  font-weight: 700;
  letter-spacing: 0.08em;
  margin-left: 0;
  margin-top: 1.4rem;
  padding: 0.3rem 0;
}
span.kind {
  border-radius: 999px;
  color: #fff;
  display: inline-block;
  font-size: 0.85em;
  font-weight: 600;
  letter-spacing: 0.04em;
  padding: 0 0.55em;
  text-align: center;
}
span.weight { color: #718096; }
span.src { color: #718096; font-style: italic; }
pre {
  background: rgba(127, 127, 127, 0.12);
  margin: 0.3rem 0 0.3rem 1.1rem;
  overflow-x: auto;
  padding: 0.5rem;
  white-space: pre-wrap;
  word-break: break-all;
}
.frame > summary > span.kind { background: #2b6cb0; }
.entry > summary > span.kind { background: #2c7a7b; }
.repeat > summary > span.kind { background: #b7791f; }
.sql > summary > span.kind { background: #2f855a; }
.sqlgroup > summary > span.kind { background: #2f855a; }
.code span.kind { background: #718096; }
.if span.kind { background: #805ad5; }
.throw span.kind { background: #c53030; }
"""


@dataclass(frozen=True)
class _Style:
    """How the outline body is printed, as opposed to what it contains."""

    source_root: Path = Path()
    max_sql_chars: int = DEFAULT_MAX_SQL_CHARS


def _escape(text: str) -> str:
    return html.escape(text, quote=False)


def _kind(name: str, css_class: str = "") -> str:
    classes = f"kind {css_class}".strip()
    return f'<span class="{classes}">{name}</span>'


def _open_attribute(depth: int) -> str:
    return " open" if depth < OPEN_TO_DEPTH else ""


def _weight_of(item: OutlineItem) -> int:
    """How many trace events ran at or below ``item``.

    A collapsed loop keeps one copy of its body, so its weight is the body's
    weight times the iteration count — otherwise a thousand-iteration loop would
    look as cheap as a single call.
    """
    match item:
        case CodeBlock():
            return item.event_count
        case Frame():
            return sum(map(_weight_of, item.items))
        case Repeat():
            return item.count * sum(map(_weight_of, item.items))
        case ThreadGroup():
            return sum(map(_weight_of, item.items))
        case _:
            return 1


def _leads_to_entry(item: OutlineItem) -> bool:
    """Whether ``item`` starts a program or contains something that does.

    A frame that starts a program is what a reader opened the report for, so it
    is expanded wherever it sits. Expanding it is worth nothing while an ancestor
    stays closed — a closed ``<details>`` hides its whole subtree — so every
    frame on the path down to it opens as well.
    """
    match item:
        case Frame():
            return item.program_entry or any(map(_leads_to_entry, item.items))
        case Repeat():
            return any(map(_leads_to_entry, item.items))
        case ThreadGroup():
            return any(map(_leads_to_entry, item.items))
        case _:
            return False


INDENT_REM = 1.1
"""How far each nested ``<details>`` indents its contents, in rem.

Kept beside the stylesheet rule it mirrors: a banner cancels this much per
enclosing frame to reach the page edge.
"""


def _pull_back(depth: int) -> str:
    """The negative margin that returns a nested banner to the page edge.

    Every enclosing frame indents its contents, so a banner drawn three frames
    deep starts three indents in and stops being a division of the page.
    Cancelling its own margin is not enough — the ancestors' has to come off too.
    """
    if depth < 1:
        return ""
    return f' style="margin-left: -{depth * INDENT_REM:g}rem"'


def _entry_banner(frame: Frame, depth: int) -> list[str]:
    """The rule above a frame that starts a program.

    Full width, because a boundary drawn at whatever depth it happens to occur at
    is one more line among thousands — which is what a relabelled lozenge already
    was.
    """
    if not frame.program_entry:
        return []
    label = f"{simple_name(frame.cls)}.{frame.method}"
    return [
        f'<div class="banner"{_pull_back(depth)}>PROGRAM ENTRY &mdash; '
        f"{_escape(label)} {_events(_weight_of(frame))}</div>"
    ]


def _events(count: int) -> str:
    unit = "event" if count == 1 else "events"
    return f'<span class="weight">{count} {unit}</span>'


def _queries(count: int) -> str:
    unit = "query" if count == 1 else "queries"
    return f'<span class="weight">{count} {unit}</span>'


def _span_of(item: CodeBlock) -> str:
    if item.start_line == item.end_line:
        return f"{item.start_line}"
    return f"{item.start_line}-{item.end_line}"


def _render_items(outline: Outline, style: _Style, depth: int) -> list[str]:
    return [line for item in outline for line in _render_item(item, style, depth)]


def _render_item(item: OutlineItem, style: _Style, depth: int) -> list[str]:
    match item:
        case ThreadGroup():
            return [
                '<details class="thread" open>',
                f'<summary>{_kind("THREAD")} {_escape(item.name)} ({item.tid})</summary>',
                *_render_items(item.items, style, depth),
                "</details>",
            ]
        case CodeBlock():
            where = f"{simple_name(item.cls)}.{item.method}:{_span_of(item)}"
            label = f'{_kind("CODE")} {_escape(where)} {_events(item.event_count)}'
            # Only a block that ran SQL is worth opening; the rest stay flat so
            # the page does not fill with disclosure arrows that reveal nothing.
            if not item.queries:
                return [f'<div class="leaf code">{label}</div>']
            return [
                '<details class="code">',
                f"<summary>{label} {_queries(len(item.queries))}</summary>",
                *_render_items(item.queries, style, depth + 1),
                "</details>",
            ]
        case QueryGroup():
            return [
                f'<details class="sqlgroup"{_open_attribute(depth)}>',
                f'<summary>{_kind("SQL BEFORE ANY TRACED CODE")} '
                f"{_queries(len(item.queries))}</summary>",
                *_render_items(item.queries, style, depth + 1),
                "</details>",
            ]
        case Branch():
            where = f"{simple_name(item.cls)}.{item.method}:{item.line}"
            source = source_line(style.source_root, item.cls, item.line)
            annotation = (
                f' <span class="src">// {_escape(source)}</span>' if source else ""
            )
            return [
                f'<div class="leaf if">{_kind("IF")} {_escape(where)} '
                f"{_escape(item.operator)} taken={item.taken}{annotation}</div>"
            ]
        case Throw():
            where = f"{simple_name(item.cls)}.{item.method}:{item.line}"
            return [f'<div class="leaf throw">{_kind("THROW")} {_escape(where)}</div>']
        case Query():
            statement = one_line(item.sql)
            clipped = clip(statement, style.max_sql_chars)
            shown = _escape(clipped.removesuffix(ELLIPSIS)) + (
                HTML_ELLIPSIS if clipped.endswith(ELLIPSIS) else ""
            )
            return [
                '<details class="sql">',
                f'<summary>{_kind("SQL")} {shown}</summary>',
                f"<pre>{_escape(statement)}</pre>",
                "</details>",
            ]
        case Frame():
            label = f"{simple_name(item.cls)}.{item.method}"
            entry = item.program_entry
            css_class = "frame entry" if entry else "frame"
            opened = " open" if _leads_to_entry(item) else _open_attribute(depth)
            return [
                *_entry_banner(item, depth),
                f'<details class="{css_class}"{opened}>',
                f'<summary>{_kind("PROGRAM" if entry else "CALL")} {_escape(label)} '
                f"{_events(_weight_of(item))}</summary>",
                *_render_items(item.items, style, depth + 1),
                "</details>",
            ]
        case Repeat():
            opened = " open" if _leads_to_entry(item) else _open_attribute(depth)
            return [
                f'<details class="repeat"{opened}>',
                f'<summary>{_kind("REPEAT")} &times;{item.count} '
                f"{_events(_weight_of(item))}</summary>",
                *_render_items(item.items, style, depth + 1),
                "</details>",
            ]


def render_html(
    input_file: Path,
    outline: Outline,
    events_read: int,
    events_kept: int,
    source_root: Path = Path(),
    max_sql_chars: int = DEFAULT_MAX_SQL_CHARS,
) -> str:
    """Render the outline as one collapsible HTML document.

    ``max_sql_chars`` shortens the statement shown on a query's summary line
    only; clicking it always reveals the whole statement.
    """
    style = _Style(source_root=source_root, max_sql_chars=max_sql_chars)
    body = _render_items(outline, style, 0) or ["<p>No events survived selection.</p>"]

    return "\n".join(
        [
            "<!DOCTYPE html>",
            '<html lang="en">',
            "<head>",
            '<meta charset="utf-8">',
            '<meta name="viewport" content="width=device-width, initial-scale=1">',
            "<title>Trace outline</title>",
            f"<style>{_STYLE}</style>",
            "</head>",
            "<body>",
            "<h1>Trace outline</h1>",
            f'<p class="meta">{_escape(str(input_file))}<br>'
            f"Events read: {events_read} &middot; Events kept: {events_kept}</p>",
            f'<p class="note">{POLARITY_NOTE}</p>',
            '<div class="tree">',
            *body,
            "</div>",
            "</body>",
            "</html>",
            "",
        ]
    )
