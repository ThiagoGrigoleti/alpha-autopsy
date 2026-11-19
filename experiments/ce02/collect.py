"""Thin engine adapters for synthetic CE-02 scenarios."""

import json
import platform
import runpy
import sys
from fractions import Fraction
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

HERE = Path(__file__).resolve().parent
AUDITS = HERE.parents[1] / "docs/competitive"
CONFIG = json.loads((HERE / "fixture.json").read_text(encoding="utf-8"))


def load_probe(path):
    return SimpleNamespace(**runpy.run_path(str(AUDITS / path)))


def record(kind, ts_ns, key, **fields):
    return {
        "kind": kind,
        "ts_ns": int(ts_ns),
        ("id" if kind == "checkpoint" else "order"): key,
        **fields,
    }


def trace(case, currency):
    return {
        "currency": currency,
        "basis": "linear_average_cost",
        "multiplier": "1",
        "records": [],
        "coverage": [],
        "checkpoints": [row[2] for row in case["commands"] if row[1] == "checkpoint"],
    }


def hftbacktest():
    import hftbacktest as hbt
    import numpy as np
    from hftbacktest.order import CANCELED, FILLED, NEW, PARTIALLY_FILLED

    kit = load_probe("hftbacktest-probe.py")
    cfg = CONFIG["hftbacktest"]
    statuses = {
        NEW: "OPEN",
        PARTIALLY_FILLED: "PARTIAL",
        FILLED: "FILLED",
        CANCELED: "CANCELED",
    }
    flags = {"bid": kit.BID, "ask": kit.ASK, "trade": hbt.SELL_EVENT | hbt.TRADE_EVENT}

    def run_case(name, case):
        run = trace(case, "SYNTH")
        raw = run["response_samples"] = []
        previous = {}
        rows = sorted(cfg["base"] + case["market"], key=lambda row: row[1])
        events = np.array(
            [
                kit.event(kit.BOTH | flags[k], ms * kit.MS, px, qty)
                for k, ms, px, qty in rows
            ],
            dtype=hbt.event_dtype,
        )
        asset = kit.asset(events).power_prob_queue_model(2.0).partial_fill_exchange()
        sim = hbt.HashMapMarketDepthBacktest([asset])

        def sample():
            now = sim.current_timestamp
            latency = sim.order_latency(0)
            for key, (side, before, old_state, total, _) in previous.items():
                order = sim.orders(0).get(int(key))
                state = statuses.get(order.status, "UNKNOWN")
                leaves = Fraction(str(order.leaves_qty))
                last_qty = Fraction(str(order.exec_qty))
                filled = before - leaves
                raw.append(
                    {
                        "order": key,
                        "ts_ns": now,
                        "state": state,
                        "last_qty": str(last_qty),
                        "leaves": str(leaves),
                        "exchange_ns": order.exch_timestamp,
                        "receipt": latency,
                    }
                )
                if filled:
                    if (
                        filled != last_qty
                        or state not in {"PARTIAL", "FILLED"}
                        or latency is None
                        or latency[1] != order.exch_timestamp
                        or latency[2] != now
                    ):
                        run["coverage"].append(
                            f"Order {key} at {now}: leaves fell by {filled}, visible last fill is {last_qty}; response cannot be decomposed"
                        )
                    else:
                        price = Fraction(str(order.exec_price))
                        rate = (
                            Fraction("0.001")
                            if name in {"partial_cancel", "coincident_responses"}
                            else Fraction("0.002")
                        )
                        run["records"].append(
                            record(
                                "fill",
                                now,
                                key,
                                id=f"{key}:{now}",
                                event_ns=order.exch_timestamp,
                                side=side,
                                qty=str(filled),
                                price=str(price),
                                fee=str(filled * price * rate),
                                currency=run["currency"],
                            )
                        )
                elif state != old_state:
                    if state in {"OPEN", "CANCELED"}:
                        run["records"].append(
                            record(
                                "accept" if state == "OPEN" else "cancel_ack", now, key
                            )
                        )
                    else:
                        run["coverage"].append(
                            f"Unmapped HftBacktest response {state} at {now}"
                        )
                previous[key] = (side, leaves, state, total, total - leaves)

        try:
            assert sim.elapse(1) == 0
            for ms, kind, key, *values in case["commands"]:
                end = ms * kit.MS
                while sim.current_timestamp < end:
                    code = sim.wait_next_feed(True, end - sim.current_timestamp)
                    assert code in (0, 2, 3), code
                    if code == 3:
                        sample()
                assert sim.current_timestamp == end
                if kind in {"buy", "sell"}:
                    qty, price = values
                    side = 1 if kind == "buy" else -1
                    previous[key] = (
                        side,
                        Fraction(qty),
                        "SUBMITTED",
                        Fraction(qty),
                        Fraction(0),
                    )
                    fun = sim.submit_buy_order if side == 1 else sim.submit_sell_order
                    assert (
                        fun(0, int(key), float(price), qty, hbt.GTC, hbt.LIMIT, False)
                        == 0
                    )
                    run["records"].append(
                        record("submit", end, key, side=side, qty=str(qty))
                    )
                elif kind == "cancel":
                    assert sim.cancel(0, int(key), False) == 0
                    run["records"].append(record("cancel_request", end, key))
                else:
                    state = sim.state_values(0)
                    actual = {
                        "position": str(state.position),
                        "gross_flow": str(state.balance),
                        "fees": str(state.fee),
                        "orders": {
                            key: {"state": v[2], "executed": str(v[4])}
                            for key, v in previous.items()
                        },
                    }
                    run["records"].append(record("checkpoint", end, key, actual=actual))
        finally:
            sim.close()
        return run

    output = {name: run_case(name, case) for name, case in cfg["cases"].items()}
    return {
        "seed": None,
        "settings": {
            "maker_rate": "0.001",
            "taker_rate": "0.002",
            "lot_size": "1",
            "tick_size": "0.5",
            "latency_each_way_ns": kit.MS,
            "queue_power": 2,
        },
        "runs": output,
    }


