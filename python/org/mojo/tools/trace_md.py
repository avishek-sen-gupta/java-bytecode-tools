"""Turn a logging-agent NDJSON trace into a readable Markdown outline.

A trace of a real run is far too long to read: a single flow produced 124,325
events. Three reductions, in order, make it tractable:

1. **Select.** Framework classes can be reduced to their SQL alone, or dropped
   outright, and helper methods can be excluded by name. Which classes those
   are is a property of the traced program, so it is a CLI argument rather
   than something this module knows.
2. **Fold.** Every contiguous run of line-execution events inside one method
   becomes a single ``CODE`` block naming the line span it covered. Straight-line
   code carries no decision, so listing it line by line adds length and no
   information.
3. **Collapse.** A loop emits the same structure once per iteration. Runs of
   identical structure become one ``REPEAT xN``, which is what a loop actually
   means. Because the comparison is structural, a repeated *call* collapses
   whole, not merely the lines inside it.

The three are separable, tested separately, and each reports what it removed:
the header carries events read, events kept, and outline lines, so a reduction
that quietly discarded everything is visible rather than silent.
"""

from __future__ import annotations

import argparse
import json
import logging
import re
import sys
from collections import Counter
from dataclasses import dataclass, field, replace
from enum import Enum
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

LOGGER = logging.getLogger(__name__)

NO_ARGS: list[str] = []

DEFAULT_MAX_PERIOD = 16
"""Longest repeating unit the collapser will look for, in outline items.

A ceiling is needed because the search is quadratic in it. Sixteen covers the
loop bodies seen in practice; raising it costs time, lowering it lets longer
loop bodies through uncollapsed.
"""

DEFAULT_MAX_SQL_CHARS = 120
"""How much of a statement the outline body shows before eliding the rest.

A generated query names every column it selects, which runs to several hundred
characters and pushes the ``CODE``/``IF``/``CALL`` structure off the page. The
full statement is never lost: it appears once, entire, in the queries section.
"""

ELLIPSIS = "…"
INDENT = "  "
NO_LINE = 0
"""Line number standing in for "this event has no line" (enter and exit)."""

NO_OUTPUT = Path()
"""Stands for "this output was not asked for".

The bare path is a directory, never a file anyone means to write, so it says
"absent" without a nullable option type.
"""

EXIT_OK = 0
EXIT_NO_INPUT = 1
EXIT_USAGE = 2


class EventType(Enum):
    """The event kinds the logging agent emits."""

    TRACE = "trace"
    BRANCH = "branch"
    SQL = "sql"
    ENTER = "enter"
    EXIT = "exit"
    THROW = "throw"
    THREAD = "thread"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Event:
    """One decoded trace event."""

    event_type: EventType
    cls: str
    method: str
    line: int
    taken: bool
    operator: str
    sql: str
    tid: int
    name: str


@dataclass(frozen=True)
class Query:
    """A SQL statement prepared at a traced call site."""

    cls: str
    method: str
    line: int
    sql: str


@dataclass(frozen=True)
class CodeBlock:
    """A folded run of straight-line execution within one method.

    ``queries`` are the statements the run issued while inside this span. SQL is
    captured at the framework call site, so a query event names the framework
    class, not the program line that asked for it — attaching it to the block it
    interrupted is what restores the connection to the code.
    """

    cls: str
    method: str
    start_line: int
    end_line: int
    event_count: int
    queries: tuple[Query, ...] = ()


@dataclass(frozen=True)
class Branch:
    """A conditional jump, with the decision the run actually made.

    ``taken`` is the *bytecode* sense. At an ``IFEQ`` the jump is taken when the
    source condition was false, so ``taken=True`` generally means the guarded
    block was skipped. The renderer reports the operator alongside so the
    polarity can be read correctly.
    """

    cls: str
    method: str
    line: int
    operator: str
    taken: bool


