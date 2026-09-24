"""The explainer's view model: everything the page shows, computed from the graph and the source.

The renderer draws this and nothing else. Every label, tone, card, table row and lane event is
decided here, so the page carries no graph logic.
"""

from collections.abc import Callable
from typing import TypedDict

from org.mojo.tools.flow_explain.conditions import decision_table, parse_condition
from org.mojo.tools.flow_explain.graph import (
    EdgeCategory,
    NodeKind,
    XcfgGraph,
    XcfgNode,
    method_graphs,
)
from org.mojo.tools.flow_explain.narrator import Narrator
from org.mojo.tools.flow_explain.significance import (
    chapter_methods,
    classifier,
    external_to,
    owner,
)
from org.mojo.tools.flow_explain.structure import (
    Arm,
    Failure,
    Region,
    RegionKind,
    build_region_tree,
)

MAX_EVIDENCE_LINES = 24
MAX_LANE_DEPTH = 4
ANSWERS: dict[EdgeCategory, str] = {
    EdgeCategory.TRUE: "Yes",
    EdgeCategory.FALSE: "No",
    EdgeCategory.NEXT: "Each item",
    EdgeCategory.DEFAULT: "Otherwise",
    EdgeCategory.SEQUENTIAL: "",
}
# Exits and "always" markers say everything on the canvas; a card beside them would only repeat it.
UNCARDED = frozenset({RegionKind.SEQUENCE, RegionKind.EXIT, RegionKind.ALWAYS})
CARD_TITLES = {
    RegionKind.ACTION: "Step",
    RegionKind.CALL: "Hands over to",
    RegionKind.EXTERNAL: "Outside system",
    RegionKind.DECISION: "Decision",
    RegionKind.LOOP: "Repeats",
    RegionKind.EXIT: "Ends",
    RegionKind.ALWAYS: "Always happens",
}


class VmSpan(TypedDict):
    path: str
    file: str
    startLine: int
    endLine: int


class VmSourceLine(TypedDict):
    line: int
    text: str
    hit: bool


class VmRow(TypedDict):
    cells: list[str]
    outcome: str


class VmTable(TypedDict):
    operands: list[str]
    operandSources: list[str]
    rows: list[VmRow]
    tooMany: bool


class VmCard(TypedDict):
    id: str
    kind: str
    title: str
    heading: str
    text: str
    span: VmSpan
    source: list[VmSourceLine]
    table: VmTable


class VmArm(TypedDict):
    label: str
    tone: str
    outcome: str
    body: "VmRegion"


class VmFailure(TypedDict):
    label: str
    types: list[str]
    outcome: str
    handler: "VmRegion"


class VmRegion(TypedDict):
    id: str
    kind: str
    label: str
    sub: str
    lines: list[str]
    tone: str
    target: str
    card: str
    children: list["VmRegion"]
    arms: list[VmArm]
    failures: list[VmFailure]


class VmBranch(TypedDict):
    label: str
    text: str
    tone: str
    rejoins: bool


class VmStation(TypedDict):
    id: str
    kind: str
    label: str
    sub: str
    regionId: str
    badge: str
    branches: list[VmBranch]


class VmLane(TypedDict):
    id: str
    label: str
    sub: str
    outside: bool


class VmExit(TypedDict):
    label: str
    text: str
    tone: str


class VmLaneEvent(TypedDict):
    lane: str
    kind: str
    label: str
    regionId: str
    answer: str
    exits: list[VmExit]


class VmLanes(TypedDict):
    lanes: list[VmLane]
    events: list[VmLaneEvent]


class VmChapter(TypedDict):
    signature: str
    title: str
    summary: str
    lane: str
    flow: VmRegion


class VmRule(TypedDict):
    regionId: str
    method: str
    question: str
    condition: str
    where: str
    table: VmTable


class ViewModel(TypedDict):
    title: str
    root: str
    rootTitle: str
    chapters: dict[str, VmChapter]
    cards: dict[str, VmCard]
    spine: list[VmStation]
    lanes: VmLanes
    rules: list[VmRule]


EMPTY_TABLE: VmTable = {
    "operands": [],
    "operandSources": [],
    "rows": [],
    "tooMany": False,
}


def method_title(signature: str) -> str:
    """`<pkg.Class: R m(A)>` → `Class.m`."""
    return f"{owner(signature).rsplit('.', 1)[-1].split('$')[-1]}.{signature.split(' ')[2].split('(')[0]}"


def package_of(signature: str) -> str:
    return owner(signature).rsplit(".", 1)[0]


