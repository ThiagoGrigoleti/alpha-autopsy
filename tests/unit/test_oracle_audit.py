"""Adversarial oracle audit tests and hand-derived analytical controls (M3.1).

Anchors BOTH the production verifier (`rift.conformance.verify_run`) and the
structurally independent lot-pool reference oracle (`tests.reference.reference_oracle`)
against hand-derived exact rational scenarios, the full 9-state order FSM matrix,
tolerance boundaries, historical engine evidence, and audit edge cases.
"""

from __future__ import annotations

import ast
import json
from decimal import Decimal
from fractions import Fraction
from pathlib import Path

import pytest

from experiments.ce02.mutations import cases as ce02_cases
from experiments.ce03.run import mutations as ce03_mutations
from rift.conformance import verify_capture, verify_run
from tests.reference.reference_oracle import (
    LIFECYCLE_TABLE,
    ReferenceState,
    RefViolation,
    apply_event,
    evaluate_run,
)

ROOT = Path(__file__).resolve().parents[2]
REF_ORACLE_PATH = ROOT / "tests/reference/reference_oracle.py"


def _make_run(records, checkpoints, *, multiplier="1", currency="USD", **extra):
    return {
        "basis": "linear_average_cost",
        "multiplier": multiplier,
        "currency": currency,
        "coverage": [],
        "checkpoints": checkpoints,
        "records": records,
        **extra,
    }


def _assert_both_agree(run, expected_status, *, expected_snapshots=None):
    prod = verify_run(run)
    ref = evaluate_run(run)
    assert prod["status"] == expected_status, f"prod={prod}"
    assert ref["status"] == expected_status, f"ref={ref}"
    if "snapshots" in prod or "snapshots" in ref:
        assert prod.get("snapshots") == ref.get("snapshots")
    if "findings" in prod or "findings" in ref:
        assert prod.get("findings") == ref.get("findings")
    if "unavailable" in prod or "unavailable" in ref:
        assert prod.get("unavailable") == ref.get("unavailable")
    if expected_snapshots is not None:
        assert prod["snapshots"] == expected_snapshots
    return prod, ref


# ---------------------------------------------------------------------------
# 1. Independence verification (static AST import isolation)
# ---------------------------------------------------------------------------


def test_reference_oracle_has_zero_production_or_experiment_imports():
    tree = ast.parse(REF_ORACLE_PATH.read_text(encoding="utf-8"))
    forbidden = ("rift", "experiments")
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert not alias.name.startswith(forbidden), alias.name
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert not node.module.startswith(forbidden), node.module


# ---------------------------------------------------------------------------
# 2. Hand-derived analytical controls
# ---------------------------------------------------------------------------


