"""A method's CFG as a region tree: sequences, decisions with arms, loops, steps.

Decisions join at their immediate post-dominator; loops are natural loops of DFS back edges.
Exception edges are left out of the structure and reappear as failure notes on the step that
raises them.
"""

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from enum import Enum
from functools import reduce

from org.mojo.tools.flow_explain.graph import (
    EdgeCategory,
    FlowEdge,
    MethodGraph,
    NodeKind,
    XcfgNode,
)
from org.mojo.tools.flow_explain.significance import Step, StepKind


class RegionKind(Enum):
    SEQUENCE = "sequence"
    ACTION = "action"
    CALL = "call"
    EXTERNAL = "external"
    DECISION = "decision"
    LOOP = "loop"
    EXIT = "exit"
    ALWAYS = "always"


STEP_REGIONS = {
    StepKind.ACTION: RegionKind.ACTION,
    StepKind.CALL: RegionKind.CALL,
    StepKind.EXTERNAL: RegionKind.EXTERNAL,
    StepKind.EXIT: RegionKind.EXIT,
    StepKind.ALWAYS: RegionKind.ALWAYS,
}


@dataclass(frozen=True)
class Arm:
    category: EdgeCategory
    detail: str
    body: "Region"
    ends: bool = False
    leaves_loop: bool = False
    continues: bool = False


@dataclass(frozen=True)
class Failure:
    catch_node: str
    types: list[str]
    handler: "Region"
    ends: bool


@dataclass(frozen=True)
class Region:
    id: str
    kind: RegionKind
    node_ids: list[str] = field(default_factory=list)
    children: list["Region"] = field(default_factory=list)
    arms: list[Arm] = field(default_factory=list)
    target: str = ""
    failures: list[Failure] = field(default_factory=list)


@dataclass(frozen=True)
class Loop:
    header: str
    body: frozenset[str]
    exits: frozenset[str]
    next: str


@dataclass(frozen=True)
class Context:
    """Where a walk must stop: joins of enclosing decisions, loop headers and loop exits."""

    stops: frozenset[str] = frozenset()
    headers: frozenset[str] = frozenset()
    exits: frozenset[str] = frozenset()

    def entering(self, loop: Loop) -> "Context":
        return Context(
            self.stops | {loop.header} | loop.exits,
            self.headers | {loop.header},
            self.exits | loop.exits,
        )

    def joining_at(self, join: str) -> "Context":
        return replace(self, stops=self.stops | {join})


@dataclass(frozen=True)
class Walk:
    regions: list[Region]
    end: str


def _fixpoint[T](step: Callable[[T], T], value: T) -> T:
    after = step(value)
    return value if after == value else _fixpoint(step, after)


def _reaching(
    targets: frozenset[str], predecessors: dict[str, list[str]]
) -> frozenset[str]:
    return _fixpoint(
        lambda seen: seen | {p for n in seen for p in predecessors.get(n, [])}, targets
    )


def _reachable(start: str, successors: dict[str, list[str]]) -> frozenset[str]:
    return _fixpoint(
        lambda seen: seen | {s for n in seen for s in successors.get(n, [])},
        frozenset({start}),
    )


def _immediate_post_dominators(
    successors: dict[str, list[str]], exit_node: str
) -> dict[str, str]:
    predecessors = {
        n: [p for p, ss in successors.items() if n in ss] for n in successors
    }
    live = _reaching(frozenset({exit_node}), predecessors)

    def refine(pdom: dict[str, frozenset[str]]) -> dict[str, frozenset[str]]:
        return {
            n: (
                pdom[n]
                if n == exit_node
                else frozenset({n})
                | reduce(
                    frozenset.intersection,
                    [pdom[s] for s in successors[n] if s in live],
                )
            )
            for n in live
        }

    pdom = _fixpoint(
        refine, {n: frozenset({exit_node}) if n == exit_node else live for n in live}
    )
    return {
        n: max(pdom[n] - {n}, key=lambda d: len(pdom[d]))
        for n in live
        if n != exit_node
    }