@dataclass(frozen=True)
class QueryGroup:
    """Queries that ran before any traced code, gathered into one node.

    A run's bootstrap issues its SQL from framework code that never enters a
    traced program, so those queries have no block to attach to. Left loose they
    are dozens of flat lines ahead of the first real structure; grouped they stay
    reachable without burying it.
    """

    queries: tuple[Query, ...]


@dataclass(frozen=True)
class Throw:
    """An exception throw site."""

    cls: str
    method: str
    line: int


@dataclass(frozen=True)
class Frame:
    """One method invocation, holding whatever happened inside it.

    ``program_entry`` records that this call is where a program starts. What
    counts as an entry point is a property of the traced system, not of tracing,
    so it is decided once from a caller-supplied pattern and carried here rather
    than re-derived by every renderer.
    """

    cls: str
    method: str
    items: tuple[OutlineItem, ...] = ()
    program_entry: bool = False


@dataclass(frozen=True)
class Repeat:
    """A run of structurally identical items, collapsed to one occurrence."""

    items: tuple[OutlineItem, ...]
    count: int


@dataclass(frozen=True)
class ThreadGroup:
    """One thread's share of the outline, shown under its own heading when a run used several."""

    tid: int
    name: str
    items: tuple[OutlineItem, ...]


OutlineItem = (
    CodeBlock | Branch | Query | QueryGroup | Throw | Frame | Repeat | ThreadGroup
)
Outline = Sequence[OutlineItem]


_JSON_PREFIX = "[J] "


def simple_name(class_name: str) -> str:
    """A class name without its package, for labels that repeat on every line."""
    return class_name.rsplit(".", 1)[-1]


def _strip_prefix(line: str) -> str:
    stripped = line.strip()
    return (
        stripped[len(_JSON_PREFIX) :] if stripped.startswith(_JSON_PREFIX) else stripped
    )


def _as_int(value: Any) -> int:
    if isinstance(value, bool):
        return NO_LINE
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return NO_LINE


def _as_event_type(value: Any) -> EventType:
    try:
        return EventType(str(value).strip().lower())
    except ValueError:
        return EventType.UNKNOWN


def _tid_of(raw: Mapping[str, Any], event_type: EventType) -> int:
    if event_type == EventType.UNKNOWN:
        return 0
    return int(raw["tid"])


def _to_event(raw: Mapping[str, Any]) -> Event:
    event_type = _as_event_type(raw.get("t", raw.get("type", "")))
    return Event(
        event_type=event_type,
        cls=str(raw.get("cls", raw.get("class", ""))),
        method=str(raw.get("m", raw.get("method", ""))),
        line=_as_int(raw.get("l", raw.get("line", NO_LINE))),
        taken=bool(raw.get("taken", False)),
        operator=str(raw.get("op", "")),
        sql=str(raw.get("sql", "")),
        tid=_tid_of(raw, event_type),
        name=str(raw.get("name", "")),
    )


def _decode(line: str) -> Mapping[str, Any]:
    """Decode one line, returning an empty mapping for anything that is not an event.

    A Maven log interleaves build output with agent output on the same stream,
    so non-JSON lines are the norm rather than a corruption.
    """
    payload = _strip_prefix(line)
    if not payload.startswith("{"):
        return {}
    try:
        decoded = json.loads(payload)
    except json.JSONDecodeError:
        return {}
    return decoded if isinstance(decoded, dict) else {}


def read_events(path: Path) -> tuple[Event, ...]:
    """Read every event from an NDJSON trace, skipping lines that are not events."""
    if not path.exists():
        raise FileNotFoundError(f"Input NDJSON file not found: {path}")

    text = path.read_text(encoding="utf-8", errors="ignore")
    decoded = (_decode(line) for line in text.splitlines())
    return tuple(_to_event(raw) for raw in decoded if raw)


def _matches_any(patterns: Sequence[re.Pattern[str]], value: str) -> bool:
    return any(pattern.fullmatch(value) for pattern in patterns)


def _compile(patterns: Sequence[str]) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern) for pattern in patterns)


