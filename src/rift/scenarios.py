"""Deterministic Capture v1 scenario generator for conformance campaigns.

Separates development seeds (`DEV_SEED_START`) from frozen confirmatory
evaluation seeds (`FROZEN_EVAL_SEED_START`). Uses only Python stdlib so the
core package remains dependency-free.
"""

from __future__ import annotations

import hashlib
import json
import random
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

DEV_SEED_START = 10_000
FROZEN_EVAL_SEED_START = 900_000


@dataclass(frozen=True)
class ScenarioConfig:
    """Declarative parameters controlling deterministic Capture v1 generation."""

    min_orders: int = 2
    max_orders: int = 8
    min_checkpoints: int = 1
    max_checkpoints: int = 4
    allow_partial_fills: bool = True
    allow_cancel_races: bool = True
    allow_implicit_accept: bool = True
    allow_rejects: bool = True
    allow_rebates: bool = True
    allow_fractional_multiplier: bool = True
    currency: str = "USD"
    instrument: str = "SYNTH-LIN"


def _fmt_num(value: Fraction, rng: random.Random) -> str:
    """Render an exact rational in a valid Capture v1 representation."""
    if value.denominator == 1:
        return str(value.numerator)
    if value.denominator in (2, 4, 5, 8, 10, 20, 25, 50, 100) and rng.random() < 0.7:
        # Exact terminating decimal
        scale = 1000
        scaled = value * scale
        if scaled.denominator == 1:
            sign = "-" if scaled.numerator < 0 else ""
            digits = abs(scaled.numerator)
            whole, frac = divmod(digits, scale)
            return f"{sign}{whole}.{frac:03d}".rstrip("0").rstrip(".")
    return str(value)


class _Tracker:
    """Minimal exact ground-truth tracker for generating reconciled checkpoints."""

    def __init__(self, multiplier: Fraction) -> None:
        self.multiplier = multiplier
        self.pos = Fraction(0)
        self.basis = Fraction(0)
        self.flow = Fraction(0)
        self.fees = Fraction(0)
        self.pnl = Fraction(0)
        self.orders: dict[str, dict[str, Any]] = {}

    def submit(self, oid: str, side: int, qty: Fraction, submit_ns: int) -> None:
        self.orders[oid] = {
            "side": side,
            "qty": qty,
            "executed": Fraction(0),
            "state": "SUBMITTED",
            "pending_cancel": False,
            "submit_ns": submit_ns,
        }

    def fill(self, oid: str, qty: Fraction, price: Fraction, fee: Fraction) -> None:
        order = self.orders[oid]
        side = order["side"]
        order["executed"] += qty
        order["state"] = "FILLED" if order["executed"] == order["qty"] else "PARTIAL"
        signed = side * qty
        rem = self.pos + signed
        if self.pos * signed >= 0:
            self.basis += qty * price
        else:
            avg = self.basis / abs(self.pos)
            closed = min(abs(self.pos), qty)
            self.pnl += (
                (price - avg) * closed * (1 if self.pos > 0 else -1) * self.multiplier
            )
            self.basis = abs(rem) * (avg if self.pos * rem > 0 else price)
        self.pos = rem
        self.flow -= signed * price * self.multiplier
        self.fees += fee

    def snapshot_actual(self, rng: random.Random) -> dict[str, Any]:
        return {
            "position": _fmt_num(self.pos, rng),
            "gross_flow": _fmt_num(self.flow, rng),
            "fees": _fmt_num(self.fees, rng),
            "realized_gross": _fmt_num(self.pnl, rng),
            "realized_net": _fmt_num(self.pnl - self.fees, rng),
            "orders": {
                oid: {
                    "state": info["state"],
                    "executed": _fmt_num(info["executed"], rng),
                }
                for oid, info in self.orders.items()
            },
        }