def test_analytical_multistep_weighted_average_add_partial_reversal_flatten():
    """Hand-derived 6-fill sequence with open, add, partial close, add, reverse, flatten.

    Step 1: Buy  2 @ 100, fee 0.50 -> pos=+2, avg=100, basis=200, flow=-200, pnl=0
    Step 2: Buy  3 @ 120, fee 0.75 -> pos=+5, avg=112, basis=560, flow=-560, pnl=0
    Step 3: Sell 2 @ 130, fee 0.25 -> close 2 @ avg 112 -> pnl=+36, pos=+3, basis=336, flow=-300
    Step 4: Buy  2 @ 102, fee 0.10 -> pos=+5, basis=540, avg=108, flow=-504, pnl=+36
    Step 5: Sell 8 @ 110, fee 0.40 -> close 5 @ 108 (+10 -> pnl=+46), open -3 @ 110, basis=330, flow=+376
    Step 6: Buy  3 @ 100, fee 0.00 -> close -3 @ 110 (+30 -> pnl=+76), pos=0, basis=0, flow=+76
    Total fees = 2.00 -> final realized_net = 74.00.
    """
    records = [
        {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "2"},
        {
            "kind": "fill",
            "order": "o1",
            "id": "f1",
            "ts_ns": 2,
            "event_ns": 2,
            "side": 1,
            "qty": "2",
            "price": "100",
            "fee": "0.50",
            "currency": "USD",
        },
        {"kind": "submit", "order": "o2", "ts_ns": 3, "side": 1, "qty": "3"},
        {
            "kind": "fill",
            "order": "o2",
            "id": "f2",
            "ts_ns": 4,
            "event_ns": 4,
            "side": 1,
            "qty": "3",
            "price": "120",
            "fee": "0.75",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "added",
            "ts_ns": 5,
            "actual": {
                "position": "5",
                "gross_flow": "-560",
                "fees": "1.25",
                "realized_gross": "0",
                "realized_net": "-1.25",
                "orders": {
                    "o1": {"state": "FILLED", "executed": "2"},
                    "o2": {"state": "FILLED", "executed": "3"},
                },
            },
        },
        {"kind": "submit", "order": "o3", "ts_ns": 6, "side": -1, "qty": "2"},
        {
            "kind": "fill",
            "order": "o3",
            "id": "f3",
            "ts_ns": 7,
            "event_ns": 7,
            "side": -1,
            "qty": "2",
            "price": "130",
            "fee": "0.25",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "partial_closed",
            "ts_ns": 8,
            "actual": {
                "position": "3",
                "gross_flow": "-300",
                "fees": "1.50",
                "realized_gross": "36",
                "realized_net": "34.50",
                "orders": {
                    "o1": {"state": "FILLED", "executed": "2"},
                    "o2": {"state": "FILLED", "executed": "3"},
                    "o3": {"state": "FILLED", "executed": "2"},
                },
            },
        },
        {"kind": "submit", "order": "o4", "ts_ns": 9, "side": 1, "qty": "2"},
        {
            "kind": "fill",
            "order": "o4",
            "id": "f4",
            "ts_ns": 10,
            "event_ns": 10,
            "side": 1,
            "qty": "2",
            "price": "102",
            "fee": "0.10",
            "currency": "USD",
        },
        {"kind": "submit", "order": "o5", "ts_ns": 11, "side": -1, "qty": "8"},
        {
            "kind": "fill",
            "order": "o5",
            "id": "f5",
            "ts_ns": 12,
            "event_ns": 12,
            "side": -1,
            "qty": "8",
            "price": "110",
            "fee": "0.40",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "reversed",
            "ts_ns": 13,
            "actual": {
                "position": "-3",
                "gross_flow": "376",
                "fees": "2",
                "realized_gross": "46",
                "realized_net": "44",
                "orders": {
                    "o1": {"state": "FILLED", "executed": "2"},
                    "o2": {"state": "FILLED", "executed": "3"},
                    "o3": {"state": "FILLED", "executed": "2"},
                    "o4": {"state": "FILLED", "executed": "2"},
                    "o5": {"state": "FILLED", "executed": "8"},
                },
            },
        },
        {"kind": "submit", "order": "o6", "ts_ns": 14, "side": 1, "qty": "3"},
        {
            "kind": "fill",
            "order": "o6",
            "id": "f6",
            "ts_ns": 15,
            "event_ns": 15,
            "side": 1,
            "qty": "3",
            "price": "100",
            "fee": "0",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "flat",
            "ts_ns": 16,
            "actual": {
                "position": "0",
                "gross_flow": "76",
                "fees": "2",
                "realized_gross": "76",
                "realized_net": "74",
                "orders": {
                    "o1": {"state": "FILLED", "executed": "2"},
                    "o2": {"state": "FILLED", "executed": "3"},
                    "o3": {"state": "FILLED", "executed": "2"},
                    "o4": {"state": "FILLED", "executed": "2"},
                    "o5": {"state": "FILLED", "executed": "8"},
                    "o6": {"state": "FILLED", "executed": "3"},
                },
            },
        },
    ]
    run = _make_run(records, ["added", "partial_closed", "reversed", "flat"])
    prod, _ = _assert_both_agree(run, "PASS")
    # Independent Decimal cross-check at final flat checkpoint
    assert Decimal(prod["snapshots"][-1]["realized_gross"]) == Decimal(76)
    assert Decimal(prod["snapshots"][-1]["realized_net"]) == Decimal(74)