def select_events(
    events: Iterable[Event],
    sql_only_classes: Sequence[str] = (),
    excluded_classes: Sequence[str] = (),
    excluded_methods: Sequence[str] = (),
) -> tuple[Event, ...]:
    """Keep the events worth reading.

    A class named by ``sql_only_classes`` keeps its SQL and loses everything
    else — the framework layer that issues the queries is noise in every other
    respect, but it is also the only place the queries appear, because SQL is
    captured at the call site. Anything matching ``excluded_classes`` or
    ``excluded_methods`` is dropped whole. Empty sequences mean no restriction
    of that kind, so the default keeps everything.
    """
    sql_only = _compile(sql_only_classes)
    dropped_classes = _compile(excluded_classes)
    dropped_methods = _compile(excluded_methods)

    def keep(event: Event) -> bool:
        if _matches_any(dropped_classes, event.cls):
            return False
        if _matches_any(dropped_methods, event.method):
            return False
        if _matches_any(sql_only, event.cls):
            return event.event_type == EventType.SQL
        return True

    return tuple(event for event in events if keep(event))


@dataclass
class _MutableFrame:
    """A frame under construction. Mutable, and confined to tree building."""

    cls: str
    method: str
    items: list[Any] = field(default_factory=list)


def _to_leaf(event: Event) -> OutlineItem:
    if event.event_type == EventType.BRANCH:
        return Branch(
            cls=event.cls,
            method=event.method,
            line=event.line,
            operator=event.operator,
            taken=event.taken,
        )
    if event.event_type == EventType.SQL:
        return Query(cls=event.cls, method=event.method, line=event.line, sql=event.sql)
    if event.event_type == EventType.THROW:
        return Throw(cls=event.cls, method=event.method, line=event.line)
    return CodeBlock(
        cls=event.cls,
        method=event.method,
        start_line=event.line,
        end_line=event.line,
        event_count=1,
    )


def _freeze(frame: _MutableFrame) -> Frame:
    return Frame(
        cls=frame.cls,
        method=frame.method,
        items=tuple(
            _freeze(item) if isinstance(item, _MutableFrame) else item
            for item in frame.items
        ),
    )


def build_outline(events: Iterable[Event]) -> tuple[OutlineItem, ...]:
    """Rebuild the call tree from the ``enter`` and ``exit`` events.

    Depth is recovered from the event stream rather than the ``depth`` field so
    that a trace whose frames were filtered still nests consistently. A trace
    that ends mid-call leaves frames open — that is the normal shape of a run
    stopped at a screen — so open frames are kept rather than discarded. An
    ``exit`` with nothing to close is ignored, which is what a trace starting
    mid-flight looks like.
    """
    root = _MutableFrame(cls="", method="")
    stack: list[_MutableFrame] = [root]

    for event in events:
        if event.event_type == EventType.ENTER:
            child = _MutableFrame(cls=event.cls, method=event.method)
            stack[-1].items.append(child)
            stack.append(child)
            continue
        if event.event_type == EventType.EXIT:
            if len(stack) > 1:
                stack.pop()
            continue
        stack[-1].items.append(_to_leaf(event))

    return _freeze(root).items


def build_thread_outlines(events: Sequence[Event]) -> tuple[ThreadGroup, ...]:
    """One call tree per thread, in the order threads first emitted an event.

    Frames nest only within a thread, so a single stack across threads would hang one thread's
    calls inside another's.
    """
    names = {e.tid: e.name for e in events if e.event_type == EventType.THREAD}
    activity = tuple(e for e in events if e.event_type != EventType.THREAD)
    tids = tuple(dict.fromkeys(e.tid for e in activity))
    return tuple(
        ThreadGroup(
            tid=tid,
            name=names.get(tid, ""),
            items=build_outline(e for e in activity if e.tid == tid),
        )
        for tid in tids
    )


def thread_view(groups: Sequence[ThreadGroup]) -> tuple[OutlineItem, ...]:
    """The outline to render: a single thread's tree bare, several threads each under a heading."""
    if len(groups) == 1:
        return groups[0].items
    return tuple(groups)


