"""Independent out-of-distribution (OOD) scenario & subtle-fault generator for M4.8 Gen-2.

Scientifically independent from `src/rift/scenarios.py:_Tracker`:
- Derives ALL clean checkpoint expectations exclusively using the third independent
  mathematical formulation (`experiments.m4_formal.epoch_conservation_oracle`).
- Generates out-of-distribution geometries absent from M3:
  * Near-tolerance clean controls (residual <= 5e-9 and exact inclusive boundary 1e-8)
  * Non-canonical exact numeric encodings (`4/2`, `100.000`, `1e2`, `0.2500`)
  * Odd prime/fractional multipliers (`3/7`, `11/4`, `1/13`, `5/3`)
  * Multi-reversal & reopen chains with maker rebates
- Implements 10 subtle, realistic fault operators addressing M4-AUD-07.
"""

from __future__ import annotations

import random
from fractions import Fraction
from typing import Any

from experiments.m4_formal.epoch_conservation_oracle import (
    Fill,
    evaluate_fills_epoch_conservation,
)

TOL = Fraction(1, 100_000_000)


def _encode_ood_num(val: Fraction, rng: random.Random) -> str:
    """Format an exact rational using diverse valid Capture v1 encodings."""
    if val.denominator == 1:
        r = rng.random()
        if r < 0.25:
            return f"{val.numerator}.00"
        if r < 0.45:
            return f"{val.numerator * 2}/2"
        return str(val.numerator)
    if val.denominator in (2, 4, 5, 8, 10, 20, 25, 50, 100) and rng.random() < 0.5:
        scaled = val * 10000
        if scaled.denominator == 1:
            sign = "-" if scaled.numerator < 0 else ""
            w, f = divmod(abs(scaled.numerator), 10000)
            return f"{sign}{w}.{f:04d}"
    return str(val)