def test_analytical_short_mirror_symmetry():
    """Exact sign-reflected mirror of a multi-step trade with multiplier=2.5 and rebate.

    Buy/Sell reflected:
    Sell 3 @ 100 (fee -0.50 rebate), Sell 3 @ 110 (fee 0.20) -> pos=-6, avg=105, flow=+630*2.5=+1575
    Buy  8 @ 102 (fee 0.80) -> close 6 short: (105-102)*6*2.5 = +45; open +2 long @ 102;
      flow = 1575 - 8*102*2.5 = 1575 - 2040 = -465; fees = 0.50; realized_net = 44.50.
    Check INV-ACC-07: flow(-465) + (+1)*(2*102)*2.5(+510) = +45 = realized_gross!
    """
    records = [
        {"kind": "submit", "order": "s1", "ts_ns": 1, "side": -1, "qty": "6"},
        {
            "kind": "fill",
            "order": "s1",
            "id": "f1",
            "ts_ns": 2,
            "event_ns": 2,
            "side": -1,
            "qty": "3",
            "price": "100",
            "fee": "-0.50",
            "currency": "USD",
        },
        {
            "kind": "fill",
            "order": "s1",
            "id": "f2",
            "ts_ns": 3,
            "event_ns": 3,
            "side": -1,
            "qty": "3",
            "price": "110",
            "fee": "0.20",
            "currency": "USD",
        },
        {"kind": "submit", "order": "b1", "ts_ns": 4, "side": 1, "qty": "8"},
        {
            "kind": "fill",
            "order": "b1",
            "id": "f3",
            "ts_ns": 5,
            "event_ns": 5,
            "side": 1,
            "qty": "8",
            "price": "102",
            "fee": "0.80",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "done",
            "ts_ns": 6,
            "actual": {
                "position": "2",
                "gross_flow": "-465",
                "fees": "0.50",
                "realized_gross": "45",
                "realized_net": "44.50",
                "orders": {
                    "s1": {"state": "FILLED", "executed": "6"},
                    "b1": {"state": "FILLED", "executed": "8"},
                },
            },
        },
    ]
    _assert_both_agree(_make_run(records, ["done"], multiplier="2.5"), "PASS")


def test_analytical_nonterminating_rational_average_cost_and_multiplier():
    """Repeating rationals: Buy 1 @ 10, Buy 2 @ 11 -> avg = 32/3; Sell 1 @ 12 with mult=1/3.

    realized_gross = (12 - 32/3) * 1 * (1/3) = (4/3) * (1/3) = 4/9.
    gross_flow = -(10 + 22 - 12) * (1/3) = -20/3.
    fee = -1/9 (rebate) -> realized_net = 4/9 - (-1/9) = 5/9.
    """
    records = [
        {"kind": "submit", "order": "b1", "ts_ns": 1, "side": 1, "qty": "3"},
        {
            "kind": "fill",
            "order": "b1",
            "id": "f1",
            "ts_ns": 2,
            "event_ns": 2,
            "side": 1,
            "qty": "1",
            "price": "10",
            "fee": "-1/9",
            "currency": "USD",
        },
        {
            "kind": "fill",
            "order": "b1",
            "id": "f2",
            "ts_ns": 3,
            "event_ns": 3,
            "side": 1,
            "qty": "2",
            "price": "11",
            "fee": "0",
            "currency": "USD",
        },
        {"kind": "submit", "order": "s1", "ts_ns": 4, "side": -1, "qty": "1"},
        {
            "kind": "fill",
            "order": "s1",
            "id": "f3",
            "ts_ns": 5,
            "event_ns": 5,
            "side": -1,
            "qty": "1",
            "price": "12",
            "fee": "0",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "exact",
            "ts_ns": 6,
            "actual": {
                "position": "2",
                "gross_flow": "-20/3",
                "fees": "-1/9",
                "realized_gross": "4/9",
                "realized_net": "5/9",
                "orders": {
                    "b1": {"state": "FILLED", "executed": "3"},
                    "s1": {"state": "FILLED", "executed": "1"},
                },
            },
        },
    ]
    prod, _ = _assert_both_agree(
        _make_run(records, ["exact"], multiplier="1/3"), "PASS"
    )
    assert prod["snapshots"][0]["realized_gross"] == "4/9"
    assert prod["snapshots"][0]["realized_net"] == "5/9"


