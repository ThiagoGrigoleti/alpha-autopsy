import json
from decimal import Decimal
from pathlib import Path

import pytest

from experiments.ce01.evaluate import reconcile

EVIDENCE = Path(__file__).with_name("evidence")


def load(name):
    return json.loads((EVIDENCE / name).read_text(encoding="utf-8"))


@pytest.mark.parametrize(
    ("engine", "case", "status"),
    [
        ("hftbacktest", "split", "FAIL"),
        ("hftbacktest", "full_trade", "PASS"),
        ("hftbacktest", "full_cross", "PASS"),
        ("nautilustrader", "split", "PASS"),
        ("nautilustrader", "full_cross", "PASS"),
    ],
)
def test_captured_case(engine, case, status):
    trace = load(f"{engine}.json")
    assert reconcile(trace["config"], trace["runs"][case])["status"] == status


def test_hftbacktest_diagnosis_uses_each_fill_and_reports_the_native_delta():
    trace = load("hftbacktest.json")
    run = trace["runs"]["split"]
    assert [Decimal(event["quantity"]) for event in run["fills"]] == [5, 15]
    failure = reconcile(trace["config"], run)
    assert len(failure["findings"]) == 6
    assert [
        (x["expected"], x["actual"])
        for x in failure["findings"]
        if x["field"] == "position"
    ] == [
        ("5", "0"),
        ("20", "15"),
    ]
    assert run["native_report"]["rows"][-1]["position"] == "15"


def test_nautilus_native_fill_report_matches_callback_ledger():
    run = load("nautilustrader.json")["runs"]["split"]
    for event, row in zip(run["fills"], run["native_report"]["rows"], strict=True):
        assert event["event_ns"] == row["event_ns"]
        for key in ("price", "quantity"):
            assert Decimal(event[key]) == Decimal(row[key])
        fee, currency = row["commission"].split()
        assert Decimal(event["fee"]) == Decimal(fee)
        assert currency == event["fee_currency"] == "USDT"


def test_mutating_only_nautilus_native_balance_is_detected_without_another_engine():
    trace = load("nautilustrader.json")
    run = trace["runs"]["split"]
    run["checkpoints"][-1]["balance"] = str(
        Decimal(run["checkpoints"][-1]["balance"]) + 1
    )
    result = reconcile(trace["config"], run)
    assert result["status"] == "FAIL"
    assert [item["field"] for item in result["findings"]] == ["balance"]


def test_apparently_correct_final_state_without_trace_coverage_is_inconclusive():
    trace = load("nautilustrader.json")
    run = trace["runs"]["split"]
    run["coverage_issues"] = ["Missing intermediate observations"]
    assert reconcile(trace["config"], run)["status"] == "INCONCLUSIVE"
    run["coverage_issues"].clear()
    run["fills"][0]["observed_ns"] = run["fills"][0]["event_ns"] - 1
    assert reconcile(trace["config"], run)["status"] == "INCONCLUSIVE"


def test_unsupported_ledger_and_different_matching_are_incomparable():
    trace = load("nautilustrader.json")
    trace["config"]["balance_basis"] = "mark_to_market_equity"
    assert (
        reconcile(trace["config"], trace["runs"]["split"])["status"] == "INCOMPARABLE"
    )
    assert load("verdicts.json")["matching_comparison"]["status"] == "INCOMPARABLE"


def test_fee_in_a_different_currency_is_incomparable():
    trace = load("nautilustrader.json")
    run = trace["runs"]["split"]
    run["fills"][0]["fee_currency"] = "BTC"
    assert reconcile(trace["config"], run)["status"] == "INCOMPARABLE"