def _merge(blocks: Sequence[CodeBlock]) -> CodeBlock:
    lines = [line for block in blocks for line in (block.start_line, block.end_line)]
    return CodeBlock(
        cls=blocks[0].cls,
        method=blocks[0].method,
        queries=tuple(query for block in blocks for query in block.queries),
        # Low-to-high, not first-to-last: a loop body runs backwards through its
        # lines, and a span reading 3516-3515 is a puzzle rather than a fact.
        start_line=min(lines),
        end_line=max(lines),
        event_count=sum(block.event_count for block in blocks),
    )


def _same_method(left: CodeBlock, right: CodeBlock) -> bool:
    return (left.cls, left.method) == (right.cls, right.method)


def _with_query(block: CodeBlock, query: Query) -> CodeBlock:
    return replace(block, queries=block.queries + (query,))


def _fold_items(items: Outline) -> tuple[OutlineItem, ...]:
    folded: list[OutlineItem] = []
    run: list[CodeBlock] = []

    def flush() -> None:
        if run:
            folded.append(_merge(run))
            run.clear()

    for item in items:
        if isinstance(item, CodeBlock):
            if run and not _same_method(run[-1], item):
                flush()
            run.append(item)
            continue
        # A query does not end the run: the code either side of it is one
        # continuous stretch, and the statement belongs to that stretch. With no
        # run open the query has no code to attach to and stays a sibling.
        if isinstance(item, Query) and run:
            run[-1] = _with_query(run[-1], item)
            continue
        flush()
        folded.append(item)

    flush()
    return tuple(folded)


def fold_straight_line(outline: Outline) -> tuple[OutlineItem, ...]:
    """Merge each contiguous run of line events into one ``CodeBlock``.

    A run stops at a branch, a call, or a change of method, so the span a block
    reports is always inside a single method and free of decisions. A query does
    not stop it: the statement is absorbed into the block that issued it, which
    is the only record of which code ran the SQL.
    """
    descended = tuple(
        (
            replace(item, items=fold_straight_line(item.items))
            if isinstance(item, Frame)
            else item
        )
        for item in outline
    )
    return _fold_items(descended)


GROUP_THRESHOLD = 2
"""Shortest run of loose queries worth gathering.

One stray query reads better as itself than as a node to open.
"""


def _grouped(run: Sequence[Query]) -> Iterable[OutlineItem]:
    if len(run) < GROUP_THRESHOLD:
        return run
    return (QueryGroup(queries=tuple(run)),)


def group_loose_queries(outline: Outline) -> tuple[OutlineItem, ...]:
    """Gather runs of top-level queries into ``QueryGroup`` nodes.

    Only the top level: a query still loose inside a frame sits among that
    frame's code and reads fine there. The ones worth gathering are the bootstrap
    queries ahead of the first traced call, which have no code above them at all.
    """
    run: list[Query] = []
    grouped: list[OutlineItem] = []

    for item in outline:
        if isinstance(item, Query):
            run.append(item)
            continue
        grouped.extend(_grouped(run))
        run.clear()
        grouped.append(item)

    grouped.extend(_grouped(run))
    return tuple(grouped)


def mark_program_entries(
    outline: Outline, entry_patterns: Sequence[str] = ()
) -> tuple[OutlineItem, ...]:
    """Flag the frames that start a program.

    A pattern is matched against the frame's bare method name and against
    ``cls.method``, so an entry point can be named either by its method alone or
    by where it lives. No patterns means no marks: a method called ``main`` is a
    convention, not a fact about every trace, and a trace of a library has no
    program entry to find.
    """
    patterns = _compile(entry_patterns)

    def marked(frame: Frame) -> Frame:
        return replace(
            frame,
            items=mark_program_entries(frame.items, entry_patterns),
            program_entry=_matches_any(patterns, frame.method)
            or _matches_any(patterns, f"{frame.cls}.{frame.method}"),
        )

    return tuple(marked(item) if isinstance(item, Frame) else item for item in outline)