def generate_ood_clean_run(seed: int) -> dict[str, Any]:
    """Generate an OOD qualified Capture v1 run using the Epoch-Conservation 3rd oracle."""
    rng = random.Random(seed)
    multiplier = rng.choice(
        [
            Fraction(3, 7),
            Fraction(11, 4),
            Fraction(1, 13),
            Fraction(5, 3),
            Fraction(2),
            Fraction(1),
        ]
    )
    n_orders = rng.randint(4, 10)
    records: list[dict[str, Any]] = []
    checkpoints: list[str] = []
    fills_so_far: list[Fill] = []
    orders_meta: dict[str, dict[str, Any]] = {}

    ts = rng.randint(50_000, 100_000)
    fill_seq = 0

    def next_ts() -> int:
        nonlocal ts
        ts += rng.randint(1, 25)
        return ts

    def emit_cp(cid: str, *, add_near_tol_jitter: bool = False) -> None:
        snap = evaluate_fills_epoch_conservation(fills_so_far, multiplier)
        jitter = Fraction(0)
        if add_near_tol_jitter:
            # Inclusive 1e-8 boundary or 5e-9 clean jitter (must still PASS!)
            jitter = rng.choice([Fraction(0), Fraction(5, 1_000_000_000), TOL, -TOL])
        checkpoints.append(cid)
        records.append(
            {
                "kind": "checkpoint",
                "id": cid,
                "ts_ns": next_ts(),
                "actual": {
                    "position": _encode_ood_num(snap.position + jitter, rng),
                    "gross_flow": _encode_ood_num(snap.gross_flow - jitter, rng),
                    "fees": _encode_ood_num(snap.fees, rng),
                    "realized_gross": _encode_ood_num(
                        snap.realized_gross + jitter, rng
                    ),
                    "realized_net": _encode_ood_num(snap.realized_net + jitter, rng),
                    "orders": {
                        oid: {
                            "state": o["state"],
                            "executed": _encode_ood_num(o["executed"], rng),
                        }
                        for oid, o in orders_meta.items()
                    },
                },
            }
        )

    # Deliberately create multi-reversal + partial + cancel-race + reopen geometries
    for idx in range(1, n_orders + 1):
        oid = f"ood_{idx}"
        # Alternate sides frequently to force reversals and flattens
        side = 1 if (idx % 2 == 1) else -1
        qty = Fraction(rng.randint(2, 12), rng.choice([1, 2, 3]))
        sub_ts = next_ts()
        records.append(
            {
                "kind": "submit",
                "order": oid,
                "ts_ns": sub_ts,
                "event_ns": sub_ts,
                "side": side,
                "qty": _encode_ood_num(qty, rng),
            }
        )
        orders_meta[oid] = {
            "side": side,
            "qty": qty,
            "executed": Fraction(0),
            "state": "SUBMITTED",
        }

        action = rng.choice(
            [
                "multi_partial_fill",
                "full_fill",
                "partial_cancel",
                "cancel_race_fill",
                "reject",
            ]
        )
        if action == "reject":
            records.append({"kind": "reject", "order": oid, "ts_ns": next_ts()})
            orders_meta[oid]["state"] = "REJECTED"
        else:
            if rng.random() < 0.7:
                records.append({"kind": "accept", "order": oid, "ts_ns": next_ts()})
                orders_meta[oid]["state"] = "OPEN"

            if action == "multi_partial_fill":
                p1 = qty * Fraction(1, 3)
                p2 = qty * Fraction(1, 3)
                p3 = qty - p1 - p2
                chunks = [p1, p2, p3]
            elif action == "partial_cancel":
                chunks = [qty * Fraction(2, 5)]
            elif action == "cancel_race_fill":
                if orders_meta[oid]["state"] == "SUBMITTED":
                    records.append({"kind": "accept", "order": oid, "ts_ns": next_ts()})
                    orders_meta[oid]["state"] = "OPEN"
                records.append(
                    {"kind": "cancel_request", "order": oid, "ts_ns": next_ts()}
                )
                chunks = [qty * Fraction(1, 2), qty - qty * Fraction(1, 2)]
            else:
                chunks = [qty]

            for ch in chunks:
                fill_seq += 1
                px = Fraction(rng.randint(80, 150), rng.choice([1, 2, 5]))
                fee = Fraction(rng.randint(-20, 40), 100)
                fts = next_ts()
                records.append(
                    {
                        "kind": "fill",
                        "order": oid,
                        "id": f"ood_f_{seed}_{fill_seq}",
                        "ts_ns": fts,
                        "event_ns": fts,
                        "side": side,
                        "qty": _encode_ood_num(ch, rng),
                        "price": _encode_ood_num(px, rng),
                        "fee": _encode_ood_num(fee, rng),
                        "currency": "USD",
                    }
                )
                fills_so_far.append(Fill(side=side, qty=ch, price=px, fee=fee))
                orders_meta[oid]["executed"] += ch
                orders_meta[oid]["state"] = (
                    "FILLED" if orders_meta[oid]["executed"] == qty else "PARTIAL"
                )

            if action == "partial_cancel":
                records.append(
                    {"kind": "cancel_request", "order": oid, "ts_ns": next_ts()}
                )
                records.append({"kind": "cancel_ack", "order": oid, "ts_ns": next_ts()})
                orders_meta[oid]["state"] = "CANCELED"
            elif action == "cancel_race_fill":
                records.append(
                    {"kind": "cancel_reject", "order": oid, "ts_ns": next_ts()}
                )

        if idx == n_orders // 2:
            emit_cp("mid", add_near_tol_jitter=True)

    emit_cp("end", add_near_tol_jitter=True)
    return {
        "basis": "linear_average_cost",
        "multiplier": _encode_ood_num(multiplier, rng),
        "currency": "USD",
        "instrument": "OOD-SYNTH",
        "coverage": [],
        "checkpoints": checkpoints,
        "records": records,
    }


SUBTLE_FAULT_IDS: tuple[str, ...] = (
    "SUB-NEAR-TOL-BREACH",
    "SUB-HFT316-PARTIAL-OMIT",
    "SUB-FIFO-VS-AVGCOST",
    "SUB-OMIT-OPEN-FEE-NET",
    "SUB-DROP-MULTIPLIER-PNL",
    "SUB-CUMULATIVE-OVERFILL",
    "SUB-FLOAT64-DRIFT",
    "SUB-REVERSAL-STALE-BASIS",
    "SUB-LATE-CANCEL-ACK-ON-FILLED",
    "SUB-DUPLICATE-ECON-DISTINCT-ID",
)


