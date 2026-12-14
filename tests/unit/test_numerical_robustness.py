"""Unit tests for M4.6 numerical robustness, AUD-02 fail-safe budgets, and exactness equivalence."""

from __future__ import annotations

from fractions import Fraction

from rift.conformance import verify_capture, verify_run
from rift.conformance._oracle import DEFAULT_MAX_RATIONAL_BITS, audit
from tests.reference.reference_oracle import evaluate_run


def _prime_list(n: int) -> list[int]:
    out: list[int] = []
    c = 101
    while len(out) < n:
        if all(c % d != 0 for d in range(2, int(c**0.5) + 1)):
            out.append(c)
        c += 1
    return out


def test_aud02_hostile_coprime_triggers_clean_inconclusive_budget_not_wrong_verdict():
    """Hostile coprime denominator explosion must fail closed as INCONCLUSIVE with explicit limit metadata."""
    primes = _prime_list(1500)
    records = []
    orders = {}
    ts = 1
    for i, p in enumerate(primes):
        oid = f"p{i}"
        q = f"1/{p}"
        records.append(
            {"kind": "submit", "order": oid, "ts_ns": ts, "side": 1, "qty": q}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": oid,
                "id": f"f{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": 1,
                "qty": q,
                "price": "100",
                "fee": "0",
                "currency": "USD",
            }
        )
        ts += 1
        orders[oid] = {"state": "FILLED", "executed": q}
    records.append(
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": ts,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": orders,
            },
        }
    )
    run = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": records,
    }
    verdict = verify_run(run)
    assert verdict["status"] == "INCONCLUSIVE"
    assert verdict.get("resource_limit_exceeded") == "rational_bit_length"
    assert verdict.get("max_rational_bits") == DEFAULT_MAX_RATIONAL_BITS


def test_custom_low_bit_budget_halts_early_and_preserves_non_conclusive_status():
    primes = _prime_list(25)
    records = []
    orders = {}
    ts = 1
    for i, p in enumerate(primes):
        oid = f"o{i}"
        q = f"1/{p}"
        records.append(
            {"kind": "submit", "order": oid, "ts_ns": ts, "side": 1, "qty": q}
        )
        ts += 1
        records.append(
            {
                "kind": "fill",
                "order": oid,
                "id": f"f{i}",
                "ts_ns": ts,
                "event_ns": ts,
                "side": 1,
                "qty": q,
                "price": "10",
                "fee": "0",
                "currency": "USD",
            }
        )
        ts += 1
        orders[oid] = {"state": "FILLED", "executed": q}
    records.append(
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": ts,
            "actual": {
                "position": "0",
                "gross_flow": "0",
                "fees": "0",
                "realized_gross": "0",
                "realized_net": "0",
                "orders": orders,
            },
        }
    )
    run = {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": records,
    }
    verdict = audit(run, max_rational_bits=64)
    assert verdict["status"] == "INCONCLUSIVE"
    assert verdict["resource_limit_exceeded"] == "rational_bit_length"


def test_fast_path_exact_equivalence_on_non_canonical_numeric_encodings():
    """Optimized order & metric fast paths must match reference oracle on '2.0', '4/2', '1e2' encodings."""
    run = {
        "basis": "linear_average_cost",
        "multiplier": "1.0",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": [
            {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "2.00"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": 2,
                "event_ns": 2,
                "side": 1,
                "qty": "4/2",
                "price": "1e2",
                "fee": "0.50",
                "currency": "USD",
            },
            {
                "kind": "checkpoint",
                "id": "end",
                "ts_ns": 3,
                "actual": {
                    "position": "2.000",
                    "gross_flow": "-200.00",
                    "fees": "1/2",
                    "realized_gross": "0.0",
                    "realized_net": "-0.500",
                    "orders": {"o1": {"state": "FILLED", "executed": "2.0000"}},
                },
            },
        ],
    }
    prod = verify_run(run)
    ref = evaluate_run(run)
    assert prod["status"] == ref["status"] == "PASS"
    assert prod["snapshots"] == ref["snapshots"]


def test_extreme_supported_magnitudes_and_deep_json_guard():
    run = {
        "basis": "linear_average_cost",
        "multiplier": "1e200",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": [
            {"kind": "submit", "order": "o1", "ts_ns": 1, "side": 1, "qty": "1e-200"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": 2,
                "event_ns": 2,
                "side": 1,
                "qty": "1e-200",
                "price": "100",
                "fee": "0",
                "currency": "USD",
            },
            {
                "kind": "checkpoint",
                "id": "end",
                "ts_ns": 3,
                "actual": {
                    "position": "1e-200",
                    "gross_flow": "-100",
                    "fees": "0",
                    "realized_gross": "0",
                    "realized_net": "0",
                    "orders": {
                        "o1": {"state": "FILLED", "executed": str(Fraction("1e-200"))}
                    },
                },
            },
        ],
    }
    assert verify_run(run)["status"] == "PASS"

    deep = (b'{"a":' * 500) + b"1" + (b"}" * 500)
    rep = verify_capture(deep)
    assert rep["status"] == "INCONCLUSIVE"
