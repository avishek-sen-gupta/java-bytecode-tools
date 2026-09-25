"""Tests for assembling a page from stored narration (JsonlNarrator)."""

import json
from pathlib import Path

from org.mojo.tools.flow_explain.analysis import analyse
from org.mojo.tools.flow_explain.completers import LoremCompleter
from org.mojo.tools.flow_explain.jsonl_narrator import NOT_NARRATED, JsonlNarrator
from org.mojo.tools.flow_explain.requests import build_requests
from org.mojo.tools.flow_explain.runner import NarrationRecord, run
from org.mojo.tools.flow_explain.viewmodel import ViewModel, build_view_model

FIXTURE = Path(__file__).parent / "fixtures" / "checkout_submit.json"
REPO = Path(__file__).parent.parent.parent
HIDDEN = ["java.", "javax.", "jdk."]


def graph() -> dict:
    return json.loads(FIXTURE.read_text())


def narrate() -> dict[str, NarrationRecord]:
    records: list[NarrationRecord] = []
    run(
        build_requests(analyse(graph(), HIDDEN)),
        LoremCompleter(),
        "m",
        {},
        records.append,
        4,
    )
    return {r["key"]: r for r in records}


def page(records: dict[str, NarrationRecord]) -> ViewModel:
    narrator = JsonlNarrator(build_requests(analyse(graph(), HIDDEN)), records)
    return build_view_model(
        graph(), narrator, lambda p: (REPO / p).read_text().splitlines(), HIDDEN
    )


def shown_text(vm: ViewModel) -> str:
    return json.dumps(vm, ensure_ascii=False)


def test_a_fully_narrated_page_uses_the_stored_text_everywhere():
    records = narrate()
    vm = page(records)
    lane = records["lane:com.example.checkout.payments"]["output"]["text"]
    answers = records["answers:decision:m0:n3"]["output"]["answers"]
    outcome = records["outcome:exit:m0:n16"]["output"]["text"]

    assert NOT_NARRATED not in shown_text(vm)
    assert vm["narration"] == {
        "source": "jsonl",
        "narrated": len(records),
        "missing": 0,
        "stale": 0,
    }
    assert lane in [l["label"] for l in vm["lanes"]["lanes"]]
    assert [
        a["label"] for a in vm["chapters"][vm["root"]]["flow"]["children"][1]["arms"]
    ] == [answers["0"], answers["1"]]
    assert vm["spine"][-1]["label"] == outcome


def test_missing_items_show_a_marked_placeholder_and_are_counted():
    records = narrate()
    del records["region:call:m0:n2"]
    del records[
        "system:<com.example.checkout.payments.PaymentGateway: com.example.checkout.payments.Receipt charge(java.lang.String,long)>"
    ]

    vm = page(records)

    assert vm["cards"]["call:m0:n2"]["text"].startswith(NOT_NARRATED)
    assert vm["narration"]["missing"] == 2
    assert any(
        l["label"].startswith(NOT_NARRATED)
        for l in vm["lanes"]["lanes"]
        if l["outside"]
    )


def test_changed_text_of_a_child_makes_its_parent_stale():
    records = narrate()
    child = records["region:action:m1:n5"]
    records["region:action:m1:n5"] = {**child, "output": {"text": "Edited by hand."}}

    vm = page(records)

    assert vm["cards"]["action:m1:n5"]["text"] == "Edited by hand."
    assert vm["cards"]["decision:m1:n4"]["text"].startswith(NOT_NARRATED)
    assert vm["narration"]["stale"] == 1
