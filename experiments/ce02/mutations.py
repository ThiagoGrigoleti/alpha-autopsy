"""Controlled mutations with unchanged external checkpoints unless stated."""

import json
from copy import deepcopy
from pathlib import Path


def cases():
    baseline = json.loads(
        Path(__file__).with_name("oracle-fixture.json").read_text(encoding="utf-8")
    )
    yield "correct_control", baseline, "PASS"
    for name, key, value in (
        ("incorrect_quantity", "qty", "2"),
        ("inverted_side", "side", -1),
        ("modified_price", "price", "101"),
        ("omitted_fee", "fee", "0"),
    ):
        run = deepcopy(baseline)
        next(event for event in run["records"] if event["kind"] == "fill")[key] = value
        yield name, run, "FAIL"

    run = deepcopy(baseline)
    run["records"].insert(3, dict(run["records"][2]))
    yield "duplicated_fill", run, "FAIL"

    run = deepcopy(baseline)
    current = run["records"][-1]["actual"]
    prior = next(r["actual"] for r in run["records"] if r.get("id") == "reversed")
    for field in ("position", "gross_flow", "fees", "realized_gross", "realized_net"):
        current[field] = prior[field]
    yield "missing_accounting_application", run, "FAIL"

    run = deepcopy(baseline)
    run["records"].pop()
    yield "missing_accounting_checkpoint", run, "INCONCLUSIVE"

    run = deepcopy(baseline)
    run["records"].pop(2)
    run["coverage"] = ["Source marked a response interval as incomplete"]
    yield "unobserved_fill", run, "INCONCLUSIVE"

    run = deepcopy(baseline)
    del next(event for event in run["records"] if event["kind"] == "fill")["fee"]
    yield "fee_field_unavailable", run, "INCONCLUSIVE"

    run = deepcopy(baseline)
    next(event for event in run["records"] if event["kind"] == "fill")["currency"] = (
        "OTHER"
    )
    yield "mixed_currency", run, "INCOMPARABLE"

    run = deepcopy(baseline)
    records = run["records"]
    records.insert(
        5, {**records[2], "ts_ns": 5, "event_ns": 5, "id": "late", "qty": "1"}
    )
    yield "fill_after_cancel_ack", run, "FAIL"
