"""Adversarial native conformance probes for Backtrader 1.9.78.123 (Track E/I).

Runs offline inside the isolated Backtrader 1.9.78.123 interpreter against
synthetic daily OHLCV bars (`experiments/ce03/bars.csv`). Exercises:
1. short_round_trip: sell short 2 @ 100, cover 2 @ 110 (loss)
2. single_order_reversal_long_to_short: buy 2 @ 100, sell 5 @ 110 (reverses +2 -> -3), buy 3 @ 112
3. multi_partial_reversal: buy 4 with FixedSize(2) filler (2 @ 100, 2 @ 103), sell 6 with FixedSize(2) (reversing +4 -> -2 across bars!)
4. zero_commission_round_trip: zero commission control
5. margin_rejection: order exceeding starting cash to inspect Backtrader Margin status
"""

from __future__ import annotations

import json
import platform
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
BARS_CSV = ROOT / "experiments/ce03/bars.csv"
DAY_NS = 86_400_000_000_000
EPOCH_DAY = date(1970, 1, 1).toordinal()


def _day_ns(day: date) -> int:
    return (day.toordinal() - EPOCH_DAY) * DAY_NS


def _dec(val: object) -> Decimal:
    return Decimal(str(val))


def run_backtrader_case(
    bt,
    *,
    commands: list[list],
    starting_cash: str = "100000",
    commission_rate: str = "0.001",
    fill_cap: int | None = None,
    currency: str = "USD",
) -> dict:
    orders_at: dict[int, list] = defaultdict(list)
    for bar, action, key, *args in commands:
        orders_at[bar].append((action, key, args))

    run: dict = {
        "currency": currency,
        "basis": "linear_average_cost",
        "multiplier": "1",
        "instrument": "SYNTH-BT",
        "records": [],
        "coverage": [],
        "checkpoints": [row[2] for row in commands if row[1] == "checkpoint"],
        "native": {"notifications": [], "checkpoints": [], "trade_notifications": []},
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
            run["records"].append(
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
                run["coverage"].append(
                    f"{key}: cumulative size disagrees with execution bits"
                )
            self.observed_qty[key] = cumulative
            if status not in lifecycle or (
                bits and status not in {"Partial", "Completed"}
            ):
                run["coverage"].append(f"{key}: unsupported notification {status}")
            run["native"]["notifications"].append(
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
            run["native"]["trade_notifications"].append(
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
                    run["coverage"].append(
                        f"{alias}: broker state is ahead of the capture"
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
            run["native"]["checkpoints"].append(
                {
                    "id": key,
                    "cash": str(cash),
                    "execution_pnl": str(pnl),
                    "position": str(self.position.size),
                    "position_price": str(self.position.price),
                }
            )
            self.emit(
                "checkpoint",
                key,
                actual={
                    "position": str(self.position.size),
                    "gross_flow": str(cash - _dec(starting_cash) + fees),
                    "fees": str(fees),
                    "realized_gross": str(pnl),
                    "realized_net": str(pnl - fees),
                    "orders": native_orders,
                },
            )

        def next(self):
            for action, key, args in orders_at[len(self)]:
                if action == "checkpoint":
                    self.checkpoint(key)
                elif action == "cancel":
                    self.emit("cancel_request", key)
                    self.cancel(self.orders[key])
                else:
                    side, quantity = {"buy": 1, "sell": -1}[action], args[0]
                    self.emit("submit", key, side=side, qty=str(quantity))
                    order = getattr(self, action)(size=quantity)
                    self.orders[key] = order
                    self.aliases[order.ref] = key

        def stop(self):
            for alias, order in self.orders.items():
                if (
                    order.alive()
                    or self.last_status.get(alias) != order.getstatusname()
                ):
                    run["coverage"].append(
                        f"{alias}: terminal lifecycle was not confirmed"
                    )
                if self.fill_counts[alias] != len(order.executed.exbits):
                    run["coverage"].append(
                        f"{alias}: execution bit count differs from broker"
                    )

    engine = bt.Cerebro(stdstats=False, maxcpus=1, cheat_on_open=False)
    engine.adddata(
        bt.feeds.GenericCSVData(
            dataname=str(BARS_CSV), dtformat="%Y-%m-%d", openinterest=-1
        )
    )
    engine.addstrategy(Probe)
    engine.broker.setcash(float(starting_cash))
    engine.broker.setcommission(
        commission=float(commission_rate),
        percabs=True,
        stocklike=True,
        mult=1,
    )
    if fill_cap is not None:
        engine.broker.set_filler(bt.fillers.FixedSize(size=fill_cap))
    engine.run()
    return run


def main() -> int:
    import backtrader as bt

    if bt.__version__ != "1.9.78.123":
        raise SystemExit(f"Expected Backtrader 1.9.78.123, got {bt.__version__}")

    # bars.csv has 5 bars (len(self) == 1..5): opens 99, 100, 103, 110, 112
    # Orders submitted on bar k execute at open of bar k+1!
    cases = {
        "short_round_trip": {
            "commands": [
                [1, "sell", "short_open", 2],
                [2, "checkpoint", "short_opened"],
                [3, "buy", "short_cover", 2],
                [4, "checkpoint", "short_closed"],
            ],
        },
        "single_order_reversal_long_to_short": {
            "commands": [
                [1, "buy", "open_long", 2],
                [2, "checkpoint", "long_open"],
                [2, "sell", "reverse_short", 5],
                [3, "checkpoint", "reversed_short"],
                [3, "buy", "flatten_short", 3],
                [4, "checkpoint", "flattened"],
            ],
        },
        "multi_partial_reversal": {
            "fill_cap": 2,
            "commands": [
                [1, "buy", "build_long", 2],
                [2, "checkpoint", "long_filled"],
                [2, "sell", "reverse_5", 5],
                [3, "checkpoint", "flat_after_partial_1"],
                [4, "checkpoint", "short_after_partial_2"],
                [5, "checkpoint", "short_filled"],
            ],
        },
        "zero_commission_round_trip": {
            "commission_rate": "0.0",
            "commands": [
                [1, "buy", "entry", 3],
                [2, "checkpoint", "opened"],
                [3, "sell", "exit", 3],
                [4, "checkpoint", "closed"],
            ],
        },
        "margin_rejection": {
            "starting_cash": "150",
            "commands": [
                [1, "buy", "too_big", 5],
                [2, "checkpoint", "after_reject"],
            ],
        },
    }

    runs = {name: run_backtrader_case(bt, **spec) for name, spec in cases.items()}
    print(
        json.dumps(
            {
                "schema_version": 1,
                "engine": "backtrader",
                "version": bt.__version__,
                "python": platform.python_version(),
                "system": platform.system(),
                "seed": None,
                "runs": runs,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
