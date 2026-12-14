"""Declarative 36-scenario native Backtrader 1.9.78.123 campaign collector (M4.5).

Runs inside the isolated Backtrader 1.9.78.123 Python 3.12 environment.
Separates raw native broker/order/trade observations (`raw_native`) from
normalized Capture v1 traces (`capture`).
"""

from __future__ import annotations

import argparse
import csv
import importlib.metadata
import json
import platform
import tempfile
from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any

DAY_NS = 86_400_000_000_000
EPOCH_DAY = date(1970, 1, 1).toordinal()


def _day_ns(d: date) -> int:
    return (d.toordinal() - EPOCH_DAY) * DAY_NS


def _dec(v: object) -> Decimal:
    return Decimal(str(v))


def _write_bars_csv(path: Path, prices: list[float]) -> None:
    start = date(2024, 1, 2)
    with path.open("w", newline="", encoding="utf-8") as fh:
        w = csv.writer(fh)
        w.writerow(
            ["datetime", "open", "high", "low", "close", "volume", "openinterest"]
        )
        for i, px in enumerate(prices):
            d = start + timedelta(days=i)
            w.writerow(
                [
                    d.isoformat(),
                    f"{px:.4f}",
                    f"{px + 2.0:.4f}",
                    f"{max(1.0, px - 2.0):.4f}",
                    f"{px:.4f}",
                    "1000",
                    "0",
                ]
            )


