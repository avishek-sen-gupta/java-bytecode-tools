"""What the narration stage has to ask the model for: one request per item on the page.

Keys match what page assembly looks up. A request's hash covers its inputs, its prompt version, the
model, and the text of the requests it depends on, so a changed child makes its parents stale.
"""

import hashlib
import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import Enum

from org.mojo.tools.flow_explain.analysis import (
    UNCARDED,
    Analysis,
    all_regions,
    method_title,
    package_of,
)
from org.mojo.tools.flow_explain.conditions import decision_table, parse_condition
from org.mojo.tools.flow_explain.significance import owner
from org.mojo.tools.flow_explain.structure import Region, RegionKind


class NarrationKind(Enum):
    REGION = "region-summary"
    CHAPTER = "chapter-summary"
    QUESTION = "question"
    ANSWERS = "answers"
    OPERANDS = "operands"
    SYSTEM = "system"
    OUTCOME = "outcome"
    FAILURE = "failure"
    LANE = "lane"


@dataclass(frozen=True)
class NarrationRequest:
    key: str
    kind: NarrationKind
    inputs: dict[str, object]
    depends_on: list[str] = field(default_factory=list)


def region_key(region_id: str) -> str:
    return f"region:{region_id}"


def chapter_key(signature: str) -> str:
    return f"chapter:{signature}"


def question_key(region_id: str) -> str:
    return f"question:{region_id}"


def answers_key(region_id: str) -> str:
    return f"answers:{region_id}"


def operands_key(node_id: str) -> str:
    return f"operands:{node_id}"


def system_key(signature: str) -> str:
    return f"system:{signature}"


def outcome_key(region_id: str) -> str:
    return f"outcome:{region_id}"


def failure_key(region_id: str, catch_node: str) -> str:
    return f"failure:{region_id}#{catch_node}"


def lane_key(package: str) -> str:
    return f"lane:{package}"


def input_hash(
    request: NarrationRequest,
    prompt_version: int,
    model: str,
    dependency_outputs: Mapping[str, object],
) -> str:
    payload = {
        "kind": request.kind.value,
        "inputs": request.inputs,
        "prompt": prompt_version,
        "model": model,
        "dependencies": {k: dependency_outputs.get(k, {}) for k in request.depends_on},
    }
    return hashlib.sha256(
        json.dumps(payload, sort_keys=True, ensure_ascii=False).encode("utf-8")
    ).hexdigest()


def levels(requests: list[NarrationRequest]) -> list[list[NarrationRequest]]:
    """Requests grouped so that every request comes after all of its dependencies."""
    by_key = {r.key: r for r in requests}
    depth: dict[str, int] = {}

    def depth_of(key: str) -> int:
        if key not in depth:
            depth[key] = 1 + max(
                (depth_of(d) for d in by_key[key].depends_on if d in by_key), default=-1
            )
        return depth[key]

    deepest = max((depth_of(r.key) for r in requests), default=-1)
    return [
        [r for r in requests if depth_of(r.key) == level]
        for level in range(deepest + 1)
    ]