def _back_edges(entry: str, successors: dict[str, list[str]]) -> list[tuple[str, str]]:
    """Edges to a node on the current DFS path, found with an explicit stack."""
    found: list[tuple[str, str]] = []
    visited: set[str] = set()
    stack: list[tuple[str, int]] = [(entry, 0)]
    on_path: list[str] = [entry]
    visited.add(entry)
    while stack:
        node, index = stack[-1]
        children = successors.get(node, [])
        if index == len(children):
            stack.pop()
            on_path.pop()
            continue
        stack[-1] = (node, index + 1)
        child = children[index]
        if child in on_path:
            found.append((node, child))
        elif child not in visited:
            visited.add(child)
            stack.append((child, 0))
            on_path.append(child)
    return found


def _loops(method: MethodGraph, successors: dict[str, list[str]]) -> dict[str, Loop]:
    predecessors = {
        n: [p for p, ss in successors.items() if n in ss] for n in successors
    }
    back = _back_edges(method.entry, successors)
    headers = list(dict.fromkeys(h for _, h in back))

    def natural(header: str) -> Loop:
        latches = [u for u, h in back if h == header]
        body = frozenset({header}) | reduce(
            frozenset.union,
            [
                _fixpoint(
                    lambda seen: seen
                    | {p for n in seen - {header} for p in predecessors[n]},
                    frozenset({u, header}),
                )
                for u in latches
            ],
        )
        exits = frozenset(s for n in body for s in successors[n] if s not in body)
        testers = [header] + latches
        leaving = [
            s
            for t in testers
            if method.kind(t) == NodeKind.COND
            for s in successors[t]
            if s not in body
        ]
        return Loop(
            header,
            body,
            exits,
            next(iter(leaving), next(iter(sorted(exits)), method.exit)),
        )

    return {h: natural(h) for h in headers}


