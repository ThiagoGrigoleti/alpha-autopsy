"""Standalone RIFT-free native reproducer for HftBacktest 2.4.4 accounting forensics (M4.4 Phase A).

Strictly imports ONLY Python standard library, `numpy`, and `hftbacktest` (ZERO imports
from `rift`). Independently computes exact rational expected values for position, cash
balance (gross flow), fees, trade count, executed quantity, remaining quantity, and order
status, and compares them directly against HftBacktest's native `state_values(0)` and
`orders(0)` observations.

Run inside the isolated HftBacktest environment:
    D:/Projetos/_artifacts/rift-bench/envs/hftbacktest/Scripts/python.exe \
        experiments/m4_hft_forensics/standalone_repro.py
"""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import platform
from fractions import Fraction
from typing import Any

import hftbacktest as hbt
import numpy as np
from hftbacktest.order import (
    CANCELED,
    EXPIRED,
    FILLED,
    FOK,
    GTC,
    IOC,
    LIMIT,
    NEW,
    PARTIALLY_FILLED,
)

MS = 1_000_000
BOTH = hbt.EXCH_EVENT | hbt.LOCAL_EVENT
BID = hbt.DEPTH_EVENT | hbt.BUY_EVENT
ASK = hbt.DEPTH_EVENT | hbt.SELL_EVENT
SELL_TRADE = hbt.SELL_EVENT | hbt.TRADE_EVENT
BUY_TRADE = hbt.BUY_EVENT | hbt.TRADE_EVENT

STATUS_NAMES = {
    NEW: "NEW",
    PARTIALLY_FILLED: "PARTIALLY_FILLED",
    FILLED: "FILLED",
    CANCELED: "CANCELED",
    EXPIRED: "EXPIRED",
}


def _ev(flags: int, ms: int, px: float, qty: float) -> tuple:
    ts = ms * MS
    return (flags, ts, ts, px, qty, 0, 0, 0.0)


def _expected_from_fills(
    fills: list[tuple[int, str, str, str]],
    *,
    order_qty: str,
    final_status: str,
) -> dict[str, Any]:
    """Independent exact rational expectation from (side, qty, price, fee_rate) fills."""
    pos = Fraction(0)
    bal = Fraction(0)
    fee = Fraction(0)
    executed = Fraction(0)
    for side, qty_s, px_s, rate_s in fills:
        q = Fraction(qty_s)
        p = Fraction(px_s)
        r = Fraction(rate_s)
        pos += side * q
        bal -= side * q * p
        fee += q * p * r
        executed += q
    rem = Fraction(order_qty) - executed
    return {
        "position": str(pos),
        "balance": str(bal),
        "fee": str(fee),
        "num_trades": len(fills),
        "executed_qty": str(executed),
        "leaves_qty": str(rem),
        "order_status": final_status,
    }


def _observe(sim: Any, asset_no: int = 0, order_id: int = 1) -> dict[str, Any]:
    st = sim.state_values(asset_no)
    order = sim.orders(asset_no).get(order_id)
    return {
        "position": str(Fraction(str(st.position))),
        "balance": str(Fraction(str(st.balance))),
        "fee": str(Fraction(str(st.fee))),
        "num_trades": int(st.num_trades),
        "trading_volume": str(Fraction(str(st.trading_volume))),
        "trading_value": str(Fraction(str(st.trading_value))),
        "order_status": STATUS_NAMES.get(order.status, f"CODE_{order.status}")
        if order
        else None,
        "order_exec_qty": str(Fraction(str(order.exec_qty))) if order else None,
        "order_leaves_qty": str(Fraction(str(order.leaves_qty))) if order else None,
        "order_qty": str(Fraction(str(order.qty))) if order else None,
        "order_req": int(order.req) if order else None,
    }