def test_analytical_empty_horizon_zero_orders_passes():
    records = [
        {
            "kind": "checkpoint",
            "id": "idle",
            "ts_ns": 10,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {},
            },
        }
    ]
    _assert_both_agree(_make_run(records, ["idle"]), "PASS")


def test_analytical_cancel_fill_race_complete_fill_then_cancel_reject_passes():
    """Cancel in flight while full fill completes; subsequent cancel_reject is valid."""
    records = [
        {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "5"},
        {"kind": "accept", "order": "o1", "ts_ns": 2},
        {"kind": "cancel_request", "order": "o1", "ts_ns": 3},
        {
            "kind": "fill",
            "order": "o1",
            "id": "f1",
            "ts_ns": 4,
            "event_ns": 4,
            "side": 1,
            "qty": "5",
            "price": "20",
            "fee": "0",
            "currency": "USD",
        },
        {"kind": "cancel_reject", "order": "o1", "ts_ns": 5},
        {
            "kind": "checkpoint",
            "id": "c1",
            "ts_ns": 6,
            "actual": {
                "position": "5",
                "gross_flow": "-100",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {"o1": {"state": "FILLED", "executed": "5"}},
            },
        },
    ]
    _assert_both_agree(_make_run(records, ["c1"]), "PASS")


def test_analytical_cancel_retry_after_cancel_reject_passes():
    """After cancel_reject clears pending_cancel, a second cancel_request may succeed."""
    records = [
        {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "5"},
        {"kind": "accept", "order": "o1", "ts_ns": 2},
        {"kind": "cancel_request", "order": "o1", "ts_ns": 3},
        {"kind": "cancel_reject", "order": "o1", "ts_ns": 4},
        {"kind": "cancel_request", "order": "o1", "ts_ns": 5},
        {"kind": "cancel_ack", "order": "o1", "ts_ns": 6},
        {
            "kind": "checkpoint",
            "id": "c1",
            "ts_ns": 7,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {"o1": {"state": "CANCELED", "executed": "0"}},
            },
        },
    ]
    _assert_both_agree(_make_run(records, ["c1"]), "PASS")


# ---------------------------------------------------------------------------
# 3. Exhaustive 9-state x 7-event FSM Transition Matrix Verification
# ---------------------------------------------------------------------------