class _Structurer:
    def __init__(self, method: MethodGraph, classify: Callable[[XcfgNode], Step]):
        self.method = method
        self.classify = classify
        self.edges: dict[str, list[FlowEdge]] = method.normal
        self.successors = {n: [e.target for e in es] for n, es in method.normal.items()}
        self.exit = method.exit
        self.ipdom = _immediate_post_dominators(self.successors, self.exit)
        self.loops = _loops(method, self.successors)
        self.main = _reachable(method.entry, self.successors)

    def tree(self) -> Region:
        start = self.successors[self.method.entry][0]
        return Region(
            f"seq:{self.method.entry}",
            RegionKind.SEQUENCE,
            children=self.walk(start, Context()).regions,
        )

    def walk(self, node: str, ctx: Context, seen: frozenset[str] = frozenset()) -> Walk:
        if node == self.exit or node in ctx.stops or node in seen:
            return Walk([], node)
        head, following = self.construct(node, ctx)
        rest = self.walk(following, ctx, seen | {node})
        return Walk(_merge(head + rest.regions), rest.end)

    def construct(self, node: str, ctx: Context) -> tuple[list[Region], str]:
        if node in self.loops and node not in ctx.headers:
            return self.loop(self.loops[node], ctx)
        if self.method.kind(node) == NodeKind.COND:
            return self.decision(node, ctx)
        return self.step(node, ctx)

    def loop(self, loop: Loop, ctx: Context) -> tuple[list[Region], str]:
        inner = ctx.entering(loop)
        header = loop.header
        top_tested = self.method.kind(header) == NodeKind.COND and any(
            s not in loop.body for s in self.successors[header]
        )
        if top_tested:
            start = next(s for s in self.successors[header] if s in loop.body)
            body = self.walk(start, inner).regions
        else:
            first, following = self.construct_in_loop(header, inner)
            body = _merge(
                first + self.walk(following, inner, frozenset({header})).regions
            )
        region = Region(
            f"loop:{header}",
            RegionKind.LOOP,
            [header],
            [Region(f"seq:loop:{header}", RegionKind.SEQUENCE, children=body)],
        )
        return [region], loop.next

    def construct_in_loop(self, header: str, ctx: Context) -> tuple[list[Region], str]:
        if self.method.kind(header) == NodeKind.COND:
            return self.decision(header, ctx)
        return self.step(header, ctx)

    def decision(self, node: str, ctx: Context) -> tuple[list[Region], str]:
        if all(s in ctx.stops for s in self.successors[node]):
            return [], next(iter(self.successors[node]), self.exit)
        join = self.ipdom.get(node, self.exit)
        inner = ctx.joining_at(join)
        walks = [(e, self.walk(e.target, inner)) for e in self.edges[node]]
        arms = [
            Arm(
                e.category,
                e.detail,
                _sequence(f"seq:{node}:{i}", w.regions),
                ends=w.end == self.exit,
                leaves_loop=w.end in ctx.exits,
            )
            for i, (e, w) in enumerate(walks)
        ]
        if join != self.exit or len(arms) < 2:
            return [
                Region(f"decision:{node}", RegionKind.DECISION, [node], arms=arms)
            ], join
        return self.hoist(node, arms)

    def hoist(self, node: str, arms: list[Arm]) -> tuple[list[Region], str]:
        """Arms that never rejoin: the biggest one carries on as the main line (guard clauses)."""
        sizes = [_size(a.body) for a in arms]
        keep = max(range(len(arms)), key=lambda i: (sizes[i], i))
        shown = [
            (
                replace(a, body=_sequence(a.body.id, []), ends=False, continues=True)
                if i == keep
                else a
            )
            for i, a in enumerate(arms)
        ]
        return [
            Region(f"decision:{node}", RegionKind.DECISION, [node], arms=shown)
        ] + arms[keep].body.children, self.exit

    def step(self, node: str, ctx: Context) -> tuple[list[Region], str]:
        step = self.classify(self.method.nodes[node])
        following = next(iter(self.successors[node]), self.exit)
        if step.kind == StepKind.SKIP:
            return [], following
        region = Region(
            f"{STEP_REGIONS[step.kind].value}:{node}",
            STEP_REGIONS[step.kind],
            [node],
            target=step.target,
            failures=self.failures(node, ctx),
        )
        return [region], following

    def failures(self, node: str, ctx: Context) -> list[Failure]:
        catches = [
            e
            for e in self.method.exceptional.get(node, [])
            if self.method.kind(e.target) == NodeKind.CATCH
        ]
        by_catch = list(dict.fromkeys(e.target for e in catches))

        def failure(catch: str) -> Failure:
            handled = self.walk(
                next(iter(self.successors[catch]), self.exit),
                Context(ctx.stops | self.main, ctx.headers, ctx.exits),
            )
            types = [e.detail for e in catches if e.target == catch]
            return Failure(
                catch,
                types,
                _sequence(f"seq:catch:{catch}", handled.regions),
                handled.end == self.exit,
            )

        return [failure(c) for c in by_catch]


def _sequence(region_id: str, children: list[Region]) -> Region:
    return Region(region_id, RegionKind.SEQUENCE, children=children)


def _size(region: Region) -> int:
    return (
        len(region.node_ids)
        + sum(_size(c) for c in region.children)
        + sum(_size(a.body) for a in region.arms)
    )


def _mergeable(region: Region) -> bool:
    return region.kind == RegionKind.ACTION and not region.failures


def _merge(regions: list[Region]) -> list[Region]:
    """Adjacent plain actions become one action."""

    def fold(done: list[Region], region: Region) -> list[Region]:
        if done and _mergeable(done[-1]) and _mergeable(region):
            return done[:-1] + [
                replace(done[-1], node_ids=done[-1].node_ids + region.node_ids)
            ]
        return done + [region]

    return reduce(fold, regions, [])


def build_region_tree(
    method: MethodGraph, classify: Callable[[XcfgNode], Step]
) -> Region:
    return _Structurer(method, classify).tree()