class _Builder:
    def __init__(
        self,
        graph: XcfgGraph,
        narrator: Narrator,
        read_lines: Callable[[str], list[str]],
        hidden_prefixes: list[str],
    ):
        self.narrator = narrator
        self.read_lines = read_lines
        self.methods = method_graphs(graph)
        self.root = graph["root"]
        self.is_external = external_to(self.methods, hidden_prefixes)
        self.chapter_sigs = [
            s
            for s in self.methods
            if s in chapter_methods(self.methods, self.is_external)
        ]
        classify = classifier(frozenset(self.chapter_sigs), self.is_external)
        self.trees = {
            s: build_region_tree(self.methods[s], classify) for s in self.chapter_sigs
        }
        self.nodes: dict[str, XcfgNode] = {
            i: n for m in self.methods.values() for i, n in m.nodes.items()
        }
        self.method_of = {i: s for s, m in self.methods.items() for i in m.nodes}
        self.files = {
            path: read_lines(path)
            for path in sorted(
                {n["sourcePath"] for n in self.nodes.values() if "sourcePath" in n}
            )
        }

    # ── regions ─────────────────────────────────────────────────────────────

    def text(self, node_id: str) -> str:
        return self.nodes[node_id].get("text", "")

    def answer(self, arm: Arm) -> str:
        return (
            arm.detail
            if arm.category == EdgeCategory.CASE
            else ANSWERS.get(arm.category, arm.category.value)
        )

    def ends_in_throw(self, region: Region) -> bool:
        last = region.children[-1] if region.children else region
        return (
            bool(last.node_ids)
            and NodeKind(self.nodes[last.node_ids[-1]]["kind"]) == NodeKind.THROW
        )

    def arm_outcome(self, arm: Arm) -> tuple[str, str]:
        if arm.continues:
            return "continues", "main"
        if arm.ends:
            return "ends", "failure" if self.ends_in_throw(arm.body) else "exit"
        if arm.leaves_loop:
            return "leaves the loop", "branch"
        return "rejoins", "branch"

    def label(self, region: Region) -> tuple[str, str]:
        """The region's label and a secondary line."""
        match region.kind:
            case RegionKind.CALL:
                return method_title(region.target), self.text(region.node_ids[0])
            case RegionKind.EXTERNAL:
                return (
                    self.narrator.system_name(region.target),
                    owner(region.target).rsplit(".", 1)[-1],
                )
            case RegionKind.DECISION:
                return self.narrator.question(region.id), self.text(region.node_ids[0])
            case RegionKind.LOOP:
                return "Repeat for each", self.text(region.node_ids[0])
            case RegionKind.ALWAYS:
                return "Always happens", ""
            case RegionKind.SEQUENCE:
                return "", ""
            case _:
                return self.text(region.node_ids[0]), ""

    def tone(self, region: Region) -> str:
        match region.kind:
            case RegionKind.EXTERNAL:
                return "outside"
            case RegionKind.DECISION:
                return "decision"
            case RegionKind.EXIT:
                return (
                    "failure"
                    if NodeKind(self.nodes[region.node_ids[0]]["kind"])
                    == NodeKind.THROW
                    else "exit"
                )
            case _:
                return "main"

    def region(self, region: Region) -> VmRegion:
        label, sub = self.label(region)
        return {
            "id": region.id,
            "kind": region.kind.value,
            "label": label,
            "sub": sub,
            "lines": (
                [self.text(n) for n in region.node_ids]
                if region.kind == RegionKind.ACTION
                else []
            ),
            "tone": self.tone(region),
            "target": region.target if region.kind == RegionKind.CALL else "",
            "card": "" if region.kind in UNCARDED else region.id,
            "children": [self.region(c) for c in region.children],
            "arms": [self.arm(a) for a in region.arms],
            "failures": [self.failure(f) for f in region.failures],
        }

    def arm(self, arm: Arm) -> VmArm:
        outcome, tone = self.arm_outcome(arm)
        return {
            "label": self.answer(arm),
            "tone": tone,
            "outcome": outcome,
            "body": self.region(arm.body),
        }

    def failure(self, failure: Failure) -> VmFailure:
        simple = [t.rsplit(".", 1)[-1] for t in failure.types]
        return {
            "label": f"If it fails: {', '.join(simple)}",
            "types": failure.types,
            "outcome": "ends" if failure.ends else "rejoins",
            "handler": self.region(failure.handler),
        }

    # ── cards ───────────────────────────────────────────────────────────────

    def span(self, node_ids: list[str]) -> VmSpan:
        spanned = [self.nodes[n] for n in node_ids if "sourcePath" in self.nodes[n]]
        first = spanned[0]
        return {
            "path": first.get("sourcePath", ""),
            "file": first.get("fileName", ""),
            "startLine": min(n.get("startLine", 0) for n in spanned),
            "endLine": max(n.get("endLine", 0) for n in spanned),
        }

    def evidence(self, span: VmSpan, node_ids: list[str]) -> list[VmSourceLine]:
        lines = self.files[span["path"]]
        hits = {
            line
            for n in node_ids
            for line in range(
                self.nodes[n].get("startLine", 0), self.nodes[n].get("endLine", 0) + 1
            )
        }
        last = min(span["endLine"], span["startLine"] + MAX_EVIDENCE_LINES - 1)
        return [
            {"line": i, "text": lines[i - 1], "hit": i in hits}
            for i in range(span["startLine"], last + 1)
        ]

    def table(self, node_id: str) -> VmTable:
        table = decision_table(parse_condition(self.nodes[node_id].get("source", "")))
        return {
            "operands": [
                self.narrator.operand_name(f"{node_id}#{i}")
                for i in range(len(table.operands))
            ],
            "operandSources": table.operands,
            "rows": [
                {
                    "cells": [c.value for c in r.cells],
                    "outcome": "Yes" if r.outcome else "No",
                }
                for r in table.rows
            ],
            "tooMany": table.too_many,
        }

    def card(self, region: Region) -> VmCard:
        span = self.span(region.node_ids)
        label, _ = self.label(region)
        return {
            "id": region.id,
            "kind": region.kind.value,
            "title": CARD_TITLES[region.kind],
            "heading": label,
            "text": self.narrator.summary(
                region.id, 2 if region.kind == RegionKind.DECISION else 1
            ),
            "span": span,
            "source": self.evidence(span, region.node_ids),
            "table": (
                self.table(region.node_ids[0])
                if region.kind == RegionKind.DECISION
                else EMPTY_TABLE
            ),
        }

    def all_regions(self, region: Region) -> list[Region]:
        return (
            [region]
            + [r for c in region.children for r in self.all_regions(c)]
            + [r for a in region.arms for r in self.all_regions(a.body)]
            + [r for f in region.failures for r in self.all_regions(f.handler)]
        )

    def cards(self) -> dict[str, VmCard]:
        return {
            r.id: self.card(r)
            for tree in self.trees.values()
            for r in self.all_regions(tree)
            if r.kind not in UNCARDED
        }

    # ── chapters and rules ──────────────────────────────────────────────────

    def chapter(self, signature: str) -> VmChapter:
        return {
            "signature": signature,
            "title": method_title(signature),
            "summary": self.narrator.summary(signature, 2),
            "lane": package_of(signature),
            "flow": self.region(self.trees[signature]),
        }

    def rules(self) -> list[VmRule]:
        return [
            {
                "regionId": r.id,
                "method": method_title(sig),
                "question": self.narrator.question(r.id),
                "condition": self.text(r.node_ids[0]),
                "where": f"{self.nodes[r.node_ids[0]].get('fileName', '')}:{self.nodes[r.node_ids[0]].get('startLine', 0)}",
                "table": self.table(r.node_ids[0]),
            }
            for sig, tree in self.trees.items()
            for r in self.all_regions(tree)
            if r.kind == RegionKind.DECISION
        ]

    # ── spine (study 2) ─────────────────────────────────────────────────────

    def first_label(self, region: Region) -> str:
        shown = [c for c in region.children if c.kind != RegionKind.SEQUENCE]
        return self.label(shown[0])[0] if shown else ""

    def branches(self, region: Region) -> list[VmBranch]:
        main = next(
            (a for a in region.arms if a.continues),
            region.arms[0] if region.arms else None,
        )
        return [
            {
                "label": self.answer(a),
                "text": self.first_label(a.body),
                "tone": self.arm_outcome(a)[1],
                "rejoins": not a.ends,
            }
            for a in region.arms
            if a is not main
        ]

    def failure_branches(self, region: Region) -> list[VmBranch]:
        return [
            {
                "label": "If it fails",
                "text": self.first_label(f.handler),
                "tone": "failure",
                "rejoins": not f.ends,
            }
            for f in region.failures
        ]

    def stations(self, sequence: Region) -> list[VmStation]:
        def station(region: Region) -> list[VmStation]:
            label, sub = self.label(region)
            base: VmStation = {
                "id": f"station:{region.id}",
                "kind": "",
                "label": label,
                "sub": sub,
                "regionId": region.id,
                "badge": "",
                "branches": self.failure_branches(region),
            }
            match region.kind:
                case RegionKind.CALL:
                    return [{**base, "kind": "chapter"}]
                case RegionKind.EXTERNAL:
                    return [{**base, "kind": "external"}]
                case RegionKind.LOOP:
                    return [{**base, "kind": "loop", "badge": "↻ for each"}]
                case RegionKind.DECISION:
                    return [
                        {**base, "kind": "junction", "branches": self.branches(region)}
                    ]
                case RegionKind.EXIT if region is sequence.children[-1]:
                    return [{**base, "kind": "end"}]
                case _:
                    return []

        return [s for r in sequence.children for s in station(r)]

    # ── lanes (study 5) ─────────────────────────────────────────────────────

    def lane_events(
        self, sequence: Region, signature: str, stack: frozenset[str]
    ) -> list[VmLaneEvent]:
        lane = package_of(signature)

        def event(
            kind: str, label: str, region: Region, lane_id: str = lane
        ) -> VmLaneEvent:
            return {
                "lane": lane_id,
                "kind": kind,
                "label": label,
                "regionId": region.id,
                "answer": "",
                "exits": [],
            }

        def of(region: Region) -> list[VmLaneEvent]:
            match region.kind:
                case RegionKind.CALL if (
                    region.target not in stack and len(stack) < MAX_LANE_DEPTH
                ):
                    entered = event(
                        "box",
                        method_title(region.target),
                        region,
                        package_of(region.target),
                    )
                    return [entered] + self.lane_events(
                        self.trees[region.target],
                        region.target,
                        stack | {region.target},
                    )
                case RegionKind.EXTERNAL:
                    return [
                        event(
                            "external",
                            self.label(region)[0],
                            region,
                            f"outside:{owner(region.target)}",
                        )
                    ]
                case RegionKind.DECISION:
                    main = next((a for a in region.arms if a.continues), region.arms[0])
                    exits: list[VmExit] = [
                        {
                            "label": self.answer(a),
                            "text": self.first_label(a.body),
                            "tone": self.arm_outcome(a)[1],
                        }
                        for a in region.arms
                        if a is not main and a.ends
                    ]
                    decided: VmLaneEvent = {
                        **event("decision", self.label(region)[0], region),
                        "answer": self.answer(main),
                        "exits": exits,
                    }
                    return [decided] + self.lane_events(main.body, signature, stack)
                case RegionKind.LOOP:
                    return [
                        event("box", f"↻ {method_title(signature)}", region)
                    ] + self.lane_events(region.children[0], signature, stack)
                case RegionKind.EXIT | RegionKind.ALWAYS:
                    return []
                case _:
                    return [event("box", method_title(signature), region)]

        return _merge_boxes([e for r in sequence.children for e in of(r)])

    def lanes(self) -> VmLanes:
        root = self.trees[self.root]
        start: VmLaneEvent = {
            "lane": package_of(self.root),
            "kind": "start",
            "label": method_title(self.root),
            "regionId": root.id,
            "answer": "",
            "exits": [],
        }
        events = [start] + self.lane_events(root, self.root, frozenset({self.root}))
        order = list(dict.fromkeys(e["lane"] for e in events))

        def lane(lane_id: str) -> VmLane:
            if lane_id.startswith("outside:"):
                cls = lane_id.removeprefix("outside:")
                name = next(e for e in events if e["lane"] == lane_id)["label"]
                return {
                    "id": lane_id,
                    "label": name,
                    "sub": cls.rsplit(".", 1)[-1],
                    "outside": True,
                }
            return {
                "id": lane_id,
                "label": lane_id.rsplit(".", 1)[-1],
                "sub": lane_id,
                "outside": False,
            }

        return {"lanes": [lane(i) for i in order], "events": events}

    # ── assembly ────────────────────────────────────────────────────────────

    def build(self) -> ViewModel:
        return {
            "title": method_title(self.root),
            "root": self.root,
            "rootTitle": method_title(self.root),
            "chapters": {s: self.chapter(s) for s in self.chapter_sigs},
            "cards": self.cards(),
            "spine": self.stations(self.trees[self.root]),
            "lanes": self.lanes(),
            "rules": self.rules(),
        }


def _merge_boxes(events: list[VmLaneEvent]) -> list[VmLaneEvent]:
    """Consecutive boxes for the same method in the same lane are one box."""
    return [
        e
        for i, e in enumerate(events)
        if not (
            i > 0
            and e["kind"] == "box"
            and events[i - 1]["kind"] == "box"
            and events[i - 1]["lane"] == e["lane"]
            and events[i - 1]["label"] == e["label"]
        )
    ]


def build_view_model(
    graph: XcfgGraph,
    narrator: Narrator,
    read_lines: Callable[[str], list[str]],
    hidden_prefixes: list[str],
) -> ViewModel:
    return _Builder(graph, narrator, read_lines, hidden_prefixes).build()
