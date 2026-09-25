"""Page assembly from stored narration: every text comes from the JSONL written by flow-narrate.

An item is current when its stored hash matches the hash of its inputs today (with the stored text
of what it depends on). Anything missing or stale shows a marked placeholder and is counted.
"""

from typing import Literal

from org.mojo.tools.flow_explain.narrator import NarrationStatus
from org.mojo.tools.flow_explain.prompts import PROMPT_VERSIONS
from org.mojo.tools.flow_explain.requests import (
    NarrationRequest,
    answers_key,
    chapter_key,
    failure_key,
    input_hash,
    lane_key,
    operands_key,
    outcome_key,
    question_key,
    region_key,
    system_key,
)
from org.mojo.tools.flow_explain.runner import NarrationRecord

NOT_NARRATED = "⟨not narrated⟩ "

type State = Literal["narrated", "missing", "stale"]


class JsonlNarrator:
    def __init__(
        self, requests: list[NarrationRequest], records: dict[str, NarrationRecord]
    ):
        self.records = records
        outputs = {k: r["output"] for k, r in records.items()}

        def state(request: NarrationRequest) -> State:
            record = records.get(request.key)
            if not record:
                return "missing"
            expected = input_hash(
                request,
                PROMPT_VERSIONS[request.kind],
                record["model"],
                {d: outputs.get(d, {}) for d in request.depends_on},
            )
            return "narrated" if expected == record["inputHash"] else "stale"

        self.states: dict[str, State] = {r.key: state(r) for r in requests}

    def _output(self, key: str) -> dict[str, object]:
        return self.records[key]["output"] if self.states.get(key) == "narrated" else {}

    def _text(self, key: str, fallback: str) -> str:
        text = self._output(key).get("text", "")
        return text if isinstance(text, str) and text else NOT_NARRATED + fallback

    def region_summary(self, region_id: str, fallback: str) -> str:
        return self._text(region_key(region_id), fallback)

    def chapter_summary(self, signature: str, fallback: str) -> str:
        return self._text(chapter_key(signature), fallback)

    def question(self, region_id: str, fallback: str) -> str:
        return self._text(question_key(region_id), fallback)

    def answer_name(self, region_id: str, arm: int, fallback: str) -> str:
        answers = self._output(answers_key(region_id)).get("answers", {})
        name = answers.get(str(arm), "") if isinstance(answers, dict) else ""
        return name if name else NOT_NARRATED + fallback

    def operand_names(self, node_id: str, fallback: list[str]) -> list[str]:
        names = self._output(operands_key(node_id)).get("names", [])
        if isinstance(names, list) and len(names) == len(fallback):
            return [str(n) for n in names]
        return [NOT_NARRATED + f for f in fallback]

    def system_name(self, signature: str, fallback: str) -> str:
        return self._text(system_key(signature), fallback)

    def outcome_name(self, region_id: str, fallback: str) -> str:
        return self._text(outcome_key(region_id), fallback)

    def failure_label(self, region_id: str, catch_node: str, fallback: str) -> str:
        return self._text(failure_key(region_id, catch_node), fallback)

    def lane_name(self, package: str, fallback: str) -> str:
        return self._text(lane_key(package), fallback)

    def status(self) -> NarrationStatus:
        states = list(self.states.values())
        return {
            "source": "jsonl",
            "narrated": states.count("narrated"),
            "missing": states.count("missing"),
            "stale": states.count("stale"),
        }
