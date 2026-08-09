"""Outcomes for source constructs, from the branch events of one invocation.

Three rules, all exact:

* Which construct a branch belongs to -- sites on a line, ascending, correspond to the conditions
  on that line in source order. Java specifies left-to-right evaluation and javac preserves it.
* Which arm ran -- falling through reaches the textually-first arm; the jump guards it. A backward
  jump is a loop back-edge, where taking it enters the body instead.
* Which switch arm ran -- the event's key names the case directly.

Nothing here searches, and nothing infers polarity from an opcode.
"""

from collections.abc import Iterable

from org.mojo.tools.trace_ast import Construct

BRANCH = "branch"
THEN = "then"
ELSE = "else"
SKIP = "skip"
DEFAULT = "default"
DO_WHILE = "loop:do"
# Entered by exception dispatch or by falling into the block: no condition is evaluated, so no
# branch event exists and execution is read from the lines that ran.
UNCONDITIONAL = ("try", "catch", "finally")
LOOPS = ("loop:while", "loop:for", "loop:for-each", DO_WHILE)


def _flatten(constructs: Iterable[Construct], out: list[Construct]) -> list[Construct]:
    for c in constructs:
        out.append(c)
        _flatten(c.children, out)
    return out


def _sites_by_construct(
    constructs: Iterable[Construct], events: list[dict]
) -> dict[int, tuple[int, ...]]:
    """Which branch sites belong to which construct, keyed by the construct's identity.

    Conditions sharing a line are ordered by column -- left to right, which is both Java's
    evaluation order and the order javac emits their probes. A short-circuit condition owns as many
    consecutive sites as it has operands.
    """
    assigned: dict[int, tuple[int, ...]] = {}
    by_line: dict[int, list[Construct]] = {}
    for c in _flatten(constructs, []):
        by_line.setdefault(c.line, []).append(c)
    for line, group in by_line.items():
        sites = sorted({e["site"] for e in events if e["line"] == line and "site" in e})
        cursor = 0
        for c in sorted(group, key=lambda x: x.column):
            assigned[id(c)] = tuple(sites[cursor : cursor + c.operands])
            cursor += c.operands
    return assigned


def _outcome(construct: Construct, event: dict) -> str:
    """Which arm one evaluation reached."""
    if construct.kind == "switch":
        return DEFAULT if event.get("arm", -1) < 0 else f"key:{event.get('key', 0)}"
    backward = event.get("targetLine", 0) and event["targetLine"] < construct.line
    if construct.kind in LOOPS:
        return THEN if bool(event.get("taken")) == bool(backward) else SKIP
    if not event.get("taken"):
        return THEN
    return ELSE if construct.second else SKIP


def _ordered(values: Iterable[str]) -> list[str]:
    """Distinct outcomes in first-seen order."""
    seen: list[str] = []
    for v in values:
        if v not in seen:
            seen.append(v)
    return seen


def _pass_windows(
    construct: Construct, mine: list[tuple[int, dict]], events: list[dict]
) -> list[tuple[int, int]]:
    """The (start, end) span of body events for each execution of a loop body.

    A pass opens where the body is entered and closes at the construct's next evaluation -- the
    condition test that ends the loop closes the last pass and opens none.

    A do-while runs its body before its first test, so that first pass opens at the start of the
    invocation rather than at an evaluation. Without it `iterations` and `passes` disagree, and the
    fold divides one by the other.

    Spans are carried rather than looked up: identical branch events compare equal, so a
    value-based search would hand every pass the same window.
    """
    bounds = [i for i, _ in mine]
    spans = []
    if construct.kind == DO_WHILE and mine:
        spans.append((0, bounds[0]))
    for start, event in mine:
        if _outcome(construct, event) != THEN:
            continue
        later = [b for b in bounds if b > start]
        spans.append((start + 1, later[0] if later else len(events)))
    return spans


def _covers(construct: Construct, event: dict) -> bool:
    span = construct.first
    return bool(span) and span[0] <= event.get("line", 0) <= span[1]


def _decision(construct: Construct, events: list[dict], sites: dict) -> dict:
    if construct.kind.startswith(UNCONDITIONAL):
        return {
            "kind": construct.kind,
            "line": construct.line,
            "text": construct.text,
            "ran": any(_covers(construct, e) for e in events),
            "taken": [],
            "evaluations": 0,
            "iterations": 0,
            "children": [_decision(c, events, sites) for c in construct.children],
            "passes": [],
        }
    owned = sites.get(id(construct), ())
    mine = [
        (i, e)
        for i, e in enumerate(events)
        if e.get("what") == BRANCH and e.get("site") in owned
    ]
    outcomes = [_outcome(construct, e) for _, e in mine]
    entries = outcomes.count(THEN)
    windows = _pass_windows(construct, mine, events) if construct.kind in LOOPS else []
    return {
        "kind": construct.kind,
        "line": construct.line,
        "text": construct.text,
        "ran": bool(mine),
        "taken": _ordered(outcomes),
        "evaluations": len(mine),
        # A do-while runs its body before the first test, so it runs once more than the back edge
        # is taken. Every other loop enters its body only by taking one.
        "iterations": (
            (entries + 1 if mine else 0) if construct.kind == DO_WHILE else entries
        ),
        "children": [_decision(c, events, sites) for c in construct.children],
        "passes": [
            {
                "decisions": [
                    _decision(c, events[start:end], sites) for c in construct.children
                ],
                "items": list(range(start, end)),
            }
            for start, end in windows
        ],
    }


def decisions_for(
    constructs: tuple[Construct, ...], events: Iterable[dict]
) -> list[dict]:
    """One decision per construct, nesting preserved, from an invocation's body.

    The whole body is walked, not just its branch events, so a pass's `items` index the body the
    renderer will reach into -- that is what puts a call inside the pass it ran in.
    """
    body = list(events)
    sites = _sites_by_construct(
        constructs, [e for e in body if e.get("what") == BRANCH]
    )
    return [_decision(c, body, sites) for c in constructs]
