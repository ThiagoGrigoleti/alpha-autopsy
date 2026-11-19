"""Map the Backtrader simulated broker to the existing CE-02 trace contract."""

import json
import platform
from collections import defaultdict
from datetime import date
from decimal import Decimal
from pathlib import Path

HERE = Path(__file__).resolve().parent
CONFIG = json.loads((HERE / "fixture.json").read_text(encoding="utf-8"))
DAY_NS = 86_400_000_000_000
EPOCH_DAY = date(1970, 1, 1).toordinal()


def day_ns(day):
    return (day.toordinal() - EPOCH_DAY) * DAY_NS


def decimal(value):
    return Decimal(str(value))


def run_case(bt, case):
    orders_at = defaultdict(list)
    for bar, action, key, *args in case["commands"]:
        orders_at[bar].append((action, key, args))
    run = {
        "currency": CONFIG["currency"],
        "basis": "linear_average_cost",
        "multiplier": "1",
        "records": [],
        "coverage": [],
        "checkpoints": [row[2] for row in case["commands"] if row[1] == "checkpoint"],
        "native": {"notifications": [], "checkpoints": [], "trade_notifications": []},
    }
    lifecycle = {
        "Submitted": "SUBMITTED",
        "Accepted": "OPEN",
        "Partial": "PARTIAL",
        "Completed": "FILLED",
        "Canceled": "CANCELED",
        "Rejected": "REJECTED",
    }
    acknowledgments = {
        "Accepted": "accept",
        "Canceled": "cancel_ack",
        "Rejected": "reject",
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
                    "ts_ns": day_ns(self.data.datetime.date(0)),
                    ("id" if kind == "checkpoint" else "order"): key,
                    **fields,
                }
            )

        def notify_order(self, order):
            key = self.aliases[order.ref]
            status = order.getstatusname()
            self.last_status[key] = status
            cumulative = decimal(order.executed.size)
            bits = list(order.executed.iterpending())
            previous = self.observed_qty[key]
            delta = sum(decimal(bit.size) for bit in bits)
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
                    "ts_ns": day_ns(self.data.datetime.date(0)),
                    "cumulative_signed_qty": str(cumulative),
                    "cumulative_commission": str(order.executed.comm),
                    "pending_bits": len(bits),
                }
            )
            for bit in bits:
                self.fill_counts[key] += 1
                self.emit(
                    "fill",
                    key,
                    id=f"{key}:{self.fill_counts[key]}",
                    event_ns=day_ns(bt.num2date(bit.dt).date()),
                    side=1 if bit.size > 0 else -1,
                    qty=str(abs(bit.size)),
                    price=str(bit.price),
                    fee=str(bit.comm),
                    currency=CONFIG["currency"],
                )
            if status in acknowledgments:
                self.emit(acknowledgments[status], key)

        def notify_trade(self, trade):
            run["native"]["trade_notifications"].append(
                {
                    "ts_ns": day_ns(self.data.datetime.date(0)),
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
                signed_qty = decimal(order.executed.size)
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
                fees += decimal(order.executed.comm)
            cash = decimal(self.broker.getcash())
            pnl = sum(
                (decimal(order.executed.pnl) for order in self.orders.values()),
                start=Decimal(0),
            )
            run["native"]["checkpoints"].append(
                {"id": key, "cash": str(cash), "execution_pnl": str(pnl)}
            )
            self.emit(
                "checkpoint",
                key,
                actual={
                    "position": str(self.position.size),
                    "gross_flow": str(cash - decimal(CONFIG["starting_cash"]) + fees),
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
            dataname=str(HERE / "bars.csv"), dtformat="%Y-%m-%d", openinterest=-1
        )
    )
    engine.addstrategy(Probe)
    engine.addanalyzer(bt.analyzers.TradeAnalyzer, _name="trades")
    engine.broker.setcash(float(CONFIG["starting_cash"]))
    engine.broker.setcommission(
        commission=float(CONFIG["commission_rate"]),
        percabs=True,
        stocklike=True,
        mult=1,
    )
    if case["fill_cap"] is not None:
        engine.broker.set_filler(bt.fillers.FixedSize(size=case["fill_cap"]))
    strategy = engine.run()[0]
    analysis = strategy.analyzers.trades.get_analysis()
    run["native"]["trade_analyzer"] = {
        key: analysis[key] for key in ("total", "pnl") if key in analysis
    }
    return run


def main():
    import backtrader as bt

    if bt.__version__ != CONFIG["engine_version"]:
        raise SystemExit(
            f"Expected Backtrader {CONFIG['engine_version']}, got {bt.__version__}"
        )
    print(
        json.dumps(
            {
                "backend": "backtrader",
                "version": bt.__version__,
                "python": platform.python_version(),
                "system": platform.system(),
                "seed": None,
                "runs": {
                    name: run_case(bt, case) for name, case in CONFIG["cases"].items()
                },
            },
            indent=2,
            sort_keys=True,
        )
    )


if __name__ == "__main__":
    main()
