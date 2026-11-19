import json
from fractions import Fraction
from pathlib import Path

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, precondition, rule

from experiments.ce02.mutations import cases
from experiments.ce02.oracle import Ledger, audit


@pytest.mark.parametrize(
    "name, run, expected", list(cases()), ids=[case[0] for case in cases()]
)
def test_mutations_and_controls(name, run, expected):
    assert audit(run)["status"] == expected, name


def test_cancel_ack_with_retained_fill_fields_does_not_book_a_fill():
    run = next(cases())[1]
    ack = next(row for row in run["records"] if row["kind"] == "cancel_ack")
    ack.update(qty="3", price="100", fee="0.30", id="f1")
    assert audit(run)["status"] == "PASS"


def fill(key, side, size, price, fee, fill_id):
    return {
        "kind": "fill",
        "order": key,
        "id": fill_id,
        "side": side,
        "qty": size,
        "price": price,
        "fee": fee,
    }


def test_multiplier_changes_cash_and_pnl_but_not_position():
    ledger = Ledger("2")
    for key, side, price in (("buy", 1, 100), ("sell", -1, 110)):
        ledger.apply({"kind": "submit", "order": key, "qty": 3, "side": side})
        ledger.apply(fill(key, side, 3, price, 1, key))
    assert ledger.metrics() == {
        "position": 0,
        "gross_flow": 60,
        "fees": 2,
        "realized_gross": 60,
        "realized_net": 58,
    }


@settings(max_examples=100, derandomize=True, database=None)
@given(
    side=st.sampled_from([-1, 1]),
    a=st.integers(1, 50),
    b=st.integers(1, 50),
    price=st.integers(1, 500),
    opening=st.integers(1, 75),
)
def test_split_and_aggregate_are_equivalent_with_fixed_price_and_proportional_fee(
    side, a, b, price, opening
):
    def closed_or_reversed(parts):
        ledger = Ledger("1")
        for key, direction, total in (("open", -side, opening), ("test", side, a + b)):
            ledger.apply(
                {"kind": "submit", "order": key, "side": direction, "qty": total}
            )
        ledger.apply(
            fill("open", -side, opening, price + 1, Fraction(opening, 100), "opening")
        )
        for i, qty in enumerate(parts):
            ledger.apply(
                fill("test", side, qty, price, Fraction(qty * price, 1000), str(i))
            )
        return ledger.metrics(), ledger.basis, ledger.order_states()

    assert closed_or_reversed([a, b]) == closed_or_reversed([a + b])


