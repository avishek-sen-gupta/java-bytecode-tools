"""Tests for flow_explain.viewmodel on real src-xcfg output from the demo checkout app."""

import json
from pathlib import Path

from org.mojo.tools.flow_explain.narrator import LoremNarrator
from org.mojo.tools.flow_explain.viewmodel import ViewModel, VmRegion, build_view_model

FIXTURE = Path(__file__).parent / "fixtures" / "checkout_submit.json"
REPO = Path(__file__).parent.parent.parent
SUBMIT = "<com.example.checkout.web.CheckoutController: java.lang.String submit(java.lang.String,java.lang.String)>"
CHOOSE = "<com.example.checkout.pricing.ShippingPolicy: com.example.checkout.pricing.Delivery choose(com.example.checkout.orders.Order)>"


def read_lines(path: str) -> list[str]:
    return (REPO / path).read_text().splitlines()


def model() -> ViewModel:
    return build_view_model(
        json.loads(FIXTURE.read_text()),
        LoremNarrator(),
        read_lines,
        ["java.", "javax.", "jdk."],
    )


def regions(region: VmRegion) -> list[VmRegion]:
    nested = [r for c in region["children"] for r in regions(c)] + [
        r for a in region["arms"] for r in regions(a["body"])
    ]
    return (
        [region]
        + nested
        + [r for f in region["failures"] for r in regions(f["handler"])]
    )


def test_chapters_are_the_significant_methods_titled_class_dot_method():
    vm = model()

    assert vm["root"] == SUBMIT
    assert sorted(c["title"] for c in vm["chapters"].values()) == [
        "CheckoutController.submit",
        "InventoryService.release",
        "InventoryService.reserve",
        "Notifier.sendReceipt",
        "OrderService.confirm",
        "OrderService.find",
        "PaymentService.charge",
        "ShippingPolicy.choose",
    ]


def test_spine_reads_the_root_flow_as_stations_with_exit_branches():
    stations = model()["spine"]

    assert [(s["kind"], s["label"]) for s in stations if s["kind"] != "junction"] == [
        ("chapter", "OrderService.find"),
        ("chapter", "InventoryService.reserve"),
        ("chapter", "ShippingPolicy.choose"),
        ("chapter", "PaymentService.charge"),
        ("chapter", "OrderService.confirm"),
        ("chapter", "Notifier.sendReceipt"),
        ("end", 'return "CONFIRMED";'),
    ]
    junctions = [s for s in stations if s["kind"] == "junction"]
    assert [
        [(b["label"], b["text"], b["tone"]) for b in j["branches"]] for j in junctions
    ] == [
        [("Yes", 'return "NOT_FOUND";', "exit")],
        [("Yes", "InventoryService.release", "exit")],
    ]
    charge = next(s for s in stations if s["label"] == "PaymentService.charge")
    assert [(b["label"], b["tone"]) for b in charge["branches"]] == [
        ("If it fails", "failure")
    ]


def test_every_explained_region_has_a_card_with_source_evidence():
    vm = model()
    trees = [c["flow"] for c in vm["chapters"].values()]
    shown = [
        r
        for t in trees
        for r in regions(t)
        if r["kind"] not in ("sequence", "exit", "always")
    ]
    markers = [r for t in trees for r in regions(t) if r["kind"] in ("exit", "always")]

    assert shown and all(r["card"] in vm["cards"] for r in shown)
    assert markers and all(r["card"] == "" for r in markers)
    assert len(vm["cards"]) == len(shown)
    card = vm["cards"][shown[0]["card"]]
    assert card["span"]["file"].endswith("CheckoutController.java")
    assert card["source"] and all(
        line["text"] == read_lines(card["span"]["path"])[line["line"] - 1]
        for line in card["source"]
    )
    assert any(line["hit"] for line in card["source"])


def test_compound_decision_carries_a_computed_table():
    vm = model()
    rules = [r for r in vm["rules"] if r["table"]["rows"]]

    assert [r["method"] for r in rules] == [
        "CheckoutController.submit",
        "OrderService.find",
        "ShippingPolicy.choose",
    ]
    gold = rules[2]["table"]
    assert gold["operandSources"] == [
        "order.customer().isGold()",
        "order.total() > GOLD_EXPRESS_THRESHOLD",
        "order.hasManualOverride()",
    ]
    assert [(r["cells"], r["outcome"]) for r in gold["rows"]] == [
        (["yes", "yes", "any"], "Yes"),
        (["no", "any", "no"], "No"),
        (["any", "no", "no"], "No"),
        (["any", "any", "yes"], "Yes"),
    ]


def test_lanes_follow_packages_and_outside_systems_in_order_of_appearance():
    lanes = model()["lanes"]

    assert [(l["id"], l["outside"]) for l in lanes["lanes"]] == [
        ("com.example.checkout.web", False),
        ("com.example.checkout.orders", False),
        ("com.example.checkout.inventory", False),
        ("com.example.checkout.pricing", False),
        ("com.example.checkout.payments", False),
        ("outside:com.example.checkout.payments.PaymentGateway", True),
        ("com.example.checkout.notify", False),
        ("outside:com.example.checkout.notify.MailClient", True),
    ]
    decisions = [e for e in lanes["events"] if e["kind"] == "decision"]
    assert [e["lane"] for e in decisions][:2] == [
        "com.example.checkout.orders",
        "com.example.checkout.web",
    ]
    assert all(e["lane"] in {l["id"] for l in lanes["lanes"]} for e in lanes["events"])


def test_view_model_is_deterministic_json():
    assert json.dumps(model(), sort_keys=True) == json.dumps(model(), sort_keys=True)