def _compare_case(
    name: str, category: str, expected: dict[str, Any], observed: dict[str, Any]
) -> dict[str, Any]:
    tol = Fraction(1, 100_000_000)
    mismatches = []
    for f in ("position", "balance", "fee"):
        if abs(Fraction(expected[f]) - Fraction(observed[f])) > tol:
            mismatches.append(f)
    if expected["num_trades"] != observed["num_trades"]:
        mismatches.append("num_trades")
    if observed["order_leaves_qty"] is not None and Fraction(
        expected["leaves_qty"]
    ) != Fraction(observed["order_leaves_qty"]):
        mismatches.append("leaves_qty")
    if expected["order_status"] != observed["order_status"]:
        mismatches.append("order_status")
    return {
        "case": name,
        "category": category,
        "expected": expected,
        "observed": observed,
        "reconciled": not mismatches,
        "mismatched_fields": mismatches,
    }


def _advance_to(sim: Any, target_ms: int) -> None:
    if sim.current_timestamp <= 0 or sim.current_timestamp >= 10**18:
        assert sim.elapse(1) == 0
    delta = target_ms * MS - sim.current_timestamp
    if delta > 0:
        assert sim.elapse(delta) == 0


def _make_asset(
    rows: list[tuple],
    *,
    partial_exchange: bool = True,
    maker_fee: float = 0.001,
    taker_fee: float = 0.002,
    keepalive: list[Any] | None = None,
) -> Any:
    ordered = sorted(rows, key=lambda r: r[1])
    arr = np.array(ordered, dtype=hbt.event_dtype)
    if keepalive is not None:
        keepalive.append(arr)
    asset = hbt.BacktestAsset()
    data_fn = getattr(asset, "data", None) or asset.add_data
    asset = data_fn(arr).linear_asset(1.0)
    lat_fn = getattr(asset, "constant_order_latency", None) or asset.constant_latency
    asset = (
        lat_fn(MS, MS)
        .trading_value_fee_model(maker_fee, taker_fee)
        .tick_size(0.5)
        .lot_size(1.0)
    )
    if partial_exchange:
        asset = asset.power_prob_queue_model(2.0).partial_fill_exchange()
    else:
        asset = asset.risk_adverse_queue_model().no_partial_fill_exchange()
    return asset