def _signature(item: OutlineItem) -> tuple[Any, ...]:
    """A hashable structural identity, ignoring how many events a block covered.

    Two blocks over the same line span are the same step even when one recorded
    more events than the other, so ``event_count`` is deliberately absent. A
    branch's ``taken`` *is* part of the identity: two visits that decided
    differently are not a loop, they are two different paths.
    """
    match item:
        case CodeBlock():
            return (
                "code",
                item.cls,
                item.method,
                item.start_line,
                item.end_line,
                # Two visits to the same lines that ran different SQL are not one
                # loop iteration twice; collapsing them would hide a statement.
                tuple(query.sql for query in item.queries),
            )
        case Branch():
            return (
                "branch",
                item.cls,
                item.method,
                item.line,
                item.operator,
                item.taken,
            )
        case Query():
            return ("sql", item.sql)
        case QueryGroup():
            return ("sqlgroup", tuple(query.sql for query in item.queries))
        case Throw():
            return ("throw", item.cls, item.method, item.line)
        case Frame():
            return (
                "frame",
                item.cls,
                item.method,
                # An entry point and an ordinary call to the same method are not
                # one step twice: collapsing them would erase which was which.
                item.program_entry,
                tuple(map(_signature, item.items)),
            )
        case Repeat():
            return ("repeat", item.count, tuple(map(_signature, item.items)))
        case ThreadGroup():
            return ("thread", item.tid, tuple(map(_signature, item.items)))


def _period_run_length(
    signatures: Sequence[tuple[Any, ...]], start: int, period: int
) -> int:
    """How many consecutive times the window at ``start`` repeats itself."""
    unit = signatures[start : start + period]
    count = 1
    while signatures[start + count * period : start + (count + 1) * period] == unit:
        count += 1
    return count