def _prefix_to_state(state_name: str, pending: bool) -> list[dict]:
    """Build a valid minimal record prefix reaching (state_name, pending_cancel)."""
    if (state_name, pending) == ("SUBMITTED", False):
        return [{"kind": "submit", "order": "o", "ts_ns": 1, "side": 1, "qty": "4"}]
    if (state_name, pending) == ("OPEN", False):
        return [
            {"kind": "submit", "order": "o", "ts_ns": 1, "side": 1, "qty": "4"},
            {"kind": "accept", "order": "o", "ts_ns": 2},
        ]
    if (state_name, pending) == ("OPEN", True):
        return _prefix_to_state("OPEN", False) + [
            {"kind": "cancel_request", "order": "o", "ts_ns": 3}
        ]
    if (state_name, pending) == ("PARTIAL", False):
        return _prefix_to_state("OPEN", False) + [
            {
                "kind": "fill",
                "order": "o",
                "id": "f0",
                "ts_ns": 3,
                "event_ns": 3,
                "side": 1,
                "qty": "1",
                "price": "10",
                "fee": "0",
                "currency": "USD",
            }
        ]
    if (state_name, pending) == ("PARTIAL", True):
        return _prefix_to_state("PARTIAL", False) + [
            {"kind": "cancel_request", "order": "o", "ts_ns": 4}
        ]
    if (state_name, pending) == ("FILLED", False):
        return _prefix_to_state("OPEN", False) + [
            {
                "kind": "fill",
                "order": "o",
                "id": "f0",
                "ts_ns": 3,
                "event_ns": 3,
                "side": 1,
                "qty": "4",
                "price": "10",
                "fee": "0",
                "currency": "USD",
            }
        ]
    if (state_name, pending) == ("FILLED", True):
        return _prefix_to_state("OPEN", True) + [
            {
                "kind": "fill",
                "order": "o",
                "id": "f0",
                "ts_ns": 4,
                "event_ns": 4,
                "side": 1,
                "qty": "4",
                "price": "10",
                "fee": "0",
                "currency": "USD",
            }
        ]
    if (state_name, pending) == ("CANCELED", False):
        return _prefix_to_state("OPEN", True) + [
            {"kind": "cancel_ack", "order": "o", "ts_ns": 4}
        ]
    if (state_name, pending) == ("REJECTED", False):
        return _prefix_to_state("SUBMITTED", False) + [
            {"kind": "reject", "order": "o", "ts_ns": 2}
        ]
    raise AssertionError(f"Unexpected state {(state_name, pending)}")


REACHABLE_STATES = [
    ("SUBMITTED", False),
    ("OPEN", False),
    ("OPEN", True),
    ("PARTIAL", False),
    ("PARTIAL", True),
    ("FILLED", False),
    ("FILLED", True),
    ("CANCELED", False),
    ("REJECTED", False),
]


@pytest.mark.parametrize(("state_name", "pending"), REACHABLE_STATES)
@pytest.mark.parametrize(
    "next_kind",
    [
        "submit",
        "accept",
        "reject",
        "cancel_request",
        "cancel_ack",
        "cancel_reject",
        "fill",
    ],
)
def test_exhaustive_fsm_matrix_matches_both_oracles(state_name, pending, next_kind):
    prefix = _prefix_to_state(state_name, pending)
    ts = prefix[-1]["ts_ns"] + 1
    if next_kind == "submit":
        probe = {"kind": "submit", "order": "o", "ts_ns": ts, "side": 1, "qty": "4"}
    elif next_kind == "fill":
        probe = {
            "kind": "fill",
            "order": "o",
            "id": "f_probe",
            "ts_ns": ts,
            "event_ns": ts,
            "side": 1,
            "qty": "1",
            "price": "10",
            "fee": "0",
            "currency": "USD",
        }
    else:
        probe = {"kind": next_kind, "order": "o", "ts_ns": ts}

    # Determine expected validity directly from the formal specification
    expected_valid = (
        next_kind == "fill" and state_name in {"SUBMITTED", "OPEN", "PARTIAL"}
    ) or ((state_name, pending, next_kind) in LIFECYCLE_TABLE)

    # Replay via ReferenceState to compute exact checkpoint actuals if valid
    ref_state = ReferenceState(multiplier=Fraction(1))
    for rec in prefix:
        ref_state = apply_event(ref_state, rec)

    if expected_valid:
        ref_state = apply_event(ref_state, probe)
        metrics = ref_state.metrics()
        actual = {
            **{k: str(v) for k, v in metrics.items()},
            "orders": ref_state.public_orders(),
        }
    else:
        with pytest.raises(RefViolation):
            apply_event(ref_state, probe)
        actual = {
            "position": "0",
            "gross_flow": "0",
            "fees": "0",
            "realized_gross": "0",
            "realized_net": "0",
            "orders": {},
        }

    records = [
        *prefix,
        probe,
        {"kind": "checkpoint", "id": "end", "ts_ns": ts + 1, "actual": actual},
    ]
    run = _make_run(records, ["end"])
    _assert_both_agree(run, "PASS" if expected_valid else "FAIL")


