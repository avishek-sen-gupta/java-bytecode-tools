"""Tests for flow_explain.requests: what the narration stage has to ask the model for."""

import json
from collections import Counter
from dataclasses import replace
from pathlib import Path

from org.mojo.tools.flow_explain.analysis import analyse
from org.mojo.tools.flow_explain.requests import (
    NarrationKind,
    build_requests,
    input_hash,
    levels,
)

FIXTURE = Path(__file__).parent / "fixtures" / "checkout_submit.json"
SUBMIT = "<com.example.checkout.web.CheckoutController: java.lang.String submit(java.lang.String,java.lang.String)>"
HIDDEN = ["java.", "javax.", "jdk."]


def requests():
    return build_requests(analyse(json.loads(FIXTURE.read_text()), HIDDEN))


def test_one_request_per_item_of_every_kind():
    counts = Counter(r.kind for r in requests())

    assert counts == {
        NarrationKind.REGION: 30,
        NarrationKind.CHAPTER: 8,
        NarrationKind.QUESTION: 9,
        NarrationKind.ANSWERS: 9,
        NarrationKind.OPERANDS: 3,
        NarrationKind.SYSTEM: 2,
        NarrationKind.OUTCOME: 13,
        NarrationKind.FAILURE: 1,
        NarrationKind.LANE: 6,
    }
    keys = [r.key for r in requests()]
    assert len(keys) == len(set(keys))
    assert f"chapter:{SUBMIT}" in keys
    assert (
        "system:<com.example.checkout.payments.PaymentGateway: com.example.checkout.payments.Receipt charge(java.lang.String,long)>"
        in keys
    )


def test_parents_depend_on_nested_summaries_and_answers_on_their_question():
    by_key = {r.key: r for r in requests()}
    loop = by_key["region:loop:m1:n3"]
    answers = by_key["answers:decision:m0:n3"]

    assert loop.depends_on == ["region:decision:m1:n4"]
    assert set(by_key["region:decision:m1:n4"].depends_on) == {
        "region:action:m1:n5",
        "region:action:m1:n6",
    }
    assert answers.depends_on == ["question:decision:m0:n3"]
    assert answers.inputs["arms"] == [
        {"answer": "true", "detail": "", "firstStep": 'return "NOT_FOUND";'},
        {"answer": "false", "detail": "", "firstStep": ""},
    ]
    assert all(d in by_key for r in by_key.values() for d in r.depends_on)


def test_levels_put_every_request_after_its_dependencies():
    ordered = levels(requests())
    position = {r.key: i for i, level in enumerate(ordered) for r in level}

    assert sum(len(level) for level in ordered) == len(requests())
    assert all(
        position[d] < position[r.key]
        for level in ordered
        for r in level
        for d in r.depends_on
    )
    assert (
        position["region:loop:m1:n3"]
        > position["region:decision:m1:n4"]
        > position["region:action:m1:n5"]
    )


def test_the_hash_moves_with_inputs_prompt_model_and_dependency_text():
    request = next(r for r in requests() if r.key == "region:loop:m1:n3")
    deps = {"region:decision:m1:n4": {"text": "Checks stock."}}
    base = input_hash(request, 1, "m", deps)

    assert base == input_hash(request, 1, "m", deps)
    assert base != input_hash(
        replace(request, inputs={**request.inputs, "method": "X.y"}), 1, "m", deps
    )
    assert base != input_hash(request, 2, "m", deps)
    assert base != input_hash(request, 1, "other", deps)
    assert base != input_hash(
        request, 1, "m", {"region:decision:m1:n4": {"text": "Changed."}}
    )
