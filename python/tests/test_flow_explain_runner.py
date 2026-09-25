"""Tests for the narration stage: prompts, completers and the runner. No test calls a real model."""

import json
import logging

import pytest

from org.mojo.tools.flow_explain.completers import Completion, Expected, LoremCompleter
from org.mojo.tools.flow_explain.prompts import parse_output
from org.mojo.tools.flow_explain.requests import NarrationKind, NarrationRequest
from org.mojo.tools.flow_explain.runner import load_records, run, write_records

LEAF = NarrationRequest("region:a", NarrationKind.REGION, {"statements": ["a();"]})
PARENT = NarrationRequest(
    "region:p", NarrationKind.REGION, {"statements": ["if (x)"]}, ["region:a"]
)
DECISION = NarrationRequest(
    "answers:d",
    NarrationKind.ANSWERS,
    {"arms": [{"answer": "true"}, {"answer": "false"}]},
    [],
)


class Scripted:
    """Replies from a script per key fragment; records every prompt it was sent."""

    def __init__(self, replies: dict[str, list[str]]):
        self.replies = {k: list(v) for k, v in replies.items()}
        self.prompts: list[str] = []

    def complete(self, system: str, user: str, expected: Expected) -> Completion:
        self.prompts.append(user)
        key = next(k for k in self.replies if k in user)
        return Completion(self.replies[key].pop(0), 10, 5)


class Clock:
    def __init__(self):
        self.now = 0.0

    def __call__(self) -> float:
        self.now += 3.0
        return self.now


def test_outputs_must_match_the_kind_shape():
    assert parse_output(
        NarrationKind.REGION,
        '```json\n{"text": "Checks stock."}\n```',
        Expected(NarrationKind.REGION),
    ) == {"text": "Checks stock."}
    assert parse_output(
        NarrationKind.ANSWERS,
        '{"answers": {"0": "In stock", "1": "Short"}}',
        Expected(NarrationKind.ANSWERS, arms=2),
    ) == {"answers": {"0": "In stock", "1": "Short"}}
    for bad, expected in [
        ('{"text": ""}', Expected(NarrationKind.REGION)),
        ("not json", Expected(NarrationKind.REGION)),
        ('{"answers": {"0": "Yes"}}', Expected(NarrationKind.ANSWERS, arms=2)),
        ('{"names": ["a"]}', Expected(NarrationKind.OPERANDS, operands=2)),
    ]:
        with pytest.raises(ValueError):
            parse_output(expected.kind, bad, expected)


def test_lorem_completer_always_satisfies_the_shape():
    lorem = LoremCompleter()
    for expected in [
        Expected(NarrationKind.CHAPTER),
        Expected(NarrationKind.ANSWERS, arms=3),
        Expected(NarrationKind.OPERANDS, operands=2),
    ]:
        reply = lorem.complete("s", "u", expected)
        assert parse_output(expected.kind, reply.text, expected)


def test_runs_bottom_up_feeding_children_into_parents_and_appends_each_record(tmp_path):
    completer = Scripted(
        {"a();": ['{"text": "Leaf."}'], "if (x)": ['{"text": "Parent."}']}
    )
    appended: list[dict] = []

    report = run([PARENT, LEAF], completer, "m", {}, appended.append, 2, Clock())

    assert [r["key"] for r in appended] == ["region:a", "region:p"]
    assert "Leaf." in completer.prompts[1]
    assert (report.called, report.reused, report.failed) == (2, 0, [])
    assert (report.input_tokens, report.output_tokens) == (20, 10)


def test_unchanged_items_are_reused_and_changed_children_make_parents_stale():
    first: list[dict] = []
    run(
        [PARENT, LEAF],
        Scripted({"a();": ['{"text": "Leaf."}'], "if (x)": ['{"text": "Parent."}']}),
        "m",
        {},
        first.append,
        1,
        Clock(),
    )
    existing = {r["key"]: r for r in first}

    again: list[dict] = []
    same = run([PARENT, LEAF], Scripted({}), "m", existing, again.append, 1, Clock())
    changed_leaf = NarrationRequest(
        "region:a", NarrationKind.REGION, {"statements": ["b();"]}
    )
    rerun = Scripted(
        {"b();": ['{"text": "New leaf."}'], "if (x)": ['{"text": "New parent."}']}
    )
    changed = run(
        [PARENT, changed_leaf], rerun, "m", existing, again.append, 1, Clock()
    )

    assert (same.called, same.reused) == (0, 2)
    assert (changed.called, changed.reused) == (2, 0)
    assert [r["output"]["text"] for r in again] == ["New leaf.", "New parent."]


def test_invalid_replies_are_retried_once_then_recorded_as_failures(caplog):
    flaky = Scripted({"a();": ["oops", '{"text": "Leaf."}'], "true": ["bad", "worse"]})
    appended: list[dict] = []

    with caplog.at_level(logging.INFO, logger="flow-narrate"):
        report = run([LEAF, DECISION], flaky, "m", {}, appended.append, 1, Clock())

    assert [r["key"] for r in appended] == ["region:a"]
    assert [k for k, _ in report.failed] == ["answers:d"]
    messages = [r.getMessage() for r in caplog.records]
    assert any(
        m.startswith("level 1/1 · 2 requests · 0 cached · 2 to call") for m in messages
    )
    assert any("FAILED answers:d" in m for m in messages)
    assert any(m.startswith("2/2 · 1 failed") for m in messages)
    assert any(m.startswith("done · 2 called · 0 reused · 1 failed") for m in messages)


def test_records_round_trip_keeping_the_latest_per_key_sorted(tmp_path):
    path = tmp_path / "n.jsonl"
    old = {
        "key": "b",
        "kind": "lane",
        "inputHash": "1",
        "promptVersion": 1,
        "model": "m",
        "output": {"text": "old"},
    }
    new = {**old, "inputHash": "2", "output": {"text": "new"}}
    path.write_text(
        "\n".join(json.dumps(r) for r in [old, {**old, "key": "a"}, new]) + "\n"
    )

    records = load_records(path)
    write_records(path, records)

    assert records["b"]["output"] == {"text": "new"}
    assert [json.loads(line)["key"] for line in path.read_text().splitlines()] == [
        "a",
        "b",
    ]