def run_backtrader_scenario(
    bt: Any, spec: dict[str, Any], work_dir: Path
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Run one declarative Backtrader scenario; return (capture_run, raw_native_evidence)."""
    prices = spec["prices"]
    commands = spec["commands"]
    starting_cash = str(spec.get("starting_cash", "100000"))
    commission_rate = str(spec.get("commission_rate", "0.001"))
    fill_cap = spec.get("fill_cap")
    multiplier = str(spec.get("multiplier", "1"))
    stocklike = bool(spec.get("stocklike", True))
    currency = spec.get("currency", "USD")

    csv_path = work_dir / f"{spec['name']}.csv"
    _write_bars_csv(csv_path, prices)

    orders_at: dict[int, list] = defaultdict(list)
    for bar, action, key, *args in commands:
        orders_at[bar].append((action, key, args))

    capture_run: dict[str, Any] = {
        "currency": currency,
        "basis": "linear_average_cost",
        "multiplier": multiplier,
        "instrument": f"SYNTH-BT-{spec['name']}",
        "records": [],
        "coverage": [],
        "checkpoints": [row[2] for row in commands if row[1] == "checkpoint"],
    }
    raw_native: dict[str, Any] = {
        "scenario": spec["name"],
        "geometry": spec["geometry"],
        "adapter_assumptions": {
            "stocklike": stocklike,
            "multiplier": multiplier,
            "commission_rate": commission_rate,
            "fill_cap": fill_cap,
            "starting_cash": starting_cash,
            "gross_flow_derived_from_cash_plus_fees": stocklike,
        },
        "notifications": [],
        "checkpoints": [],
        "trade_notifications": [],
    }

    lifecycle = {
        "Submitted": "SUBMITTED",
        "Accepted": "OPEN",
        "Partial": "PARTIAL",
        "Completed": "FILLED",
        "Canceled": "CANCELED",
        "Rejected": "REJECTED",
        "Margin": "REJECTED",
    }
    acknowledgments = {
        "Accepted": "accept",
        "Canceled": "cancel_ack",
        "Rejected": "reject",
        "Margin": "reject",
    }

    class Probe(bt.Strategy):
        def __init__(self):
            self.orders = {}
            self.aliases = {}
            self.fill_counts = defaultdict(int)
            self.observed_qty = defaultdict(Decimal)
            self.last_status = {}

        def emit(self, kind, key, **fields):
            capture_run["records"].append(
                {
                    "kind": kind,
                    "ts_ns": _day_ns(self.data.datetime.date(0)),
                    ("id" if kind == "checkpoint" else "order"): key,
                    **fields,
                }
            )

        def notify_order(self, order):
            key = self.aliases[order.ref]
            status = order.getstatusname()
            self.last_status[key] = status
            cumulative = _dec(order.executed.size)
            bits = list(order.executed.iterpending())
            previous = self.observed_qty[key]
            delta = sum((_dec(bit.size) for bit in bits), Decimal(0))
            if cumulative != previous + delta:
                capture_run["coverage"].append(
                    f"{key}: cumulative size disagrees with execution bits"
                )
            self.observed_qty[key] = cumulative
            if status not in lifecycle or (
                bits and status not in {"Partial", "Completed"}
            ):
                capture_run["coverage"].append(
                    f"{key}: unsupported notification {status}"
                )
            raw_native["notifications"].append(
                {
                    "order": key,
                    "status": status,
                    "ts_ns": _day_ns(self.data.datetime.date(0)),
                    "cumulative_signed_qty": str(cumulative),
                    "cumulative_commission": str(order.executed.comm),
                    "order_executed_pnl": str(order.executed.pnl),
                    "pending_bits": len(bits),
                }
            )
            for bit in bits:
                self.fill_counts[key] += 1
                self.emit(
                    "fill",
                    key,
                    id=f"{key}:{self.fill_counts[key]}",
                    event_ns=_day_ns(bt.num2date(bit.dt).date()),
                    side=1 if bit.size > 0 else -1,
                    qty=str(abs(bit.size)),
                    price=str(bit.price),
                    fee=str(bit.comm),
                    currency=currency,
                )
            if status in acknowledgments:
                self.emit(acknowledgments[status], key)

        def notify_trade(self, trade):
            raw_native["trade_notifications"].append(
                {
                    "ts_ns": _day_ns(self.data.datetime.date(0)),
                    "open": trade.justopened,
                    "closed": trade.isclosed,
                    "gross_pnl": str(trade.pnl),
                    "net_pnl": str(trade.pnlcomm),
                }
            )

        def checkpoint(self, key):
            native_orders = {}
            fees = Decimal(0)
            for alias, order in self.orders.items():
                status = order.getstatusname()
                signed_qty = _dec(order.executed.size)
                if (
                    self.last_status.get(alias) != status
                    or self.observed_qty[alias] != signed_qty
                ):
                    capture_run["coverage"].append(
                        f"{alias}: broker state ahead of capture"
                    )
                native_orders[alias] = {
                    "state": lifecycle.get(status, status),
                    "executed": str(abs(signed_qty)),
                }
                fees += _dec(order.executed.comm)
            cash = _dec(self.broker.getcash())
            pnl = sum(
                (_dec(order.executed.pnl) for order in self.orders.values()),
                start=Decimal(0),
            )
            raw_native["checkpoints"].append(
                {
                    "id": key,
                    "cash": str(cash),
                    "execution_pnl": str(pnl),
                    "position": str(self.position.size),
                    "position_price": str(self.position.price),
                }
            )
            actual: dict[str, Any] = {
                "position": str(self.position.size),
                "fees": str(fees),
                "realized_gross": str(pnl),
                "realized_net": str(pnl - fees),
                "orders": native_orders,
            }
            if stocklike:
                actual["gross_flow"] = str(cash - _dec(starting_cash) + fees)
            self.emit("checkpoint", key, actual=actual)

        def next(self):
            for action, key, args in orders_at[len(self)]:
                if action == "checkpoint":
                    self.checkpoint(key)
                elif action == "cancel":
                    self.emit("cancel_request", key)
                    self.cancel(self.orders[key])
                else:
                    side, quantity = {"buy": 1, "sell": -1}[action], args[0]
                    limit_px = args[1] if len(args) > 1 else None
                    self.emit("submit", key, side=side, qty=str(quantity))
                    fn = self.buy if side == 1 else self.sell
                    if limit_px is None:
                        order = fn(size=quantity)
                    else:
                        order = fn(
                            size=quantity, exectype=bt.Order.Limit, price=limit_px
                        )
                    self.orders[key] = order
                    self.aliases[order.ref] = key

    cerebro = bt.Cerebro(stdstats=False)
    cerebro.adddata(
        bt.feeds.GenericCSVData(
            dataname=str(csv_path),
            dtformat="%Y-%m-%d",
            datetime=0,
            open=1,
            high=2,
            low=3,
            close=4,
            volume=5,
            openinterest=6,
            timeframe=bt.TimeFrame.Days,
        )
    )
    cerebro.broker.setcash(float(starting_cash))
    if stocklike:
        cerebro.broker.setcommission(
            commission=float(commission_rate),
            commtype=bt.CommInfoBase.COMM_PERC,
            stocklike=True,
        )
    else:
        cerebro.broker.setcommission(
            commission=float(commission_rate),
            mult=float(multiplier),
            margin=100.0,
            commtype=bt.CommInfoBase.COMM_FIXED,
            stocklike=False,
        )
    if fill_cap is not None:
        cerebro.broker.set_filler(bt.broker.fillers.FixedSize(size=fill_cap))
    cerebro.addstrategy(Probe)
    cerebro.run()
    return capture_run, raw_native


def build_backtrader_specs() -> list[dict[str, Any]]:
    """36 genuinely distinct Backtrader scenario/configuration geometries."""
    up = [100, 102, 105, 108, 111, 115, 118, 120, 124, 127, 130, 132]
    down = [120, 118, 115, 111, 108, 104, 100, 97, 94, 90, 88, 85]
    v_shape = [100, 96, 92, 90, 95, 101, 108, 114, 110, 105, 102, 106]
    w_shape = [100, 105, 98, 107, 95, 109, 102, 112, 104, 115, 108, 116]
    flat = [100.0] * 12

    return [
        # 1-4: Fee rounding & commission variants
        {
            "name": "bt_01_long_rt_zero_fee",
            "geometry": "zero_fee",
            "prices": up,
            "commission_rate": "0.0",
            "commands": [
                [1, "buy", "b1", 3],
                [3, "checkpoint", "open"],
                [4, "sell", "s1", 3],
                [6, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_02_long_rt_std_fee",
            "geometry": "std_fee",
            "prices": up,
            "commission_rate": "0.001",
            "commands": [
                [1, "buy", "b1", 3],
                [3, "checkpoint", "open"],
                [4, "sell", "s1", 3],
                [6, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_03_long_rt_high_fee_rounding",
            "geometry": "fee_rounding",
            "prices": v_shape,
            "commission_rate": "0.00033",
            "commands": [
                [1, "buy", "b1", 7],
                [3, "checkpoint", "open"],
                [5, "sell", "s1", 7],
                [7, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_04_short_rt_high_fee",
            "geometry": "short_round_trip",
            "prices": down,
            "commission_rate": "0.0025",
            "commands": [
                [1, "sell", "s1", 4],
                [3, "checkpoint", "open"],
                [5, "buy", "b1", 4],
                [7, "checkpoint", "flat"],
            ],
        },
        # 5-8: Partial fills at distinct prices (FixedSize 1, 2, 3)
        {
            "name": "bt_05_partial_3chunks_rising",
            "geometry": "multi_partial_distinct_prices",
            "prices": up,
            "fill_cap": 2,
            "commands": [
                [1, "buy", "b1", 6],
                [3, "checkpoint", "p1"],
                [4, "checkpoint", "p2"],
                [5, "checkpoint", "filled"],
            ],
        },
        {
            "name": "bt_06_partial_4chunks_vshape",
            "geometry": "multi_partial_distinct_prices",
            "prices": v_shape,
            "fill_cap": 1,
            "commands": [
                [1, "buy", "b1", 4],
                [3, "checkpoint", "p2"],
                [6, "checkpoint", "filled"],
                [7, "sell", "s1", 4],
                [12, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_07_short_partial_3chunks",
            "geometry": "short_multi_partial",
            "prices": down,
            "fill_cap": 3,
            "commands": [
                [1, "sell", "s1", 9],
                [3, "checkpoint", "p1"],
                [5, "checkpoint", "filled"],
            ],
        },
        {
            "name": "bt_08_partial_buy_then_partial_sell",
            "geometry": "partial_round_trip",
            "prices": w_shape,
            "fill_cap": 2,
            "commands": [
                [1, "buy", "b1", 6],
                [5, "checkpoint", "long"],
                [6, "sell", "s1", 6],
                [10, "checkpoint", "flat"],
            ],
        },
        # 9-12: Partial + cancel & cancel near final execution
        {
            "name": "bt_09_long_partial_cancel",
            "geometry": "partial_cancel",
            "prices": up,
            "fill_cap": 2,
            "commands": [
                [1, "buy", "b1", 6],
                [3, "cancel", "b1"],
                [5, "checkpoint", "canceled"],
            ],
        },
        {
            "name": "bt_10_short_partial_cancel",
            "geometry": "short_partial_cancel",
            "prices": down,
            "fill_cap": 2,
            "commands": [
                [1, "sell", "s1", 6],
                [3, "cancel", "s1"],
                [5, "checkpoint", "canceled"],
            ],
        },
        {
            "name": "bt_11_cancel_near_final_exec",
            "geometry": "cancel_near_completion",
            "prices": up,
            "fill_cap": 2,
            "commands": [
                [1, "buy", "b1", 8],
                [3, "checkpoint", "p2"],
                [4, "cancel", "b1"],
                [6, "checkpoint", "after_cancel"],
            ],
        },
        {
            "name": "bt_12_cancel_unfilled_limit",
            "geometry": "cancel_unfilled",
            "prices": up,
            "commands": [
                [1, "buy", "b1", 5, 50.0],
                [3, "cancel", "b1"],
                [5, "checkpoint", "canceled"],
            ],
        },
        # 13-18: Reversals (long->short, short->long, multi-reversal, partial reversal)
        {
            "name": "bt_13_rev_long_to_short_single",
            "geometry": "long_to_short_reversal",
            "prices": up,
            "commands": [
                [1, "buy", "b1", 3],
                [3, "checkpoint", "long"],
                [4, "sell", "s1", 7],
                [6, "checkpoint", "short"],
                [7, "buy", "b2", 4],
                [9, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_14_rev_short_to_long_single",
            "geometry": "short_to_long_reversal",
            "prices": down,
            "commands": [
                [1, "sell", "s1", 4],
                [3, "checkpoint", "short"],
                [4, "buy", "b1", 9],
                [6, "checkpoint", "long"],
                [7, "sell", "s2", 5],
                [9, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_15_double_reversal",
            "geometry": "double_reversal",
            "prices": w_shape,
            "commands": [
                [1, "buy", "b1", 2],
                [3, "sell", "s1", 5],
                [5, "checkpoint", "short"],
                [6, "buy", "b2", 6],
                [8, "checkpoint", "long"],
                [9, "sell", "s2", 3],
                [11, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_16_triple_reversal_wshape",
            "geometry": "triple_reversal",
            "prices": w_shape,
            "commands": [
                [1, "buy", "o1", 2],
                [2, "sell", "o2", 4],
                [4, "buy", "o3", 5],
                [6, "sell", "o4", 6],
                [8, "checkpoint", "short3"],
                [9, "buy", "o5", 3],
                [11, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_17_partial_reversal_long_short",
            "geometry": "partial_reversal",
            "prices": v_shape,
            "fill_cap": 2,
            "commands": [
                [1, "buy", "b1", 4],
                [4, "checkpoint", "long4"],
                [5, "sell", "s1", 6],
                [9, "checkpoint", "short2"],
            ],
        },
        {
            "name": "bt_18_partial_reversal_short_long",
            "geometry": "partial_reversal",
            "prices": w_shape,
            "fill_cap": 2,
            "commands": [
                [1, "sell", "s1", 4],
                [4, "checkpoint", "short4"],
                [5, "buy", "b1", 6],
                [9, "checkpoint", "long2"],
            ],
        },
        # 19-22: Position reopening & multi-cycle round trips
        {
            "name": "bt_19_reopen_two_long_cycles",
            "geometry": "reopen_closed_position",
            "prices": up,
            "commands": [
                [1, "buy", "b1", 3],
                [3, "sell", "s1", 3],
                [5, "checkpoint", "flat1"],
                [6, "buy", "b2", 5],
                [8, "sell", "s2", 5],
                [10, "checkpoint", "flat2"],
            ],
        },
        {
            "name": "bt_20_reopen_long_then_short",
            "geometry": "reopen_opposite_side",
            "prices": v_shape,
            "commands": [
                [1, "buy", "b1", 4],
                [3, "sell", "s1", 4],
                [5, "checkpoint", "flat1"],
                [6, "sell", "s2", 4],
                [8, "buy", "b2", 4],
                [10, "checkpoint", "flat2"],
            ],
        },
        {
            "name": "bt_21_reopen_three_cycles_flat_px",
            "geometry": "reopen_three_cycles",
            "prices": flat,
            "commands": [
                [1, "buy", "b1", 2],
                [2, "sell", "s1", 2],
                [4, "buy", "b2", 3],
                [5, "sell", "s2", 3],
                [7, "buy", "b3", 1],
                [8, "sell", "s3", 1],
                [10, "checkpoint", "flat3"],
            ],
        },
        {
            "name": "bt_22_scale_in_scale_out_reopen",
            "geometry": "scale_in_out_reopen",
            "prices": w_shape,
            "commands": [
                [1, "buy", "b1", 2],
                [2, "buy", "b2", 3],
                [4, "sell", "s1", 2],
                [5, "checkpoint", "rem3"],
                [6, "sell", "s2", 3],
                [8, "checkpoint", "flat"],
                [9, "buy", "b3", 4],
                [11, "checkpoint", "reopen4"],
            ],
        },
        # 23-26: Multiple concurrent & interleaved orders
        {
            "name": "bt_23_concurrent_two_buys",
            "geometry": "concurrent_orders",
            "prices": up,
            "commands": [
                [1, "buy", "b1", 2],
                [1, "buy", "b2", 3],
                [3, "checkpoint", "both_filled"],
            ],
        },
        {
            "name": "bt_24_concurrent_buy_and_sell",
            "geometry": "concurrent_opposite_orders",
            "prices": w_shape,
            "commands": [
                [1, "buy", "b1", 5],
                [1, "sell", "s1", 2],
                [3, "checkpoint", "net3"],
                [5, "sell", "s2", 3],
                [7, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_25_interleaved_three_orders_partial",
            "geometry": "interleaved_partial_orders",
            "prices": v_shape,
            "fill_cap": 2,
            "commands": [
                [1, "buy", "b1", 4],
                [2, "buy", "b2", 4],
                [3, "sell", "s1", 2],
                [6, "checkpoint", "mid"],
                [9, "checkpoint", "end"],
            ],
        },
        {
            "name": "bt_26_concurrent_limit_mix_cancel",
            "geometry": "interleaved_limit_cancel",
            "prices": v_shape,
            "commands": [
                [1, "buy", "b1", 3, 95.0],
                [1, "buy", "b2", 4, 50.0],
                [4, "cancel", "b2"],
                [6, "checkpoint", "after"],
            ],
        },
        # 27-29: Order rejections (margin rejections)
        {
            "name": "bt_27_margin_reject_buy",
            "geometry": "order_rejection",
            "prices": up,
            "starting_cash": "500",
            "commands": [[1, "buy", "big_b", 50], [3, "checkpoint", "rejected"]],
        },
        {
            "name": "bt_28_margin_reject_then_valid_order",
            "geometry": "reject_then_valid",
            "prices": up,
            "starting_cash": "500",
            "commands": [
                [1, "buy", "big_b", 50],
                [3, "checkpoint", "after_rej"],
                [4, "buy", "ok_b", 2],
                [6, "checkpoint", "after_ok"],
            ],
        },
        {
            "name": "bt_29_valid_then_margin_reject",
            "geometry": "valid_then_reject",
            "prices": up,
            "starting_cash": "350",
            "commands": [
                [1, "buy", "ok_b", 2],
                [3, "checkpoint", "after_ok"],
                [4, "buy", "big_b", 50],
                [6, "checkpoint", "after_rej"],
            ],
        },
        # 30-32: Dense multi-checkpoint progressions (5-6 checkpoints)
        {
            "name": "bt_30_dense_6_checkpoints_scale",
            "geometry": "dense_checkpoints",
            "prices": w_shape,
            "commands": [
                [1, "buy", "b1", 2],
                [2, "checkpoint", "c1"],
                [3, "buy", "b2", 3],
                [4, "checkpoint", "c2"],
                [5, "sell", "s1", 2],
                [6, "checkpoint", "c3"],
                [7, "sell", "s2", 5],
                [8, "checkpoint", "c4"],
                [9, "buy", "b3", 2],
                [10, "checkpoint", "c5"],
                [11, "checkpoint", "c6"],
            ],
        },
        {
            "name": "bt_31_dense_5_checkpoints_partial",
            "geometry": "dense_checkpoints_partial",
            "prices": up,
            "fill_cap": 1,
            "commands": [
                [1, "buy", "b1", 5],
                [2, "checkpoint", "c1"],
                [3, "checkpoint", "c2"],
                [4, "checkpoint", "c3"],
                [5, "checkpoint", "c4"],
                [7, "checkpoint", "c5"],
            ],
        },
        {
            "name": "bt_32_same_bar_multi_submit_and_cp",
            "geometry": "same_bar_burst",
            "prices": v_shape,
            "commands": [
                [1, "buy", "b1", 1],
                [1, "buy", "b2", 2],
                [1, "buy", "b3", 3],
                [3, "checkpoint", "c1"],
                [4, "sell", "s1", 6],
                [6, "checkpoint", "c2"],
            ],
        },
        # 33-36: Futures contract multipliers (stocklike=False, mult=2, 5, 10, fixed commission)
        {
            "name": "bt_33_futures_mult2_long_rt",
            "geometry": "contract_multiplier",
            "prices": up,
            "stocklike": False,
            "multiplier": "2",
            "commission_rate": "1.5",
            "commands": [
                [1, "buy", "b1", 3],
                [3, "checkpoint", "open"],
                [4, "sell", "s1", 3],
                [6, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_34_futures_mult5_short_rt",
            "geometry": "contract_multiplier",
            "prices": down,
            "stocklike": False,
            "multiplier": "5",
            "commission_rate": "2.0",
            "commands": [
                [1, "sell", "s1", 2],
                [3, "checkpoint", "open"],
                [5, "buy", "b1", 2],
                [7, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_35_futures_mult10_reversal",
            "geometry": "contract_multiplier_reversal",
            "prices": v_shape,
            "stocklike": False,
            "multiplier": "10",
            "commission_rate": "0.5",
            "commands": [
                [1, "buy", "b1", 2],
                [3, "checkpoint", "long"],
                [4, "sell", "s1", 5],
                [6, "checkpoint", "short"],
                [7, "buy", "b2", 3],
                [9, "checkpoint", "flat"],
            ],
        },
        {
            "name": "bt_36_futures_mult2_partial_cancel",
            "geometry": "contract_multiplier_partial",
            "prices": up,
            "stocklike": False,
            "multiplier": "2",
            "commission_rate": "1.0",
            "fill_cap": 2,
            "commands": [
                [1, "buy", "b1", 6],
                [3, "cancel", "b1"],
                [5, "checkpoint", "canceled"],
            ],
        },
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-out", required=True, type=Path)
    parser.add_argument("--raw-out", required=True, type=Path)
    args = parser.parse_args(argv)

    import backtrader as bt

    ver = importlib.metadata.version("backtrader")
    specs = build_backtrader_specs()
    runs: dict[str, Any] = {}
    raw_all: dict[str, Any] = {}
    with tempfile.TemporaryDirectory() as td:
        work = Path(td)
        for spec in specs:
            cap_run, raw_ev = run_backtrader_scenario(bt, spec, work)
            runs[spec["name"]] = cap_run
            raw_all[spec["name"]] = raw_ev

    capture_payload = {
        "schema_version": 1,
        "engine": "backtrader",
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
                "engine": "backtrader",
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
    print(f"backtrader {ver}: collected {len(specs)} scenarios")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