# ---------------------------------------------------------------------------
# 4. Tolerance boundaries and exact order-executed checks
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("metric", "offset", "expected"),
    [
        ("position", "0", "PASS"),
        ("position", "0.000000009", "PASS"),
        ("position", "0.00000001", "PASS"),
        ("position", "-0.00000001", "PASS"),
        ("position", "0.0000000100001", "FAIL"),
        ("gross_flow", "0.00000001", "PASS"),
        ("gross_flow", "-0.000000011", "FAIL"),
        ("fees", "0.00000001", "PASS"),
        ("fees", "0.000000011", "FAIL"),
        ("realized_gross", "0.00000001", "PASS"),
        ("realized_gross", "-0.000000011", "FAIL"),
        ("realized_net", "0.00000001", "PASS"),
        ("realized_net", "0.000000011", "FAIL"),
    ],
)
def test_numeric_tolerance_boundary_is_inclusive_1e_8(metric, offset, expected):
    base_actual = {
        "position": Fraction(2),
        "gross_flow": Fraction(-200),
        "fees": Fraction("0.20"),
        "realized_gross": Fraction(0),
        "realized_net": Fraction("-0.20"),
    }
    base_actual[metric] += Fraction(offset)
    records = [
        {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "2"},
        {
            "kind": "fill",
            "order": "o1",
            "id": "f1",
            "ts_ns": 2,
            "event_ns": 2,
            "side": 1,
            "qty": "2",
            "price": "100",
            "fee": "0.20",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": 3,
            "actual": {
                **{k: str(v) for k, v in base_actual.items()},
                "orders": {"o1": {"state": "FILLED", "executed": "2"}},
            },
        },
    ]
    _assert_both_agree(_make_run(records, ["end"]), expected)


def test_order_executed_quantity_requires_exact_equality_not_tolerance():
    records = [
        {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "2"},
        {
            "kind": "fill",
            "order": "o1",
            "id": "f1",
            "ts_ns": 2,
            "event_ns": 2,
            "side": 1,
            "qty": "2",
            "price": "100",
            "fee": "0",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": 3,
            "actual": {
                "position": "2",
                "gross_flow": "-200",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {"o1": {"state": "FILLED", "executed": "2.000000001"}},
            },
        },
    ]
    _assert_both_agree(_make_run(records, ["end"]), "FAIL")


# ---------------------------------------------------------------------------
# 5. Audit edge cases (AUD-02..AUD-06) & missing vs null observations
# ---------------------------------------------------------------------------


def test_null_checkpoint_field_is_inconclusive_never_zero():
    records = [
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": 1,
            "actual": {
                "position": None,
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {},
            },
        }
    ]
    _assert_both_agree(_make_run(records, ["end"]), "INCONCLUSIVE")


def test_omitted_checkpoint_field_is_inconclusive_and_listed_unavailable():
    records = [
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": 1,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "orders": {},
            },
        }
    ]
    prod, ref = _assert_both_agree(_make_run(records, ["end"]), "INCONCLUSIVE")
    assert prod["unavailable"] == ["realized_gross", "realized_net"]
    assert ref["unavailable"] == ["realized_gross", "realized_net"]


def test_ghost_order_in_checkpoint_fails():
    records = [
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": 1,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {"ghost": {"state": "CANCELED", "executed": "0"}},
            },
        }
    ]
    _assert_both_agree(_make_run(records, ["end"]), "FAIL")


def test_negative_relative_timestamps_monotone_accepted():
    """Documents AUD-03: negative monotone integer timestamps are accepted."""
    records = [
        {"kind": "submit", "order": "o1", "ts_ns": -100, "side": 1, "qty": "1"},
        {
            "kind": "fill",
            "order": "o1",
            "id": "f1",
            "ts_ns": -50,
            "event_ns": -60,
            "side": 1,
            "qty": "1",
            "price": "10",
            "fee": "0",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": -10,
            "actual": {
                "position": "1",
                "gross_flow": "-10",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {"o1": {"state": "FILLED", "executed": "1"}},
            },
        },
    ]
    _assert_both_agree(_make_run(records, ["end"]), "PASS")


