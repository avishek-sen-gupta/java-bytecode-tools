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


def _within(span: tuple[int, ...], line: int) -> bool:
    return bool(span) and span[0] <= line <= span[1]


def _evaluations(
    construct: Construct, mine: list[tuple[int, dict]]
) -> list[list[tuple[int, dict]]]:
    """Group a construct's branch events into one group per evaluation of its condition.

    A short-circuit condition fires one branch per operand, in ascending site order, and stops as
    soon as one decides. So an evaluation is a maximal run of strictly increasing sites: a site
    that does not advance means the condition is being evaluated again.
    """
    groups: list[list[tuple[int, dict]]] = []
    for entry in mine:
        site = entry[1].get("site", 0)
        if groups and site > groups[-1][-1][1].get("site", 0):
            groups[-1].append(entry)
        else:
            groups.append([entry])
    return groups


def _outcome(construct: Construct, group: list[tuple[int, dict]]) -> str:
    """Which arm one evaluation of the condition reached.

    The first branch that is taken names the arm, via the line it jumps to. If none is taken,
    control fell through past the last operand into the first arm. This holds for `&&` and `||`
    alike -- an operand that decides the whole condition jumps straight to its arm -- and for a
    loop, where the back edge jumps into the body.
    """
    if construct.kind == "switch":
        event = group[-1][1]
        return DEFAULT if event.get("arm", -1) < 0 else f"key:{event.get('key', 0)}"
    for _, event in group:
        if not event.get("taken"):
            continue
        target = event.get("targetLine", 0)
        # A jump landing on the condition's own line says nothing: a wholly one-line construct
        # puts its arms there too. Only a target elsewhere identifies where control went.
        if target and target != construct.line:
            if _within(construct.first, target):
                return THEN
            if _within(construct.second, target):
                return ELSE
        return ELSE if construct.second else SKIP
    # Nothing jumped, so control fell through. That enters the first arm when the arm follows the
    # condition -- but a do-while tests at the bottom, and falling through its condition leaves.
    follows = bool(construct.first) and construct.first[0] >= construct.line
    return THEN if follows else SKIP


def _ordered(values: Iterable[str]) -> list[str]:
    """Distinct outcomes in first-seen order."""
    seen: list[str] = []
    for v in values:
        if v not in seen:
            seen.append(v)
    return seen


def _pass_windows(
    construct: Construct,
    groups: list[list[tuple[int, dict]]],
    events: list[dict],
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
    bounds = [group[0][0] for group in groups]
    spans = []
    if construct.kind == DO_WHILE and groups:
        spans.append((0, bounds[0]))
    for group in groups:
        if _outcome(construct, group) != THEN:
            continue
        start = group[-1][0]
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
    groups = _evaluations(construct, mine)
    outcomes = [_outcome(construct, g) for g in groups]
    entries = outcomes.count(THEN)
    windows = (
        _pass_windows(construct, groups, events) if construct.kind in LOOPS else []
    )
    return {
        "kind": construct.kind,
        "line": construct.line,
        "text": construct.text,
        "ran": bool(mine),
        "taken": _ordered(outcomes),
        "evaluations": len(groups),
        # A do-while runs its body before the first test, so it runs once more than the back edge
        # is taken. Every other loop enters its body only by taking one.
        "iterations": (
            (entries + 1 if mine else 0) if construct.kind == DO_WHILE else entries
        ),
        # A loop's nested constructs live in its passes. Emitting them here as well doubles the
        # tree at every nesting level, which a deeply nested legacy method turns into gigabytes.
        "children": (
            [] if windows else [_decision(c, events, sites) for c in construct.children]
        ),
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