class AccountingMachine(RuleBasedStateMachine):
    def __init__(self):
        super().__init__()
        self.ledger = Ledger("1")
        self.model = {}
        self.next_fill = 0
        self.signed = self.cash = self.fees = Fraction(0)

    @rule(side=st.sampled_from([1, -1]), qty=st.integers(1, 25))
    def submit(self, side, qty):
        key = str(len(self.model))
        self.model[key] = [side, qty, 0, "SUBMITTED", False]
        self.ledger.apply({"kind": "submit", "order": key, "side": side, "qty": qty})

    @precondition(
        lambda self: any(row[3] == "SUBMITTED" for row in self.model.values())
    )
    @rule(data=st.data(), rejected=st.booleans())
    def acknowledge_submission(self, data, rejected):
        key = data.draw(
            st.sampled_from(
                [k for k, row in self.model.items() if row[3] == "SUBMITTED"]
            )
        )
        self.ledger.apply({"kind": "reject" if rejected else "accept", "order": key})
        self.model[key][3] = "REJECTED" if rejected else "OPEN"

    @precondition(
        lambda self: any(
            row[3] in {"OPEN", "PARTIAL", "SUBMITTED"} for row in self.model.values()
        )
    )
    @rule(data=st.data(), price=st.integers(1, 500))
    def execute(self, data, price):
        key = data.draw(
            st.sampled_from(
                [
                    k
                    for k, row in self.model.items()
                    if row[3] in {"OPEN", "PARTIAL", "SUBMITTED"}
                ]
            )
        )
        row = self.model[key]
        side, total, consumed, _, _ = row
        qty = data.draw(st.integers(1, total - consumed))
        fee = Fraction(qty * price, 1000)
        self.ledger.apply(fill(key, side, qty, price, fee, str(self.next_fill)))
        self.next_fill += 1
        row[2] += qty
        row[3] = "FILLED" if row[2] == total else "PARTIAL"
        self.signed += side * qty
        self.cash -= side * qty * price
        self.fees += fee

    @precondition(
        lambda self: any(
            row[3] in {"OPEN", "PARTIAL"} and not row[4] for row in self.model.values()
        )
    )
    @rule(data=st.data())
    def request_cancel(self, data):
        key = data.draw(
            st.sampled_from(
                [
                    k
                    for k, row in self.model.items()
                    if row[3] in {"OPEN", "PARTIAL"} and not row[4]
                ]
            )
        )
        self.ledger.apply({"kind": "cancel_request", "order": key})
        self.model[key][4] = True

    @precondition(lambda self: any(row[4] for row in self.model.values()))
    @rule(data=st.data(), exchange_accepts=st.booleans())
    def respond_to_cancel(self, data, exchange_accepts):
        key = data.draw(st.sampled_from([k for k, row in self.model.items() if row[4]]))
        row = self.model[key]
        canceled = exchange_accepts and row[3] != "FILLED"
        self.ledger.apply(
            {"kind": "cancel_ack" if canceled else "cancel_reject", "order": key}
        )
        row[4] = False
        if canceled:
            row[3] = "CANCELED"

    @invariant()
    def balances_and_lifecycle_match(self):
        metrics = self.ledger.metrics()
        assert [metrics[k] for k in ("position", "gross_flow", "fees")] == [
            self.signed,
            self.cash,
            self.fees,
        ]
        assert self.ledger.order_states() == {
            key: {"state": row[3], "executed": str(row[2])}
            for key, row in self.model.items()
        }
        # Cash plus the signed carrying value equals gross realized PnL.
        sign = 1 if self.signed > 0 else -1
        assert metrics["realized_gross"] == self.cash + sign * self.ledger.basis
        assert metrics["realized_net"] == metrics["realized_gross"] - self.fees


TestStatefulAccounting = AccountingMachine.TestCase
TestStatefulAccounting.settings = settings(
    max_examples=100, stateful_step_count=35, derandomize=True, database=None
)


def test_captured_engine_evidence():
    evidence = Path(__file__).with_name("evidence")
    hft = json.loads((evidence / "hftbacktest.json").read_text(encoding="utf-8"))[
        "runs"
    ]
    nt = json.loads((evidence / "nautilustrader.json").read_text(encoding="utf-8"))[
        "runs"
    ]
    assert {k: audit(v)["status"] for k, v in hft.items()} == {
        "coincident_responses": "INCONCLUSIVE",
        "partial_cancel": "FAIL",
        "reversal": "INCONCLUSIVE",
        "round_trip": "INCONCLUSIVE",
    }
    collapsed = hft["coincident_responses"]["response_samples"][-1]
    assert (collapsed["leaves"], collapsed["last_qty"]) == ("0", "15")
    assert audit(hft["reversal"])["snapshots"][-1]["position"] == "-1"
    assert audit(hft["round_trip"])["unavailable"] == ["realized_gross", "realized_net"]
    assert {k: audit(v)["status"] for k, v in nt.items()} == {
        "partial_cancel": "PASS",
        "post_only_rejection": "PASS",
        "round_trip": "PASS",
    }
    pnl = audit(nt["round_trip"])["snapshots"][-1]
    assert Fraction(pnl["realized_gross"]) == 16 and Fraction(
        pnl["realized_net"]
    ) == Fraction("15.58")
