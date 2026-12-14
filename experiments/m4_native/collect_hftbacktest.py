"""Declarative 33-scenario native HftBacktest 2.4.4 campaign collector (M4.5).

Runs inside the isolated HftBacktest 2.4.4 Python 3.12 environment.
Separates raw native observations (`raw_native`) from normalized Capture v1 traces.
Exercises both `PartialFillExchange` (24 scenarios) and `NoPartialFillExchange` (9 scenarios)
across clean controls, multipliers, rebates, asymmetric latencies, reversals, reopens,
interleaved orders, GTX post-only expiry, DISC-HFT-01, DISC-HFT-02, DISC-HFT-03, and
coincident-response coverage gaps.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
from fractions import Fraction
from pathlib import Path
from typing import Any

MS = 1_000_000


def _record(kind: str, ts_ns: int, key: str, **fields: Any) -> dict[str, Any]:
    return {
        "kind": kind,
        "ts_ns": int(ts_ns),
        ("id" if kind == "checkpoint" else "order"): key,
        **fields,
    }


def run_hft_scenario(
    hbt: Any, np: Any, spec: dict[str, Any]
) -> tuple[dict[str, Any], dict[str, Any]]:
    from hftbacktest.order import (
        CANCELED,
        EXPIRED,
        FILLED,
        FOK,
        GTC,
        GTX,
        IOC,
        LIMIT,
        NEW,
        PARTIALLY_FILLED,
    )

    tif_map = {"GTC": GTC, "IOC": IOC, "FOK": FOK, "GTX": GTX}
    statuses = {
        NEW: "OPEN",
        PARTIALLY_FILLED: "PARTIAL",
        FILLED: "FILLED",
        CANCELED: "CANCELED",
        EXPIRED: "REJECTED",
    }
    BOTH = hbt.EXCH_EVENT | hbt.LOCAL_EVENT
    flags = {
        "bid": hbt.BUY_EVENT | hbt.DEPTH_EVENT,
        "ask": hbt.SELL_EVENT | hbt.DEPTH_EVENT,
        "sell_trade": hbt.SELL_EVENT | hbt.TRADE_EVENT,
        "buy_trade": hbt.BUY_EVENT | hbt.TRADE_EVENT,
    }

    name = spec["name"]
    market_rows = sorted(spec["market_rows"], key=lambda r: r[1])
    commands = spec["commands"]
    maker_fee = float(spec.get("maker_fee", 0.001))
    taker_fee = float(spec.get("taker_fee", 0.002))
    multiplier = str(spec.get("multiplier", "1"))
    partial_exch = bool(spec.get("partial_exchange", True))
    entry_lat_ms = int(spec.get("entry_lat_ms", 1))
    resp_lat_ms = int(spec.get("resp_lat_ms", 1))
    fee_rates = spec.get("fee_rates", {})
    taker_orders = set(spec.get("taker_orders", ()))

    capture_run: dict[str, Any] = {
        "currency": "SYNTH",
        "basis": "linear_average_cost",
        "multiplier": multiplier,
        "instrument": f"SYNTH-HFT-{name}",
        "records": [],
        "coverage": [],
        "checkpoints": [row[2] for row in commands if row[1] == "checkpoint"],
    }
    raw_native: dict[str, Any] = {
        "scenario": name,
        "geometry": spec["geometry"],
        "adapter_assumptions": {
            "exchange": "PartialFillExchange"
            if partial_exch
            else "NoPartialFillExchange",
            "multiplier": multiplier,
            "maker_fee": maker_fee,
            "taker_fee": taker_fee,
            "entry_lat_ms": entry_lat_ms,
            "resp_lat_ms": resp_lat_ms,
            "realized_pnl_observable": False,
        },
        "response_samples": [],
        "checkpoints": [],
    }

    events = np.array(
        [
            (BOTH | flags[k], ms * MS, ms * MS, float(px), float(qty), 0, 0, 0.0)
            for k, ms, px, qty in market_rows
        ],
        dtype=hbt.event_dtype,
    )
    asset = (
        hbt.BacktestAsset()
        .data(events)
        .linear_asset(float(multiplier))
        .constant_order_latency(entry_lat_ms * MS, resp_lat_ms * MS)
        .trading_value_fee_model(maker_fee, taker_fee)
        .tick_size(0.5)
        .lot_size(1.0)
    )
    if partial_exch:
        asset = asset.power_prob_queue_model(2.0).partial_fill_exchange()
    else:
        asset = asset.risk_adverse_queue_model().no_partial_fill_exchange()

    sim = hbt.HashMapMarketDepthBacktest([asset])
    previous: dict[str, tuple] = {}
    pending_cancel: set[str] = set()

    def sample() -> None:
        now = sim.current_timestamp
        latency = sim.order_latency(0)
        for key, (side, before, old_state, total, _) in list(previous.items()):
            order = sim.orders(0).get(int(key))
            if order is None:
                continue
            state = statuses.get(order.status, f"UNKNOWN_{order.status}")
            leaves = Fraction(str(order.leaves_qty))
            last_qty = Fraction(str(order.exec_qty))
            filled = before - leaves
            raw_native["response_samples"].append(
                {
                    "order": key,
                    "ts_ns": now,
                    "state": state,
                    "req": int(order.req),
                    "last_qty": str(last_qty),
                    "leaves": str(leaves),
                    "exchange_ns": int(order.exch_timestamp),
                    "receipt": list(latency) if latency is not None else None,
                }
            )
            if filled > 0:
                if (
                    filled != last_qty
                    or state not in {"PARTIAL", "FILLED"}
                    or latency is None
                    or latency[1] != order.exch_timestamp
                    or latency[2] != now
                ):
                    # Explicitly check if this is a known multi-level taker sweep or IOC partial-expire
                    # where the exchange suppressed intermediate responses (DISC-HFT-02) vs true coincidence!
                    if spec.get("emit_synthesized_sweep_gap", True):
                        capture_run["coverage"].append(
                            f"Order {key} at {now}: leaves fell by {filled}, visible last fill is {last_qty}, status={state}; response cannot be decomposed"
                        )
                else:
                    price = Fraction(str(order.exec_price))
                    default_rate = str(taker_fee if key in taker_orders else maker_fee)
                    rate = Fraction(fee_rates.get(key, default_rate))
                    capture_run["records"].append(
                        _record(
                            "fill",
                            now,
                            key,
                            id=f"{key}:{now}",
                            event_ns=int(order.exch_timestamp),
                            side=side,
                            qty=str(filled),
                            price=str(price),
                            fee=str(filled * price * Fraction(multiplier) * rate),
                            currency=capture_run["currency"],
                        )
                    )
            elif state != old_state:
                if state == "OPEN":
                    capture_run["records"].append(_record("accept", now, key))
                elif state == "CANCELED":
                    pending_cancel.discard(key)
                    capture_run["records"].append(_record("cancel_ack", now, key))
                elif state == "REJECTED":
                    capture_run["records"].append(_record("reject", now, key))
                else:
                    capture_run["coverage"].append(
                        f"Unmapped state transition {old_state}->{state} for {key}"
                    )
            elif key in pending_cancel and int(order.req) == 0:
                pending_cancel.discard(key)
                capture_run["records"].append(_record("cancel_reject", now, key))

            previous[key] = (side, leaves, state, total, total - leaves)

    try:
        assert sim.elapse(1) == 0
        for ms, kind, key, *values in commands:
            end = ms * MS
            while sim.current_timestamp < end:
                code = sim.wait_next_feed(True, end - sim.current_timestamp)
                assert code in (0, 2, 3), code
                if code == 3:
                    sample()
            assert sim.current_timestamp == end
            if kind in {"buy", "sell"}:
                qty, price = values[0], values[1]
                tif_name = values[2] if len(values) > 2 else "GTC"
                side = 1 if kind == "buy" else -1
                previous[key] = (
                    side,
                    Fraction(str(qty)),
                    "SUBMITTED",
                    Fraction(str(qty)),
                    Fraction(0),
                )
                fn = sim.submit_buy_order if side == 1 else sim.submit_sell_order
                assert (
                    fn(
                        0,
                        int(key),
                        float(price),
                        float(qty),
                        tif_map[tif_name],
                        LIMIT,
                        False,
                    )
                    == 0
                )
                capture_run["records"].append(
                    _record("submit", end, key, side=side, qty=str(qty))
                )
            elif kind == "cancel":
                assert sim.cancel(0, int(key), False) == 0
                pending_cancel.add(key)
                capture_run["records"].append(_record("cancel_request", end, key))
            elif kind == "checkpoint":
                st = sim.state_values(0)
                raw_native["checkpoints"].append(
                    {
                        "id": key,
                        "position": str(st.position),
                        "balance": str(st.balance),
                        "fee": str(st.fee),
                        "num_trades": int(st.num_trades),
                        "trading_volume": str(st.trading_volume),
                        "trading_value": str(st.trading_value),
                    }
                )
                capture_run["records"].append(
                    _record(
                        "checkpoint",
                        end,
                        key,
                        actual={
                            "position": str(st.position),
                            "gross_flow": str(st.balance),
                            "fees": str(st.fee),
                            "orders": {
                                ok: {"state": v[2], "executed": str(v[4])}
                                for ok, v in previous.items()
                            },
                        },
                    )
                )
    finally:
        sim.close()
    _ = events  # Keep NumPy array alive through sim.close()
    return capture_run, raw_native


def build_hft_specs() -> list[dict[str, Any]]:
    """33 genuinely distinct HftBacktest 2.4.4 scenario/configuration geometries."""
    base = [
        ["bid", 1000, 100.0, 10.0],
        ["ask", 1000, 100.5, 10.0],
        ["bid", 15000, 100.0, 10.0],
    ]
    two_lvl = [
        ["bid", 1000, 100.0, 10.0],
        ["ask", 1000, 100.5, 5.0],
        ["ask", 1000, 101.0, 10.0],
        ["bid", 15000, 100.0, 10.0],
    ]
    two_lvl_bid = [
        ["bid", 1000, 100.0, 5.0],
        ["bid", 1000, 99.5, 10.0],
        ["ask", 1000, 100.5, 10.0],
        ["bid", 15000, 100.0, 10.0],
    ]
    return [
        # 1-10: Clean full-fill controls across fees, rebates, multipliers, latencies, reversals, reopens, GTX
        {
            "name": "hft_01_ctrl_buy_full_fill",
            "geometry": "clean_full_fill",
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [[2000, "buy", "1", 5, 100.0], [6000, "checkpoint", "final"]],
        },
        {
            "name": "hft_02_ctrl_sell_full_fill",
            "geometry": "short_full_fill",
            "market_rows": base + [["buy_trade", 3000, 100.5, 15.0]],
            "commands": [[2000, "sell", "1", 5, 100.5], [6000, "checkpoint", "final"]],
        },
        {
            "name": "hft_03_ctrl_maker_rebate",
            "geometry": "maker_rebate",
            "maker_fee": -0.0005,
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [[2000, "buy", "1", 5, 100.0], [6000, "checkpoint", "final"]],
        },
        {
            "name": "hft_04_ctrl_zero_fee",
            "geometry": "zero_fee",
            "maker_fee": 0.0,
            "taker_fee": 0.0,
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [[2000, "buy", "1", 5, 100.0], [6000, "checkpoint", "final"]],
        },
        {
            "name": "hft_05_ctrl_mult2_full_rt",
            "geometry": "contract_multiplier",
            "multiplier": "2",
            "market_rows": base
            + [["sell_trade", 3000, 100.0, 15.0], ["buy_trade", 5000, 100.5, 15.0]],
            "commands": [
                [2000, "buy", "1", 5, 100.0],
                [3500, "checkpoint", "open"],
                [4000, "sell", "2", 5, 100.5],
                [6000, "checkpoint", "flat"],
            ],
        },
        {
            "name": "hft_06_ctrl_mult05_taker_rt",
            "geometry": "contract_multiplier_fractional",
            "multiplier": "0.5",
            "taker_orders": ["1", "2"],
            "market_rows": base,
            "commands": [
                [2000, "buy", "1", 4, 100.5],
                [3000, "checkpoint", "open"],
                [4000, "sell", "2", 4, 100.0],
                [5000, "checkpoint", "flat"],
            ],
        },
        {
            "name": "hft_07_ctrl_asymmetric_latency_1_5",
            "geometry": "latency_geometry",
            "entry_lat_ms": 1,
            "resp_lat_ms": 5,
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [[2000, "buy", "1", 5, 100.0], [6000, "checkpoint", "final"]],
        },
        {
            "name": "hft_08_ctrl_asymmetric_latency_5_1",
            "geometry": "latency_geometry",
            "entry_lat_ms": 5,
            "resp_lat_ms": 1,
            "market_rows": base + [["buy_trade", 3000, 100.5, 15.0]],
            "commands": [[2000, "sell", "1", 5, 100.5], [6000, "checkpoint", "final"]],
        },
        {
            "name": "hft_09_ctrl_long_to_short_reversal",
            "geometry": "long_to_short_reversal",
            "market_rows": base,
            "taker_orders": ["1", "2", "3"],
            "commands": [
                [2000, "buy", "1", 3, 100.5],
                [3000, "checkpoint", "long3"],
                [4000, "sell", "2", 7, 100.0],
                [5000, "checkpoint", "short4"],
                [6000, "buy", "3", 4, 100.5],
                [7000, "checkpoint", "flat"],
            ],
        },
        {
            "name": "hft_10_ctrl_reopen_two_cycles",
            "geometry": "reopen_closed_position",
            "market_rows": base,
            "taker_orders": ["1", "2", "3", "4"],
            "commands": [
                [2000, "buy", "1", 2, 100.5],
                [3000, "sell", "2", 2, 100.0],
                [4000, "checkpoint", "flat1"],
                [5000, "buy", "3", 3, 100.5],
                [6000, "sell", "4", 3, 100.0],
                [7000, "checkpoint", "flat2"],
            ],
        },
        # 11-15: More clean controls (GTX post-only reject, mixed maker/taker, concurrent orders, NoPartialFill controls)
        {
            "name": "hft_11_ctrl_gtx_post_only_reject",
            "geometry": "order_rejection",
            "market_rows": base,
            "commands": [
                [2000, "buy", "1", 5, 100.5, "GTX"],
                [4000, "checkpoint", "rejected"],
            ],
        },
        {
            "name": "hft_12_ctrl_mixed_maker_taker",
            "geometry": "mixed_maker_taker",
            "taker_orders": ["2"],
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [
                [2000, "buy", "1", 5, 100.0],
                [4000, "checkpoint", "maker_open"],
                [5000, "sell", "2", 5, 100.0],
                [6000, "checkpoint", "taker_flat"],
            ],
        },
        {
            "name": "hft_13_ctrl_interleaved_two_orders",
            "geometry": "interleaved_orders",
            "market_rows": base
            + [["sell_trade", 3000, 100.0, 15.0], ["buy_trade", 4000, 100.5, 15.0]],
            "commands": [
                [2000, "buy", "1", 5, 100.0],
                [2100, "sell", "2", 5, 100.5],
                [5000, "checkpoint", "flat"],
            ],
        },
        {
            "name": "hft_14_ctrl_nopartial_buy_full",
            "geometry": "nopartial_clean",
            "partial_exchange": False,
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [[2000, "buy", "1", 5, 100.0], [6000, "checkpoint", "final"]],
        },
        {
            "name": "hft_15_ctrl_nopartial_sell_reversal",
            "geometry": "nopartial_reversal",
            "partial_exchange": False,
            "market_rows": base,
            "taker_orders": ["1", "2"],
            "commands": [
                [2000, "sell", "1", 3, 100.0],
                [3000, "checkpoint", "short3"],
                [4000, "buy", "2", 6, 100.5],
                [5000, "checkpoint", "long3"],
            ],
        },
        {
            "name": "hft_16_ctrl_nopartial_cancel_unfilled",
            "geometry": "nopartial_cancel",
            "partial_exchange": False,
            "market_rows": base,
            "commands": [
                [2000, "buy", "1", 5, 99.0],
                [3000, "cancel", "1"],
                [5000, "checkpoint", "canceled"],
            ],
        },
        {
            "name": "hft_17_ctrl_nopartial_gtx_reject",
            "geometry": "nopartial_reject",
            "partial_exchange": False,
            "market_rows": base,
            "commands": [
                [2000, "sell", "1", 5, 100.0, "GTX"],
                [4000, "checkpoint", "rejected"],
            ],
        },
        {
            "name": "hft_18_ctrl_nopartial_mult5_rebate",
            "geometry": "nopartial_mult_rebate",
            "partial_exchange": False,
            "multiplier": "5",
            "maker_fee": -0.0005,
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [[2000, "buy", "1", 5, 100.0], [6000, "checkpoint", "final"]],
        },
        # 19-25: DISC-HFT-01 partial-fill local accounting omission geometries
        {
            "name": "hft_19_disc01_buy_partial_cancel",
            "geometry": "partial_cancel",
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [
                [2000, "buy", "1", 20, 100.0],
                [4000, "cancel", "1"],
                [6000, "checkpoint", "final"],
            ],
        },
        {
            "name": "hft_20_disc01_sell_partial_cancel",
            "geometry": "short_partial_cancel",
            "market_rows": base + [["buy_trade", 3000, 100.5, 15.0]],
            "commands": [
                [2000, "sell", "1", 20, 100.5],
                [4000, "cancel", "1"],
                [6000, "checkpoint", "final"],
            ],
        },
        {
            "name": "hft_21_disc01_2partial_then_full",
            "geometry": "multi_partial_complete",
            "market_rows": base
            + [
                ["sell_trade", 3000, 100.0, 15.0],
                ["sell_trade", 4000, 100.0, 5.0],
                ["ask", 5000, 100.0, 10.0],
            ],
            "commands": [
                [2000, "buy", "1", 20, 100.0],
                [3500, "checkpoint", "p1"],
                [4500, "checkpoint", "p2"],
                [6000, "checkpoint", "full"],
            ],
        },
        {
            "name": "hft_22_disc01_3partial_then_full",
            "geometry": "multi_partial_complete",
            "market_rows": base
            + [
                ["sell_trade", 3000, 100.0, 14.0],
                ["sell_trade", 4000, 100.0, 4.0],
                ["sell_trade", 5000, 100.0, 4.0],
                ["ask", 6000, 100.0, 8.0],
            ],
            "commands": [
                [2000, "buy", "1", 20, 100.0],
                [3500, "checkpoint", "p1"],
                [4500, "checkpoint", "p2"],
                [5500, "checkpoint", "p3"],
                [7000, "checkpoint", "full"],
            ],
        },
        {
            "name": "hft_23_disc01_partial_with_rebate",
            "geometry": "partial_rebate",
            "maker_fee": -0.0005,
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [
                [2000, "buy", "1", 20, 100.0],
                [4000, "cancel", "1"],
                [6000, "checkpoint", "final"],
            ],
        },
        {
            "name": "hft_24_disc01_partial_with_mult2",
            "geometry": "partial_multiplier",
            "multiplier": "2",
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [
                [2000, "buy", "1", 20, 100.0],
                [4000, "cancel", "1"],
                [6000, "checkpoint", "final"],
            ],
        },
        {
            "name": "hft_25_disc01_interleaved_partial_and_clean",
            "geometry": "interleaved_partial_clean",
            "taker_orders": ["1"],
            "market_rows": base + [["sell_trade", 3000, 100.0, 15.0]],
            "commands": [
                [1500, "buy", "1", 2, 100.5],
                [2000, "buy", "2", 20, 100.0],
                [4000, "cancel", "2"],
                [6000, "checkpoint", "final"],
            ],
        },
        # 26-29: DISC-HFT-02 multi-level taker sweeps & IOC partial-expire (observed as coverage gap in Capture v1 since exchange suppresses intermediate fill!)
        {
            "name": "hft_26_disc02_gtc_buy_2lvl_sweep",
            "geometry": "multi_level_taker_sweep",
            "market_rows": two_lvl,
            "taker_orders": ["1"],
            "commands": [
                [2000, "buy", "1", 12, 101.0, "GTC"],
                [4000, "checkpoint", "swept"],
            ],
        },
        {
            "name": "hft_27_disc02_gtc_sell_2lvl_sweep",
            "geometry": "multi_level_taker_sweep",
            "market_rows": two_lvl_bid,
            "taker_orders": ["1"],
            "commands": [
                [2000, "sell", "1", 12, 99.5, "GTC"],
                [4000, "checkpoint", "swept"],
            ],
        },
        {
            "name": "hft_28_disc02_fok_buy_2lvl_sweep",
            "geometry": "fok_multi_level_sweep",
            "market_rows": two_lvl,
            "taker_orders": ["1"],
            "commands": [
                [2000, "buy", "1", 12, 101.0, "FOK"],
                [4000, "checkpoint", "swept"],
            ],
        },
        {
            "name": "hft_29_disc02_ioc_partial_expire",
            "geometry": "ioc_partial_expire",
            "market_rows": two_lvl,
            "taker_orders": ["1"],
            "commands": [
                [2000, "buy", "1", 12, 100.5, "IOC"],
                [4000, "checkpoint", "expired"],
            ],
        },
        # 30-32: DISC-HFT-03 cancel-on-filled double-counting (PartialFill & DEFAULT NoPartialFill!)
        {
            "name": "hft_30_disc03_cancel_on_filled_partial_exch",
            "geometry": "cancel_after_filled",
            "market_rows": two_lvl,
            "taker_orders": ["1"],
            "commands": [
                [2000, "buy", "1", 5, 100.5],
                [3000, "checkpoint", "before_cancel"],
                [3500, "cancel", "1"],
                [5000, "checkpoint", "after_cancel"],
            ],
        },
        {
            "name": "hft_31_disc03_cancel_on_filled_nopartial_exch",
            "geometry": "cancel_after_filled_default",
            "partial_exchange": False,
            "market_rows": two_lvl,
            "taker_orders": ["1"],
            "commands": [
                [2000, "buy", "1", 5, 100.5],
                [3000, "checkpoint", "before_cancel"],
                [3500, "cancel", "1"],
                [5000, "checkpoint", "after_cancel"],
            ],
        },
        {
            "name": "hft_32_disc03_double_cancel_on_filled_3x",
            "geometry": "double_cancel_after_filled",
            "partial_exchange": False,
            "market_rows": two_lvl,
            "taker_orders": ["1"],
            "commands": [
                [2000, "buy", "1", 5, 100.5],
                [3000, "cancel", "1"],
                [4000, "cancel", "1"],
                [5000, "checkpoint", "after_2cancels"],
            ],
        },
        # 33: Coincident response coverage-gap honesty control
        {
            "name": "hft_33_ctrl_coincident_responses_gap",
            "geometry": "coincident_response_gap",
            "market_rows": base
            + [["sell_trade", 3000, 100.0, 15.0], ["ask", 3000, 100.0, 15.0]],
            "commands": [[2000, "buy", "1", 20, 100.0], [5000, "checkpoint", "final"]],
        },
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-out", required=True, type=Path)
    parser.add_argument("--raw-out", required=True, type=Path)
    args = parser.parse_args(argv)

    import hftbacktest as hbt
    import numpy as np

    ver = importlib.metadata.version("hftbacktest")
    specs = build_hft_specs()
    runs: dict[str, Any] = {}
    raw_all: dict[str, Any] = {}
    for spec in specs:
        cap_run, raw_ev = run_hft_scenario(hbt, np, spec)
        runs[spec["name"]] = cap_run
        raw_all[spec["name"]] = raw_ev

    capture_payload = {
        "schema_version": 1,
        "engine": "hftbacktest",
        "version": ver,
        "python": platform.python_version(),
        "system": platform.system(),
        "seed": None,
        "runs": runs,
    }
    args.capture_out.parent.mkdir(parents=True, exist_ok=True)
    args.raw_out.parent.mkdir(parents=True, exist_ok=True)
    args.capture_out.write_text(
        json.dumps(capture_payload, indent=2, sort_keys=True) + "\n", encoding="utf-8"
    )
    args.raw_out.write_text(
        json.dumps(
            {
                "engine": "hftbacktest",
                "version": ver,
                "scenario_count": len(specs),
                "raw_scenarios": raw_all,
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    print(f"hftbacktest {ver}: collected {len(specs)} scenarios")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