def generate_subtle_fault_run(seed: int, fault_id: str) -> tuple[dict[str, Any], str]:
    """Build a targeted subtle realistic fault trace with independently justified expected verdict `FAIL`."""
    rng = random.Random(seed)
    p1 = Fraction(rng.randint(95, 105))
    p2 = p1 + Fraction(rng.randint(3, 9))
    p3 = p2 + Fraction(rng.randint(2, 7))
    mult = Fraction(rng.choice([2, 3, 5]))
    ts = 10_000

    def _cp(
        cid: str,
        ts_val: int,
        fills: list[Fill],
        orders: dict[str, dict],
        m: Fraction,
        **overrides: str,
    ) -> dict:
        snap = evaluate_fills_epoch_conservation(fills, m)
        actual = {
            "position": str(snap.position),
            "gross_flow": str(snap.gross_flow),
            "fees": str(snap.fees),
            "realized_gross": str(snap.realized_gross),
            "realized_net": str(snap.realized_net),
            "orders": orders,
        }
        actual.update(overrides)
        return {"kind": "checkpoint", "id": cid, "ts_ns": ts_val, "actual": actual}

    if fault_id == "SUB-NEAR-TOL-BREACH":
        # Exceed inclusive 1e-8 tolerance by just 1e-11 (1.001e-8)!
        base = generate_ood_clean_run(seed)
        # Re-zero clean jitter on final checkpoint and inject exact 1e-8 + 1e-11 on gross_flow
        clean_fills = [
            Fill(
                r["side"], Fraction(r["qty"]), Fraction(r["price"]), Fraction(r["fee"])
            )
            for r in base["records"]
            if r["kind"] == "fill"
        ]
        snap = evaluate_fills_epoch_conservation(
            clean_fills, Fraction(base["multiplier"])
        )
        breach = TOL + Fraction(1, 100_000_000_000)
        base["records"][-1]["actual"]["gross_flow"] = str(snap.gross_flow + breach)
        return base, "FAIL"

    if fault_id == "SUB-HFT316-PARTIAL-OMIT":
        # Exact synthetic analog of HftBacktest #316: partial 5 + full 10, checkpoint drops partial 5!
        f1 = Fill(1, Fraction(5), p1, Fraction("0.5"))
        f2 = Fill(1, Fraction(10), p1, Fraction("1.0"))
        buggy_snap = evaluate_fills_epoch_conservation([f2], Fraction(1))  # omitted f1!
        recs = [
            {"kind": "submit", "order": "o1", "ts_ns": ts, "side": 1, "qty": "15"},
            {"kind": "accept", "order": "o1", "ts_ns": ts + 1},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": ts + 2,
                "event_ns": ts + 2,
                "side": 1,
                "qty": "5",
                "price": str(p1),
                "fee": "0.5",
                "currency": "USD",
            },
            {
                "kind": "fill",
                "order": "o1",
                "id": "f2",
                "ts_ns": ts + 3,
                "event_ns": ts + 3,
                "side": 1,
                "qty": "10",
                "price": str(p1),
                "fee": "1.0",
                "currency": "USD",
            },
            _cp(
                "end",
                ts + 4,
                [f1, f2],
                {"o1": {"state": "FILLED", "executed": "15"}},
                Fraction(1),
                position=str(buggy_snap.position),
                gross_flow=str(buggy_snap.gross_flow),
                fees=str(buggy_snap.fees),
            ),
        ]
        return {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": recs,
        }, "FAIL"

    if fault_id == "SUB-FIFO-VS-AVGCOST":
        # Buy 2 @ p1, Buy 2 @ p2 (avg=(p1+p2)/2), Sell 2 @ p3: FIFO reports 2*(p3-p1) instead of avg-cost 2*(p3-(p1+p2)/2)!
        f1 = Fill(1, Fraction(2), p1, Fraction(0))
        f2 = Fill(1, Fraction(2), p2, Fraction(0))
        f3 = Fill(-1, Fraction(2), p3, Fraction(0))
        fifo_pnl = Fraction(2) * (p3 - p1)
        recs = [
            {"kind": "submit", "order": "o1", "ts_ns": ts, "side": 1, "qty": "2"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": ts + 1,
                "event_ns": ts + 1,
                "side": 1,
                "qty": "2",
                "price": str(p1),
                "fee": "0",
                "currency": "USD",
            },
            {"kind": "submit", "order": "o2", "ts_ns": ts + 2, "side": 1, "qty": "2"},
            {
                "kind": "fill",
                "order": "o2",
                "id": "f2",
                "ts_ns": ts + 3,
                "event_ns": ts + 3,
                "side": 1,
                "qty": "2",
                "price": str(p2),
                "fee": "0",
                "currency": "USD",
            },
            {"kind": "submit", "order": "o3", "ts_ns": ts + 4, "side": -1, "qty": "2"},
            {
                "kind": "fill",
                "order": "o3",
                "id": "f3",
                "ts_ns": ts + 5,
                "event_ns": ts + 5,
                "side": -1,
                "qty": "2",
                "price": str(p3),
                "fee": "0",
                "currency": "USD",
            },
            _cp(
                "end",
                ts + 6,
                [f1, f2, f3],
                {
                    "o1": {"state": "FILLED", "executed": "2"},
                    "o2": {"state": "FILLED", "executed": "2"},
                    "o3": {"state": "FILLED", "executed": "2"},
                },
                Fraction(1),
                realized_gross=str(fifo_pnl),
                realized_net=str(fifo_pnl),
            ),
        ]
        return {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": recs,
        }, "FAIL"

    if fault_id == "SUB-OMIT-OPEN-FEE-NET":
        # Open position with fee=0.75: buggy broker reports realized_net = 0 while open instead of -0.75!
        f1 = Fill(1, Fraction(3), p1, Fraction("0.75"))
        recs = [
            {"kind": "submit", "order": "o1", "ts_ns": ts, "side": 1, "qty": "3"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": ts + 1,
                "event_ns": ts + 1,
                "side": 1,
                "qty": "3",
                "price": str(p1),
                "fee": "0.75",
                "currency": "USD",
            },
            _cp(
                "end",
                ts + 2,
                [f1],
                {"o1": {"state": "FILLED", "executed": "3"}},
                Fraction(1),
                realized_net="0",
            ),
        ]
        return {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": recs,
        }, "FAIL"

    if fault_id == "SUB-DROP-MULTIPLIER-PNL":
        # Multiplier M > 1, buggy simulator forgets M on realized_gross & realized_net!
        f1 = Fill(1, Fraction(2), p1, Fraction("0.2"))
        f2 = Fill(-1, Fraction(2), p2, Fraction("0.2"))
        buggy_rg = Fraction(2) * (p2 - p1)  # missing * mult!
        recs = [
            {"kind": "submit", "order": "o1", "ts_ns": ts, "side": 1, "qty": "2"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": ts + 1,
                "event_ns": ts + 1,
                "side": 1,
                "qty": "2",
                "price": str(p1),
                "fee": "0.2",
                "currency": "USD",
            },
            {"kind": "submit", "order": "o2", "ts_ns": ts + 2, "side": -1, "qty": "2"},
            {
                "kind": "fill",
                "order": "o2",
                "id": "f2",
                "ts_ns": ts + 3,
                "event_ns": ts + 3,
                "side": -1,
                "qty": "2",
                "price": str(p2),
                "fee": "0.2",
                "currency": "USD",
            },
            _cp(
                "end",
                ts + 4,
                [f1, f2],
                {
                    "o1": {"state": "FILLED", "executed": "2"},
                    "o2": {"state": "FILLED", "executed": "2"},
                },
                mult,
                realized_gross=str(buggy_rg),
                realized_net=str(buggy_rg - Fraction("0.4")),
            ),
        ]
        return {
            "basis": "linear_average_cost",
            "multiplier": str(mult),
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": recs,
        }, "FAIL"

    if fault_id == "SUB-CUMULATIVE-OVERFILL":
        # 3 partial fills summing to qty + 1/1000 (each individual fill < qty!)
        recs = [
            {"kind": "submit", "order": "o1", "ts_ns": ts, "side": 1, "qty": "3"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": ts + 1,
                "event_ns": ts + 1,
                "side": 1,
                "qty": "1",
                "price": str(p1),
                "fee": "0",
                "currency": "USD",
            },
            {
                "kind": "fill",
                "order": "o1",
                "id": "f2",
                "ts_ns": ts + 2,
                "event_ns": ts + 2,
                "side": 1,
                "qty": "1",
                "price": str(p1),
                "fee": "0",
                "currency": "USD",
            },
            {
                "kind": "fill",
                "order": "o1",
                "id": "f3",
                "ts_ns": ts + 3,
                "event_ns": ts + 3,
                "side": 1,
                "qty": "1001/1000",
                "price": str(p1),
                "fee": "0",
                "currency": "USD",
            },
            {
                "kind": "checkpoint",
                "id": "end",
                "ts_ns": ts + 4,
                "actual": {
                    "position": "3001/1000",
                    "gross_flow": "0",
                    "fees": "0",
                    "realized_gross": "0",
                    "realized_net": "0",
                    "orders": {"o1": {"state": "FILLED", "executed": "3001/1000"}},
                },
            },
        ]
        return {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": recs,
        }, "FAIL"

    if fault_id == "SUB-FLOAT64-DRIFT":
        base = generate_ood_clean_run(seed)
        clean_fills = [
            Fill(
                r["side"], Fraction(r["qty"]), Fraction(r["price"]), Fraction(r["fee"])
            )
            for r in base["records"]
            if r["kind"] == "fill"
        ]
        snap = evaluate_fills_epoch_conservation(
            clean_fills, Fraction(base["multiplier"])
        )
        base["records"][-1]["actual"]["gross_flow"] = str(
            snap.gross_flow + Fraction("0.00001")
        )
        return base, "FAIL"

    if fault_id == "SUB-REVERSAL-STALE-BASIS":
        # Buy 2 @ p1, Sell 5 @ p2 (reverses +2 -> -3 @ p2), Buy 3 @ p3:
        # Buggy simulator keeps stale basis p1 for the -3 short leg instead of crossing price p2!
        f1 = Fill(1, Fraction(2), p1, Fraction(0))
        f2 = Fill(-1, Fraction(5), p2, Fraction(0))
        f3 = Fill(1, Fraction(3), p3, Fraction(0))
        buggy_rg = Fraction(2) * (p2 - p1) + Fraction(3) * (
            p1 - p3
        )  # stale p1 instead of p2!
        recs = [
            {"kind": "submit", "order": "o1", "ts_ns": ts, "side": 1, "qty": "2"},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": ts + 1,
                "event_ns": ts + 1,
                "side": 1,
                "qty": "2",
                "price": str(p1),
                "fee": "0",
                "currency": "USD",
            },
            {"kind": "submit", "order": "o2", "ts_ns": ts + 2, "side": -1, "qty": "5"},
            {
                "kind": "fill",
                "order": "o2",
                "id": "f2",
                "ts_ns": ts + 3,
                "event_ns": ts + 3,
                "side": -1,
                "qty": "5",
                "price": str(p2),
                "fee": "0",
                "currency": "USD",
            },
            {"kind": "submit", "order": "o3", "ts_ns": ts + 4, "side": 1, "qty": "3"},
            {
                "kind": "fill",
                "order": "o3",
                "id": "f3",
                "ts_ns": ts + 5,
                "event_ns": ts + 5,
                "side": 1,
                "qty": "3",
                "price": str(p3),
                "fee": "0",
                "currency": "USD",
            },
            _cp(
                "end",
                ts + 6,
                [f1, f2, f3],
                {
                    "o1": {"state": "FILLED", "executed": "2"},
                    "o2": {"state": "FILLED", "executed": "5"},
                    "o3": {"state": "FILLED", "executed": "3"},
                },
                Fraction(1),
                realized_gross=str(buggy_rg),
                realized_net=str(buggy_rg),
            ),
        ]
        return {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": recs,
        }, "FAIL"

    if fault_id == "SUB-LATE-CANCEL-ACK-ON-FILLED":
        # Cancel/fill race where broker erroneously emits cancel_ack after order already filled!
        f1 = Fill(1, Fraction(4), p1, Fraction("0.4"))
        recs = [
            {"kind": "submit", "order": "o1", "ts_ns": ts, "side": 1, "qty": "4"},
            {"kind": "accept", "order": "o1", "ts_ns": ts + 1},
            {"kind": "cancel_request", "order": "o1", "ts_ns": ts + 2},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f1",
                "ts_ns": ts + 3,
                "event_ns": ts + 3,
                "side": 1,
                "qty": "4",
                "price": str(p1),
                "fee": "0.4",
                "currency": "USD",
            },
            {"kind": "cancel_ack", "order": "o1", "ts_ns": ts + 4},
            _cp(
                "end",
                ts + 5,
                [f1],
                {"o1": {"state": "CANCELED", "executed": "4"}},
                Fraction(1),
            ),
        ]
        return {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": recs,
        }, "FAIL"

    if fault_id == "SUB-DUPLICATE-ECON-DISTINCT-ID":
        # Exact synthetic analog of DISC-HFT-03: 1 fill emitted, checkpoint double-counts it!
        f1 = Fill(1, Fraction(5), p1, Fraction("0.5"))
        doubled = evaluate_fills_epoch_conservation([f1, f1], Fraction(1))
        recs = [
            {"kind": "submit", "order": "o1", "ts_ns": ts, "side": 1, "qty": "5"},
            {"kind": "accept", "order": "o1", "ts_ns": ts + 1},
            {
                "kind": "fill",
                "order": "o1",
                "id": "f_unique_1",
                "ts_ns": ts + 2,
                "event_ns": ts + 2,
                "side": 1,
                "qty": "5",
                "price": str(p1),
                "fee": "0.5",
                "currency": "USD",
            },
            _cp(
                "end",
                ts + 3,
                [f1],
                {"o1": {"state": "FILLED", "executed": "5"}},
                Fraction(1),
                position=str(doubled.position),
                gross_flow=str(doubled.gross_flow),
                fees=str(doubled.fees),
            ),
        ]
        return {
            "basis": "linear_average_cost",
            "multiplier": "1",
            "currency": "USD",
            "coverage": [],
            "checkpoints": ["end"],
            "records": recs,
        }, "FAIL"

    raise ValueError(f"Unknown subtle fault ID: {fault_id!r}")