def run_all_standalone_cases() -> dict[str, Any]:
    base_book = [
        _ev(BOTH | BID, 1000, 100.0, 10.0),
        _ev(BOTH | ASK, 1000, 100.5, 10.0),
        _ev(BOTH | BID, 10000, 100.0, 10.0),
    ]
    two_level_book = [
        _ev(BOTH | BID, 1000, 100.0, 10.0),
        _ev(BOTH | ASK, 1000, 100.5, 5.0),
        _ev(BOTH | ASK, 1000, 101.0, 10.0),
        _ev(BOTH | BID, 10000, 100.0, 10.0),
    ]
    cases: list[dict[str, Any]] = []
    _keepalive: list[Any] = []

    def _sim(rows: list[tuple], **kwargs: Any) -> Any:
        return hbt.HashMapMarketDepthBacktest(
            [_make_asset(rows, keepalive=_keepalive, **kwargs)]
        )

    # 1. Clean control: BUY full fill by trade
    sim = _sim(base_book + [_ev(BOTH | SELL_TRADE, 3000, 100.0, 15.0)])
    try:
        _advance_to(sim, 2000)
        sim.submit_buy_order(0, 1, 100.0, 5.0, GTC, LIMIT, False)
        _advance_to(sim, 6000)
        cases.append(
            _compare_case(
                "ctrl_buy_full_fill",
                "clean_control",
                _expected_from_fills(
                    [(1, "5", "100", "0.001")], order_qty="5", final_status="FILLED"
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 2. Clean control: SELL full fill by trade
    sim = _sim(base_book + [_ev(BOTH | BUY_TRADE, 3000, 100.5, 15.0)])
    try:
        _advance_to(sim, 2000)
        sim.submit_sell_order(0, 1, 100.5, 5.0, GTC, LIMIT, False)
        _advance_to(sim, 6000)
        cases.append(
            _compare_case(
                "ctrl_sell_full_fill",
                "clean_control",
                _expected_from_fills(
                    [(-1, "5", "100.5", "0.001")], order_qty="5", final_status="FILLED"
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 3. Clean control: Maker rebate full fill
    sim = _sim(
        base_book + [_ev(BOTH | SELL_TRADE, 3000, 100.0, 15.0)], maker_fee=-0.0005
    )
    try:
        _advance_to(sim, 2000)
        sim.submit_buy_order(0, 1, 100.0, 5.0, GTC, LIMIT, False)
        _advance_to(sim, 6000)
        cases.append(
            _compare_case(
                "ctrl_maker_rebate_full_fill",
                "clean_control",
                _expected_from_fills(
                    [(1, "5", "100", "-0.0005")], order_qty="5", final_status="FILLED"
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 4. DISC-HFT-01a: BUY partial fill (5/20) + cancel
    sim = _sim(base_book + [_ev(BOTH | SELL_TRADE, 3000, 100.0, 15.0)])
    try:
        _advance_to(sim, 2000)
        sim.submit_buy_order(0, 1, 100.0, 20.0, GTC, LIMIT, False)
        _advance_to(sim, 4000)
        sim.cancel(0, 1, False)
        _advance_to(sim, 6000)
        cases.append(
            _compare_case(
                "disc_hft01_buy_partial_cancel",
                "DISC-HFT-01_partial_fill_omission",
                _expected_from_fills(
                    [(1, "5", "100", "0.001")], order_qty="20", final_status="CANCELED"
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 5. DISC-HFT-01b: SELL partial fill (5/20) + cancel
    sim = _sim(base_book + [_ev(BOTH | BUY_TRADE, 3000, 100.5, 15.0)])
    try:
        _advance_to(sim, 2000)
        sim.submit_sell_order(0, 1, 100.5, 20.0, GTC, LIMIT, False)
        _advance_to(sim, 4000)
        sim.cancel(0, 1, False)
        _advance_to(sim, 6000)
        cases.append(
            _compare_case(
                "disc_hft01_sell_partial_cancel",
                "DISC-HFT-01_partial_fill_omission",
                _expected_from_fills(
                    [(-1, "5", "100.5", "0.001")],
                    order_qty="20",
                    final_status="CANCELED",
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 6. DISC-HFT-01c: Multi-partial (5 + 5) then full completion (10) -> final 20
    sim = _sim(
        base_book
        + [
            _ev(BOTH | SELL_TRADE, 3000, 100.0, 15.0),
            _ev(BOTH | SELL_TRADE, 4000, 100.0, 5.0),
            _ev(BOTH | ASK, 5000, 100.0, 10.0),
        ]
    )
    try:
        _advance_to(sim, 2000)
        sim.submit_buy_order(0, 1, 100.0, 20.0, GTC, LIMIT, False)
        _advance_to(sim, 6000)
        cases.append(
            _compare_case(
                "disc_hft01_multi_partial_then_full_fill",
                "DISC-HFT-01_partial_fill_omission",
                _expected_from_fills(
                    [
                        (1, "5", "100", "0.001"),
                        (1, "5", "100", "0.001"),
                        (1, "10", "100", "0.001"),
                    ],
                    order_qty="20",
                    final_status="FILLED",
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 7. DISC-HFT-02a (NEW): GTC 2-level taker sweep (5@100.5 + 7@101.0 = 12)
    sim = _sim(two_level_book)
    try:
        _advance_to(sim, 2000)
        sim.submit_buy_order(0, 1, 101.0, 12.0, GTC, LIMIT, False)
        _advance_to(sim, 4000)
        cases.append(
            _compare_case(
                "disc_hft02_gtc_two_level_sweep",
                "DISC-HFT-02_ack_new_suppressed_response",
                _expected_from_fills(
                    [(1, "5", "100.5", "0.002"), (1, "7", "101", "0.002")],
                    order_qty="12",
                    final_status="FILLED",
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 8. DISC-HFT-02b (NEW): IOC partial fill (5@100.5) then expire remaining 7
    sim = _sim(two_level_book)
    try:
        _advance_to(sim, 2000)
        sim.submit_buy_order(0, 1, 100.5, 12.0, IOC, LIMIT, False)
        _advance_to(sim, 4000)
        cases.append(
            _compare_case(
                "disc_hft02_ioc_partial_then_expire",
                "DISC-HFT-02_ack_new_suppressed_response",
                _expected_from_fills(
                    [(1, "5", "100.5", "0.002")],
                    order_qty="12",
                    final_status="EXPIRED",
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 9. DISC-HFT-02c (NEW): FOK 2-level sweep (5@100.5 + 7@101.0 = 12)
    sim = _sim(two_level_book)
    try:
        _advance_to(sim, 2000)
        sim.submit_buy_order(0, 1, 101.0, 12.0, FOK, LIMIT, False)
        _advance_to(sim, 4000)
        cases.append(
            _compare_case(
                "disc_hft02_fok_two_level_sweep",
                "DISC-HFT-02_ack_new_suppressed_response",
                _expected_from_fills(
                    [(1, "5", "100.5", "0.002"), (1, "7", "101", "0.002")],
                    order_qty="12",
                    final_status="FILLED",
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 10. DISC-HFT-03a (NEW): Cancel on already-FILLED order (PartialFillExchange) -> double count!
    sim = _sim(two_level_book, partial_exchange=True)
    try:
        _advance_to(sim, 2000)
        sim.submit_buy_order(0, 1, 100.5, 5.0, GTC, LIMIT, False)
        _advance_to(sim, 3000)
        sim.cancel(0, 1, False)
        _advance_to(sim, 4000)
        cases.append(
            _compare_case(
                "disc_hft03_cancel_on_filled_partial_exchange",
                "DISC-HFT-03_rejected_request_double_fill",
                _expected_from_fills(
                    [(1, "5", "100.5", "0.002")], order_qty="5", final_status="FILLED"
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    # 11. DISC-HFT-03b (NEW): Cancel on already-FILLED order (DEFAULT NoPartialFillExchange) -> double count!
    sim = _sim(two_level_book, partial_exchange=False)
    try:
        _advance_to(sim, 2000)
        sim.submit_buy_order(0, 1, 100.5, 5.0, GTC, LIMIT, False)
        _advance_to(sim, 3000)
        sim.cancel(0, 1, False)
        _advance_to(sim, 4000)
        cases.append(
            _compare_case(
                "disc_hft03_cancel_on_filled_default_nopartial_exchange",
                "DISC-HFT-03_rejected_request_double_fill",
                _expected_from_fills(
                    [(1, "5", "100.5", "0.002")], order_qty="5", final_status="FILLED"
                ),
                _observe(sim),
            )
        )
    finally:
        sim.close()

    return {
        "engine": "hftbacktest",
        "version": importlib.metadata.version("hftbacktest"),
        "numpy_version": importlib.metadata.version("numpy"),
        "python_version": platform.python_version(),
        "system": platform.system(),
        "rift_imported": False,
        "total_cases": len(cases),
        "reconciled_count": sum(1 for c in cases if c["reconciled"]),
        "discrepancy_count": sum(1 for c in cases if not c["reconciled"]),
        "cases": cases,
    }


def main() -> int:
    payload = run_all_standalone_cases()
    raw = (json.dumps(payload, indent=2, sort_keys=True) + "\n").encode("utf-8")
    payload["canonical_sha256"] = hashlib.sha256(raw).hexdigest()
    print(json.dumps(payload, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