def test_huge_integer_in_json_rejected_gracefully():
    """JSON integer exceeding Python int_max_str_digits fails closed as INCONCLUSIVE."""
    payload = (
        b'{"schema_version":1,"engine":"e","version":"1","runs":{"s":'
        b'{"basis":"linear_average_cost","multiplier":"1","currency":"USD",'
        b'"coverage":[],"checkpoints":["c"],"records":[{"kind":"checkpoint",'
        b'"id":"c","ts_ns":' + b"9" * 5000 + b',"actual":{}}]}}}'
    )
    report = verify_capture(payload)
    assert report["status"] == "INCONCLUSIVE"


def test_reconciled_single_fill_overfill_fails_lifecycle():
    """Kills SWM-04: even if checkpoint actuals match the overfilled qty, overfill must FAIL."""
    records = [
        {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "2"},
        {"kind": "accept", "order": "o1", "ts_ns": 2},
        {
            "kind": "fill",
            "order": "o1",
            "id": "f1",
            "ts_ns": 3,
            "event_ns": 3,
            "side": 1,
            "qty": "3",
            "price": "100",
            "fee": "0",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": 4,
            "actual": {
                "position": "3",
                "gross_flow": "-300",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {"o1": {"state": "PARTIAL", "executed": "3"}},
            },
        },
    ]
    prod, ref = _assert_both_agree(_make_run(records, ["end"]), "FAIL")
    assert prod["reason"] == "Order overfilled"
    assert ref["reason"] == "Order overfilled"


def test_future_event_ns_qualified_by_contract_before_basis_incomparability():
    """Kills SWM-18: contract-layer clock validation rejects event_ns > ts_ns before basis check."""
    records = [
        {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "1"},
        {
            "kind": "fill",
            "order": "o1",
            "id": "f1",
            "ts_ns": 2,
            "event_ns": 5,
            "side": 1,
            "qty": "1",
            "price": "100",
            "fee": "0",
            "currency": "USD",
        },
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": 6,
            "actual": {
                "position": "1",
                "gross_flow": "-100",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": {"o1": {"state": "FILLED", "executed": "1"}},
            },
        },
    ]
    run = _make_run(records, ["end"])
    run["basis"] = "linear_fifo"
    prod, _ = _assert_both_agree(run, "INCONCLUSIVE")
    assert "event_ns <= ts_ns" in prod["reason"]


# ---------------------------------------------------------------------------
# 6. Full agreement on all preserved CE-02 and CE-03 captures and mutations
# ---------------------------------------------------------------------------


@pytest.mark.parametrize(
    "fixture_rel",
    [
        "experiments/ce02/evidence/hftbacktest.json",
        "experiments/ce02/evidence/nautilustrader.json",
        "experiments/ce03/evidence/backtrader.json",
        "examples/round_trip.json",
    ],
)
def test_reference_oracle_matches_production_on_all_saved_fixtures(fixture_rel):
    capture = json.loads((ROOT / fixture_rel).read_text(encoding="utf-8"))
    for name, run in capture["runs"].items():
        prod = verify_run(run)
        ref = evaluate_run(run)
        assert prod["status"] == ref["status"], f"{fixture_rel}:{name}"
        assert prod.get("snapshots") == ref.get("snapshots"), f"{fixture_rel}:{name}"
        assert prod.get("findings") == ref.get("findings"), f"{fixture_rel}:{name}"
        assert prod.get("unavailable") == ref.get("unavailable"), (
            f"{fixture_rel}:{name}"
        )


def test_reference_oracle_matches_production_on_all_ce02_and_ce03_mutations():
    for name, run, expected in ce02_cases():
        _assert_both_agree(run, expected)
    bt_runs = json.loads(
        (ROOT / "experiments/ce03/evidence/backtrader.json").read_text(encoding="utf-8")
    )["runs"]
    for name, run, expected in ce03_mutations(
        bt_runs["round_trip"], bt_runs["partial_cancel"]
    ):
        _assert_both_agree(run, expected)