def nautilustrader():
    from nautilus_trader.model.data import BookOrder, OrderBookDelta
    from nautilus_trader.model.enums import BookAction, BookType, OrderSide, RecordFlag

    kit = load_probe("nautilustrader/probe.py")
    inst = kit.INSTRUMENT

    def run_case(case):
        run = trace(case, inst.quote_currency.code)
        records = run["records"]

        class Trader(kit.Observer):
            def __init__(self):
                super().__init__()
                self.orders = {}
                self.alias = {}

            def on_data(self, data):
                _, kind, key, *values = case["commands"][data.value]
                now = self.clock.timestamp_ns()
                if kind in {"buy", "sell"}:
                    qty, price, *post = values
                    side = 1 if kind == "buy" else -1
                    order = self.order_factory.limit(
                        instrument_id=inst.id,
                        order_side=OrderSide.BUY if side == 1 else OrderSide.SELL,
                        quantity=inst.make_qty(qty),
                        price=inst.make_price(price),
                        post_only=bool(post and post[0]),
                    )
                    self.orders[key] = order
                    self.alias[order.client_order_id] = key
                    records.append(record("submit", now, key, side=side, qty=str(qty)))
                    self.submit_order(order)
                elif kind == "cancel":
                    records.append(record("cancel_request", now, key))
                    self.cancel_order(self.orders[key])
                else:
                    currency = inst.quote_currency
                    account = self.cache.account_for_venue(inst.id.venue)
                    commission = account.commission(currency)
                    fees = commission.as_decimal() if commission is not None else 0
                    cash = account.balance_total(currency).as_decimal()
                    net = sum(
                        pos.realized_pnl.as_decimal()
                        for pos in self.cache.positions()
                        if pos.realized_pnl is not None
                    )
                    states = {
                        "ACCEPTED": "OPEN",
                        "PARTIALLY_FILLED": "PARTIAL",
                        "DENIED": "REJECTED",
                    }
                    actual = {
                        "position": str(self.portfolio.net_position(inst.id)),
                        "fees": str(fees),
                        "gross_flow": str(cash - kit.CONFIG["cash"] + fees),
                        "realized_net": str(net),
                        "realized_gross": str(net + fees),
                        "orders": {
                            key: {
                                "state": states.get(
                                    order.status.name, order.status.name
                                ),
                                "executed": str(order.filled_qty),
                            }
                            for key, order in self.orders.items()
                        },
                    }
                    records.append(record("checkpoint", now, key, actual=actual))

            def ack(self, kind, event):
                records.append(
                    record(
                        kind,
                        self.clock.timestamp_ns(),
                        self.alias[event.client_order_id],
                        event_ns=event.ts_event,
                    )
                )

            def on_order_accepted(self, event):
                self.ack("accept", event)

            def on_order_canceled(self, event):
                self.ack("cancel_ack", event)

            def on_order_rejected(self, event):
                self.ack("reject", event)

            def on_order_cancel_rejected(self, event):
                self.ack("cancel_reject", event)

            def on_order_filled(self, event):
                records.append(
                    record(
                        "fill",
                        self.clock.timestamp_ns(),
                        self.alias[event.client_order_id],
                        id=str(event.trade_id),
                        event_ns=event.ts_event,
                        side=1 if event.order_side == OrderSide.BUY else -1,
                        qty=str(event.last_qty),
                        price=str(event.last_px),
                        fee=str(event.commission.as_decimal()),
                        currency=event.commission.currency.code,
                    )
                )

        sim = kit.engine(BookType.L2_MBP if "book" in case else BookType.L1_MBP)
        try:
            strategy = Trader()
            sim.add_strategy(strategy)
            if "book" in case:
                sim.add_data(
                    [
                        OrderBookDelta(
                            inst.id,
                            BookAction.ADD,
                            BookOrder(
                                OrderSide.SELL if side == "ask" else OrderSide.BUY,
                                inst.make_price(px),
                                inst.make_qty(qty),
                                0,
                            ),
                            RecordFlag.F_LAST.value,
                            seq,
                            kit.ns(ms),
                            kit.ns(ms),
                        )
                        for seq, (ms, side, px, qty) in enumerate(case["book"], 1)
                    ]
                )
            else:
                sim.add_data([kit.quote(*row) for row in case["quotes"]])
            kit.add_signals(
                sim,
                [
                    ("command", i, row[0], row[0])
                    for i, row in enumerate(case["commands"])
                ],
            )
            sim.run()
        finally:
            sim.dispose()
        return run

    output = {
        name: run_case(case) for name, case in CONFIG["nautilustrader"]["cases"].items()
    }
    return {
        "seed": kit.CONFIG["seed"],
        "settings": {
            "instrument": str(inst.id),
            "cash": kit.CONFIG["cash"],
            "maker_rate": str(inst.maker_fee),
            "taker_rate": str(inst.taker_fee),
            "latency_ns": kit.CONFIG["latency_ns"],
            "liquidity_consumption": True,
            "trade_execution": False,
        },
        "runs": output,
    }


if __name__ == "__main__":
    engine = sys.argv[1]
    release = version("nautilus-trader" if engine == "nautilustrader" else engine)
    assert release == CONFIG[engine]["version"]
    run = {"hftbacktest": hftbacktest, "nautilustrader": nautilustrader}[engine]()
    print(
        json.dumps(
            {
                "engine": engine,
                "version": release,
                "python": platform.python_version(),
                **run,
            },
            sort_keys=True,
            indent=2,
        )
    )