class _Collector:
    def __init__(self, analysis: Analysis):
        self.a = analysis

    def text(self, node_id: str) -> str:
        return self.a.nodes[node_id].get("text", "")

    def first_step(self, region: Region) -> str:
        """The first thing that happens in a sequence, as the reader would see it."""
        shown = [c for c in region.children if c.kind != RegionKind.SEQUENCE]
        if not shown:
            return ""
        first = shown[0]
        if first.kind == RegionKind.CALL:
            return method_title(first.target)
        return self.text(first.node_ids[0]) if first.node_ids else ""

    def nested_carded(self, region: Region) -> list[Region]:
        """The carded regions directly inside this one, looking through sequences."""
        inner = (
            region.children
            + [a.body for a in region.arms]
            + [f.handler for f in region.failures]
        )

        def surface(r: Region) -> list[Region]:
            if r.kind == RegionKind.SEQUENCE:
                return [x for c in r.children for x in surface(c)]
            return [r] if r.kind not in UNCARDED else []

        return [x for r in inner for x in surface(r)]

    def region(self, region: Region, signature: str) -> NarrationRequest:
        return NarrationRequest(
            region_key(region.id),
            NarrationKind.REGION,
            {
                "kind": region.kind.value,
                "method": method_title(signature),
                "statements": [self.text(n) for n in region.node_ids],
                "target": (
                    method_title(region.target)
                    if region.kind == RegionKind.CALL
                    else region.target
                ),
            },
            [region_key(r.id) for r in self.nested_carded(region)],
        )

    def chapter(self, signature: str) -> NarrationRequest:
        tree = self.a.trees[signature]
        top = self.nested_carded(tree)
        return NarrationRequest(
            chapter_key(signature),
            NarrationKind.CHAPTER,
            {"method": method_title(signature), "signature": signature},
            [region_key(r.id) for r in top],
        )

    def arms(self, region: Region) -> list[dict[str, object]]:
        return [
            {
                "answer": a.category.value,
                "detail": a.detail,
                "firstStep": self.first_step(a.body),
            }
            for a in region.arms
        ]

    def decision(self, region: Region, signature: str) -> list[NarrationRequest]:
        node = region.node_ids[0]
        condition = self.a.nodes[node].get("source", "")
        common = {
            "method": method_title(signature),
            "condition": self.text(node),
            "arms": self.arms(region),
        }
        question = NarrationRequest(
            question_key(region.id), NarrationKind.QUESTION, common
        )
        answers = NarrationRequest(
            answers_key(region.id), NarrationKind.ANSWERS, common, [question.key]
        )
        table = decision_table(parse_condition(condition))
        operands = (
            [
                NarrationRequest(
                    operands_key(node),
                    NarrationKind.OPERANDS,
                    {"condition": self.text(node), "operands": table.operands},
                    [question.key],
                )
            ]
            if table.rows
            else []
        )
        return [question, answers] + operands

    def failures(self, region: Region, signature: str) -> list[NarrationRequest]:
        return [
            NarrationRequest(
                failure_key(region.id, f.catch_node),
                NarrationKind.FAILURE,
                {
                    "method": method_title(signature),
                    "exceptions": f.types,
                    "handler": [self.first_step(f.handler)],
                    "outcome": "ends" if f.ends else "rejoins",
                },
            )
            for f in region.failures
        ]

    def per_region(self, region: Region, signature: str) -> list[NarrationRequest]:
        carded = [self.region(region, signature)] if region.kind not in UNCARDED else []
        decision = (
            self.decision(region, signature)
            if region.kind == RegionKind.DECISION
            else []
        )
        outcome = (
            [
                NarrationRequest(
                    outcome_key(region.id),
                    NarrationKind.OUTCOME,
                    {
                        "method": method_title(signature),
                        "statement": self.text(region.node_ids[0]),
                    },
                )
            ]
            if region.kind == RegionKind.EXIT
            else []
        )
        return carded + decision + outcome + self.failures(region, signature)

    def systems(self) -> list[NarrationRequest]:
        targets = [
            r.target
            for tree in self.a.trees.values()
            for r in all_regions(tree)
            if r.kind == RegionKind.EXTERNAL
        ]
        return [
            NarrationRequest(
                system_key(t),
                NarrationKind.SYSTEM,
                {"signature": t, "type": owner(t).rsplit(".", 1)[-1]},
            )
            for t in dict.fromkeys(targets)
        ]

    def lanes(self) -> list[NarrationRequest]:
        packages = dict.fromkeys(package_of(s) for s in self.a.chapter_sigs)
        return [
            NarrationRequest(
                lane_key(p),
                NarrationKind.LANE,
                {
                    "package": p,
                    "classes": sorted(
                        {
                            owner(s).rsplit(".", 1)[-1]
                            for s in self.a.methods
                            if package_of(s) == p
                        }
                    ),
                },
            )
            for p in packages
        ]

    def all(self) -> list[NarrationRequest]:
        per_method = [
            r
            for s in self.a.chapter_sigs
            for region in all_regions(self.a.trees[s])
            for r in self.per_region(region, s)
        ]
        chapters = [self.chapter(s) for s in self.a.chapter_sigs]
        unique = {
            r.key: r for r in per_method + chapters + self.systems() + self.lanes()
        }
        return list(unique.values())


def build_requests(analysis: Analysis) -> list[NarrationRequest]:
    return _Collector(analysis).all()