def _best_period(
    signatures: Sequence[tuple[Any, ...]], start: int, max_period: int
) -> tuple[int, int]:
    """The (period, count) covering the most items from ``start``.

    Longest coverage wins so that four identical items read as one item four
    times rather than two items twice — the former is what the loop was.
    """
    ceiling = min(max_period, (len(signatures) - start) // 2)
    candidates = (
        (period, _period_run_length(signatures, start, period))
        for period in range(1, ceiling + 1)
    )
    scored = [(period, count) for period, count in candidates if count > 1]
    return max(scored, key=lambda pair: pair[0] * pair[1], default=(1, 1))


def _collapse_items(items: Outline, max_period: int) -> tuple[OutlineItem, ...]:
    signatures = [_signature(item) for item in items]
    collapsed: list[OutlineItem] = []
    index = 0

    while index < len(items):
        period, count = _best_period(signatures, index, max_period)
        if count > 1:
            collapsed.append(
                Repeat(items=tuple(items[index : index + period]), count=count)
            )
            index += period * count
            continue
        collapsed.append(items[index])
        index += 1

    return tuple(collapsed)


def collapse_repeats(
    outline: Outline, max_period: int = DEFAULT_MAX_PERIOD
) -> tuple[OutlineItem, ...]:
    """Fold runs of structurally identical items into ``Repeat`` nodes.

    Depth-first: a frame's body is collapsed before the frame is compared to its
    neighbours, so an inner loop is already one item by the time the outer loop
    looks at it, and a repeated call collapses as a whole subtree.
    """
    descended = tuple(
        (
            replace(item, items=collapse_repeats(item.items, max_period))
            if isinstance(item, Frame)
            else item
        )
        for item in outline
    )
    return _collapse_items(descended, max_period)


def source_line(source_root: Path, class_name: str, line_number: int) -> str:
    """The text of one source line, or empty when it cannot be resolved.

    Empty is the answer for every failure — no root given, no such file, line
    past the end — because a report without source text is still a valid report,
    and every caller treats the three cases the same way.
    """
    if not class_name or line_number <= NO_LINE:
        return ""

    java_file = (source_root / Path(*class_name.split("."))).with_suffix(".java")
    if not java_file.is_file():
        return ""

    try:
        lines = java_file.read_text(encoding="utf-8", errors="ignore").splitlines()
    except OSError:
        LOGGER.debug("could not read %s", java_file)
        return ""

    return lines[line_number - 1].strip() if line_number <= len(lines) else ""


def _walk(outline: Outline, multiplier: int = 1) -> Iterable[tuple[OutlineItem, int]]:
    """Every item in the outline with how many times the run actually reached it.

    Collapsing a loop keeps one copy of its body, so counting occurrences in the
    outline would undercount: a query inside ``REPEAT x1000`` ran a thousand
    times, not once. The multiplier restores the true tally for the summary
    sections.
    """
    for item in outline:
        yield item, multiplier
        if isinstance(item, Frame):
            yield from _walk(item.items, multiplier)
        elif isinstance(item, Repeat):
            yield from _walk(item.items, multiplier * item.count)
        elif isinstance(item, ThreadGroup):
            yield from _walk(item.items, multiplier)
        elif isinstance(item, (CodeBlock, QueryGroup)):
            # A query absorbed into a block, or gathered into a group, is still a
            # query that ran — the summary sections must see it.
            yield from ((query, multiplier) for query in item.queries)


def one_line(text: str) -> str:
    """Collapse all whitespace, so a statement spanning lines prints as one."""
    return " ".join(text.split())


def clip(text: str, limit: int) -> str:
    """``text`` cut to ``limit`` characters with an ellipsis marking the cut.

    A limit of zero or less means no limit, which is how the CLI expresses "show
    me the whole statement".
    """
    if limit <= 0 or len(text) <= limit:
        return text
    return text[:limit] + ELLIPSIS


def _times(count: int) -> str:
    return "1 time" if count == 1 else f"{count} times"


def _plural_queries(count: int) -> str:
    return "1 query" if count == 1 else f"{count} queries"


@dataclass(frozen=True)
class _Style:
    """How the outline body is printed, as opposed to what it contains."""

    source_root: Path = Path()
    max_sql_chars: int = DEFAULT_MAX_SQL_CHARS


def _render_items(outline: Outline, style: _Style, depth: int) -> list[str]:
    return [line for item in outline for line in _render_item(item, style, depth)]


def _render_item(item: OutlineItem, style: _Style, depth: int) -> list[str]:
    pad = INDENT * depth
    match item:
        case ThreadGroup():
            return [
                f"{pad}Thread {item.name} ({item.tid})",
                *_render_items(item.items, style, depth + 1),
            ]
        case CodeBlock():
            span = (
                f"{item.start_line}"
                if item.start_line == item.end_line
                else f"{item.start_line}-{item.end_line}"
            )
            plural = "line" if item.event_count == 1 else "lines"
            counts = f"{item.event_count} {plural}" + (
                f", {_plural_queries(len(item.queries))}" if item.queries else ""
            )
            return [
                f"{pad}CODE {simple_name(item.cls)}.{item.method}:{span} ({counts})",
                *_render_items(item.queries, style, depth + 1),
            ]
        case QueryGroup():
            return [
                f"{pad}SQL BEFORE ANY TRACED CODE "
                f"({_plural_queries(len(item.queries))})",
                *_render_items(item.queries, style, depth + 1),
            ]
        case Branch():
            source = source_line(style.source_root, item.cls, item.line)
            suffix = f"  // {source}" if source else ""
            return [
                f"{pad}IF {simple_name(item.cls)}.{item.method}:{item.line} "
                f"{item.operator} taken={item.taken}{suffix}"
            ]
        case Query():
            return [f"{pad}SQL {clip(one_line(item.sql), style.max_sql_chars)}"]
        case Throw():
            return [f"{pad}THROW {simple_name(item.cls)}.{item.method}:{item.line}"]
        case Frame():
            kind = "PROGRAM" if item.program_entry else "CALL"
            label = f"{simple_name(item.cls)}.{item.method}"
            return [
                *_entry_banner(item),
                f"{pad}{kind} {label}",
                *_render_items(item.items, style, depth + 1),
            ]
        case Repeat():
            return [
                f"{pad}REPEAT x{item.count}",
                *_render_items(item.items, style, depth + 1),
            ]


BANNER_RULE = "=" * 60
"""Width of the rule that announces a program entry.

Wider than any line the outline indents to, so the rule reads as a division of
the page rather than as another entry in the tree.
"""


def _entry_banner(frame: Frame) -> list[str]:
    """The rule above a frame that starts a program.

    Deliberately unindented: a boundary drawn at the depth it happens to occur
    at is another line among thousands, which is exactly what a relabelled
    lozenge already was.
    """
    if not frame.program_entry:
        return []
    label = f"{simple_name(frame.cls)}.{frame.method}"
    return ["", BANNER_RULE, f"== PROGRAM ENTRY: {label}", BANNER_RULE]


def _query_section(outline: Outline) -> list[str]:
    queries: Counter[str] = Counter()
    for item, multiplier in _walk(outline):
        if isinstance(item, Query) and item.sql:
            queries[one_line(item.sql)] += multiplier

    if not queries:
        return ["## Queries", "", "None.", ""]

    header = ["## Queries", "", f"{len(queries)} distinct, in first-seen order.", ""]
    body = [
        line
        for statement, count in queries.items()
        for line in (f"Run {_times(count)}:", "", "```sql", statement, "```", "")
    ]
    return header + body


def _branch_section(outline: Outline, source_root: Path) -> list[str]:
    decisions: Counter[tuple[str, str, int, str, bool]] = Counter()
    for item, multiplier in _walk(outline):
        if isinstance(item, Branch):
            decisions[
                (item.cls, item.method, item.line, item.operator, item.taken)
            ] += multiplier

    if not decisions:
        return ["## Branch decisions", "", "None.", ""]

    polarity = (
        "At an `IFEQ` the jump is taken when the source condition was false, so "
        "`taken=True` usually means the guarded block was skipped."
    )
    lines = ["## Branch decisions", "", polarity, ""]
    for (cls, method, line, operator, taken), count in decisions.items():
        source = source_line(source_root, cls, line)
        suffix = f" — `{source}`" if source else ""
        lines.append(
            f"- `{simple_name(cls)}.{method}:{line}` `{operator}` taken={taken}"
            f" — {_times(count)}{suffix}"
        )
    lines.append("")
    return lines


def render_markdown(
    input_file: Path,
    outline: Outline,
    events_read: int,
    events_kept: int,
    source_root: Path = Path(),
    max_sql_chars: int = DEFAULT_MAX_SQL_CHARS,
) -> str:
    """Render the outline, the queries it ran, and the decisions it made.

    ``max_sql_chars`` shortens statements in the outline body only, so the
    control flow stays legible; the queries section always carries them whole.
    """
    body = _render_items(
        outline, _Style(source_root=source_root, max_sql_chars=max_sql_chars), depth=0
    )

    header = [
        "# Trace Outline",
        "",
        f"- Input: `{input_file}`",
        f"- Events read: {events_read}",
        f"- Events kept: {events_kept}",
        f"- Outline lines: {len(body)}",
        "",
    ]

    if not body:
        return "\n".join([*header, "No events survived selection.", ""])

    sections = [
        "## Outline",
        "",
        "```",
        *body,
        "```",
        "",
        *_branch_section(outline, source_root),
        *_query_section(outline),
    ]
    return "\n".join([*header, *sections]).rstrip() + "\n"


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    """Parse CLI arguments."""
    parser = argparse.ArgumentParser(
        description=(
            "Read a logging-agent NDJSON trace and write a Markdown outline: "
            "straight-line runs folded into blocks, loop iterations collapsed, "
            "and framework classes reducible to their SQL alone."
        )
    )
    parser.add_argument("input_ndjson", type=Path, help="Input NDJSON trace file")
    parser.add_argument(
        "--output-md", type=Path, default=NO_OUTPUT, help="Output Markdown file"
    )
    parser.add_argument(
        "--output-html",
        type=Path,
        default=NO_OUTPUT,
        help=(
            "Output self-contained HTML file: the same outline as collapsible "
            "sections, each frame labelled with the events below it"
        ),
    )
    parser.add_argument(
        "--source-root",
        type=Path,
        default=Path(),
        help="Source root for resolving class names to .java files, to annotate branches",
    )
    parser.add_argument(
        "--sql-only-class",
        action="append",
        default=[],
        metavar="REGEX",
        help="Class whose SQL is kept and whose other events are dropped (repeatable)",
    )
    parser.add_argument(
        "--exclude-class",
        action="append",
        default=[],
        metavar="REGEX",
        help="Class to drop entirely (repeatable)",
    )
    parser.add_argument(
        "--exclude-method",
        action="append",
        default=[],
        metavar="REGEX",
        help="Method to drop entirely, matched on the bare name (repeatable)",
    )
    parser.add_argument(
        "--program-entry",
        action="append",
        default=[],
        metavar="REGEX",
        help=(
            "Method that starts a program, matched on the bare name or on "
            "class.method; matching frames are labelled PROGRAM instead of CALL "
            "(repeatable)"
        ),
    )
    parser.add_argument(
        "--max-sql-chars",
        type=int,
        default=DEFAULT_MAX_SQL_CHARS,
        help=(
            "Statement length shown in the outline body; the queries section keeps "
            f"the full text. 0 means no limit (default: {DEFAULT_MAX_SQL_CHARS})"
        ),
    )
    parser.add_argument(
        "--max-period",
        type=int,
        default=DEFAULT_MAX_PERIOD,
        help=(
            "Longest repeating unit to look for, in outline items "
            f"(default: {DEFAULT_MAX_PERIOD})"
        ),
    )
    return parser.parse_args(list(argv))


def _write(destination: Path, text: str) -> None:
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(text, encoding="utf-8")


def main(argv: Sequence[str] = NO_ARGS) -> int:
    """CLI entrypoint. Returns a process exit code."""
    # Imported here, not at module scope: the HTML renderer consumes this
    # module's outline types, so a top-level import would close a cycle.
    from org.mojo.tools.trace_md_html import render_html

    args = parse_args(sys.argv[1:] if argv is NO_ARGS else argv)

    if args.output_md == NO_OUTPUT and args.output_html == NO_OUTPUT:
        print("Nothing to write: pass --output-md, --output-html, or both.")
        return EXIT_USAGE

    try:
        events = read_events(args.input_ndjson)
    except FileNotFoundError as error:
        print(error)
        return EXIT_NO_INPUT

    kept = select_events(
        events,
        sql_only_classes=tuple(args.sql_only_class),
        excluded_classes=tuple(args.exclude_class),
        excluded_methods=tuple(args.exclude_method),
    )
    groups = tuple(
        replace(
            group,
            items=collapse_repeats(
                mark_program_entries(
                    group_loose_queries(fold_straight_line(group.items)),
                    entry_patterns=tuple(args.program_entry),
                ),
                max_period=max(1, args.max_period),
            ),
        )
        for group in build_thread_outlines(kept)
    )
    outline = thread_view(groups)
    render = {"md": render_markdown, "html": render_html}
    requested = (("md", args.output_md), ("html", args.output_html))
    written = tuple(
        (destination, render[form])
        for form, destination in requested
        if destination != NO_OUTPUT
    )

    for destination, renderer in written:
        _write(
            destination,
            renderer(
                input_file=args.input_ndjson,
                outline=outline,
                events_read=len(events),
                events_kept=len(kept),
                source_root=args.source_root,
                max_sql_chars=args.max_sql_chars,
            ),
        )

    targets = ", ".join(str(destination) for destination, _ in written)
    print(f"{len(events)} events read, {len(kept)} kept -> {targets}")
    return EXIT_OK


if __name__ == "__main__":
    raise SystemExit(main())