def generate_qualified_run(
    seed: int,
    config: ScenarioConfig | None = None,
) -> dict[str, Any]:
    """Generate a valid, reconciled Capture v1 run deterministically from `seed`."""
    cfg = config or ScenarioConfig()
    rng = random.Random(seed)

    mult_choices = [Fraction(1), Fraction(2), Fraction(5), Fraction(10)]
    if cfg.allow_fractional_multiplier:
        mult_choices.extend(
            [Fraction(1, 2), Fraction(5, 2), Fraction(1, 4), Fraction(1, 3)]
        )
    multiplier = rng.choice(mult_choices)
    tracker = _Tracker(multiplier)

    target_orders = rng.randint(cfg.min_orders, cfg.max_orders)
    target_checkpoints = rng.randint(cfg.min_checkpoints, cfg.max_checkpoints)

    records: list[dict[str, Any]] = []
    checkpoints: list[str] = []
    ts_ns = rng.randint(1_000, 10_000)
    last_fill_event_ns = ts_ns
    fill_seq = 0
    order_seq = 0

    def advance_ts(step_max: int = 100) -> int:
        nonlocal ts_ns
        ts_ns += rng.randint(1, step_max)
        return ts_ns

    def emit_checkpoint() -> None:
        cid = f"cp_{len(checkpoints) + 1}"
        checkpoints.append(cid)
        records.append(
            {
                "kind": "checkpoint",
                "id": cid,
                "ts_ns": advance_ts(50),
                "actual": tracker.snapshot_actual(rng),
            }
        )

    def submit_new_order() -> None:
        nonlocal order_seq
        order_seq += 1
        oid = f"ord_{order_seq}"
        side = rng.choice((-1, 1))
        qty_num = rng.randint(1, 20)
        qty_den = rng.choice((1, 1, 1, 2, 4))
        qty = Fraction(qty_num, qty_den)
        now = advance_ts(50)
        ev_ns = now - rng.randint(0, 5)
        rec: dict[str, Any] = {
            "kind": "submit",
            "order": oid,
            "ts_ns": now,
            "side": side,
            "qty": _fmt_num(qty, rng),
        }
        if rng.random() < 0.5:
            rec["event_ns"] = ev_ns
            submit_ev = ev_ns
        else:
            submit_ev = now
        records.append(rec)
        tracker.submit(oid, side, qty, submit_ev)

    # Always start with at least one order
    submit_new_order()

    max_steps = target_orders * 8 + target_checkpoints * 3
    for _ in range(max_steps):
        live = [
            (oid, info)
            for oid, info in tracker.orders.items()
            if info["state"] in {"SUBMITTED", "OPEN", "PARTIAL"}
            or (info["state"] == "FILLED" and info["pending_cancel"])
        ]
        if order_seq >= target_orders and not live:
            break

        actions: list[str] = []
        if order_seq < target_orders:
            actions.extend(["submit", "submit"])

        submitted = [
            oid for oid, i in tracker.orders.items() if i["state"] == "SUBMITTED"
        ]
        fillable = [
            oid
            for oid, i in tracker.orders.items()
            if i["state"] in {"OPEN", "PARTIAL"}
            or (cfg.allow_implicit_accept and i["state"] == "SUBMITTED")
        ]
        cancelable = [
            oid
            for oid, i in tracker.orders.items()
            if i["state"] in {"OPEN", "PARTIAL"} and not i["pending_cancel"]
        ]
        pending_cancels = [
            oid for oid, i in tracker.orders.items() if i["pending_cancel"]
        ]

        if submitted:
            actions.append("accept")
            if cfg.allow_rejects:
                actions.append("reject")
        if fillable:
            actions.extend(["fill", "fill", "fill"])
        if cancelable:
            actions.append("cancel_request")
        if pending_cancels:
            actions.extend(["cancel_response", "cancel_response"])
        if (
            len(checkpoints) < target_checkpoints - 1
            and records
            and records[-1]["kind"] != "checkpoint"
        ):
            actions.append("checkpoint")

        if not actions:
            break

        choice = rng.choice(actions)
        if choice == "submit":
            submit_new_order()
        elif choice == "accept":
            oid = rng.choice(submitted)
            tracker.orders[oid]["state"] = "OPEN"
            now = advance_ts(40)
            records.append({"kind": "accept", "order": oid, "ts_ns": now})
        elif choice == "reject":
            oid = rng.choice(submitted)
            tracker.orders[oid]["state"] = "REJECTED"
            now = advance_ts(40)
            records.append({"kind": "reject", "order": oid, "ts_ns": now})
        elif choice == "cancel_request":
            oid = rng.choice(cancelable)
            tracker.orders[oid]["pending_cancel"] = True
            now = advance_ts(40)
            records.append({"kind": "cancel_request", "order": oid, "ts_ns": now})
        elif choice == "cancel_response":
            oid = rng.choice(pending_cancels)
            info = tracker.orders[oid]
            now = advance_ts(40)
            if info["state"] == "FILLED" or rng.random() < 0.35:
                info["pending_cancel"] = False
                records.append({"kind": "cancel_reject", "order": oid, "ts_ns": now})
            else:
                info["state"] = "CANCELED"
                info["pending_cancel"] = False
                records.append({"kind": "cancel_ack", "order": oid, "ts_ns": now})
        elif choice == "fill":
            oid = rng.choice(fillable)
            info = tracker.orders[oid]
            if info["pending_cancel"] and not cfg.allow_cancel_races:
                continue
            rem = info["qty"] - info["executed"]
            if cfg.allow_partial_fills and rem > Fraction(1, 4) and rng.random() < 0.55:
                # Choose an exact sub-fraction of remaining quantity
                part_num = rng.randint(1, 3)
                part_den = rng.randint(part_num + 1, 5)
                fill_qty = rem * Fraction(part_num, part_den)
            else:
                fill_qty = rem
            price = Fraction(rng.randint(50, 2000), rng.choice((1, 2, 4, 10)))
            if cfg.allow_rebates:
                fee_ticks = rng.randint(-30, 50)
            else:
                fee_ticks = rng.randint(0, 50)
            fee = Fraction(fee_ticks, 100)

            now = advance_ts(60)
            min_ev = max(last_fill_event_ns, info["submit_ns"])
            if now < min_ev:
                ts_ns = min_ev + rng.randint(0, 10)
                now = ts_ns
            ev_ns = rng.randint(min_ev, now)
            last_fill_event_ns = ev_ns

            fill_seq += 1
            tracker.fill(oid, fill_qty, price, fee)
            records.append(
                {
                    "kind": "fill",
                    "order": oid,
                    "id": f"fill_{seed}_{fill_seq}",
                    "ts_ns": now,
                    "event_ns": ev_ns,
                    "side": info["side"],
                    "qty": _fmt_num(fill_qty, rng),
                    "price": _fmt_num(price, rng),
                    "fee": _fmt_num(fee, rng),
                    "currency": cfg.currency,
                }
            )
        elif choice == "checkpoint":
            emit_checkpoint()

    # Always terminate the horizon at a required checkpoint
    emit_checkpoint()

    return {
        "basis": "linear_average_cost",
        "multiplier": _fmt_num(multiplier, rng),
        "currency": cfg.currency,
        "instrument": cfg.instrument,
        "coverage": [],
        "checkpoints": checkpoints,
        "records": records,
    }


def wrap_capture(
    runs: dict[str, dict[str, Any]],
    *,
    engine: str = "synthetic-generator",
    version: str = "1.0",
    seed: int | None = None,
    comparison: dict[str, dict[str, Any]] | None = None,
) -> bytes:
    """Wrap one or more Capture v1 runs into canonical UTF-8 JSON bytes."""
    payload: dict[str, Any] = {
        "schema_version": 1,
        "engine": engine,
        "version": version,
        "runs": runs,
    }
    if seed is not None:
        payload["seed"] = seed
    if comparison is not None:
        payload["provenance"] = {"comparison": comparison}
    return (
        json.dumps(payload, indent=2, sort_keys=True, ensure_ascii=True) + "\n"
    ).encode("utf-8")


def scenario_sha256(run: dict[str, Any]) -> str:
    raw = json.dumps(run, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()
