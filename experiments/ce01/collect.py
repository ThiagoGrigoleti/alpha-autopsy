"""Engine-specific collectors. The selected engine is the only one imported."""

import json
import platform
import runpy
import sys
from decimal import Decimal
from importlib.metadata import version
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
AUDITS = ROOT / "docs/competitive"
FIXTURE = json.loads(
    Path(__file__).with_name("fixture.json").read_text(encoding="utf-8")
)


def amount(value):
    return format(Decimal(str(value)).normalize(), "f")


def fill(qty, price, fee, currency, event_ns, observed_ns, fee_source):
    return {
        "order_id": "one",
        "quantity": amount(qty),
        "price": amount(price),
        "fee": amount(fee),
        "fee_currency": currency,
        "event_ns": int(event_ns),
        "observed_ns": int(observed_ns),
        "fee_source": fee_source,
    }


def order(qty, price, submission_ns):
    return {
        "id": "one",
        "side": "BUY",
        "quantity": amount(qty),
        "limit_price": amount(price),
        "submitted_ns": submission_ns,
    }


def hftbacktest():
    import hftbacktest as hbt
    import numpy as np
    from hftbacktest.data.validation import validate_event_order
    from hftbacktest.order import FILLED, NEW, PARTIALLY_FILLED

    kit = SimpleNamespace(**runpy.run_path(str(AUDITS / "hftbacktest-probe.py")))
    config = FIXTURE["hftbacktest"]
    assert version("hftbacktest") == config["version"]
    flags = {
        "bid": kit.BID,
        "ask": kit.ASK,
        "sell_trade": hbt.SELL_EVENT | hbt.TRADE_EVENT,
    }
    statuses = {NEW: "OPEN", PARTIALLY_FILLED: "PARTIAL", FILLED: "FILLED"}
    runs = {}
    for name, qty, trade, cross in config["cases"]:
        rows = list(config["base_book"])
        if trade:
            rows.append(config["batch_trigger"])
        if cross:
            rows.append(config["cross_trigger"])
        rows.sort(key=lambda row: row[1])
        events = np.array(
            [
                kit.event(kit.BOTH | flags[kind], ts, px, size)
                for kind, ts, px, size in rows
            ],
            dtype=hbt.event_dtype,
        )
        validate_event_order(events)
        asset = (
            kit.asset(events)
            .trading_value_fee_model(
                float(config["maker_fee_rate"]), float(config["taker_fee_rate"])
            )
            .power_prob_queue_model(2.0)
            .partial_fill_exchange()
        )
        sim = hbt.HashMapMarketDepthBacktest([asset])
        recorder = hbt.Recorder(1, 8)
        fills, states, coverage = [], [], []
        leaves = qty
        try:
            assert sim.elapse(config["submission_ns"] - rows[0][1]) == 0
            assert (
                sim.submit_buy_order(
                    0, 1, float(config["limit_price"]), qty, hbt.GTC, hbt.LIMIT, False
                )
                == 0
            )
            last_checkpoint = config["submission_ns"]
            for checkpoint in config["checkpoints_ns"]:
                assert sim.elapse(checkpoint - sim.current_timestamp) == 0
                recorder.recorder.record(sim)
                current = sim.orders(0).get(1)
                assert current is not None and current.status in statuses
                if current.leaves_qty != leaves:
                    native_qty = current.exec_qty
                    response = sim.order_latency(0)
                    event_ns = current.exch_timestamp
                    if (
                        leaves - current.leaves_qty != native_qty
                        or response is None
                        or response[1] != event_ns
                        or not last_checkpoint < response[2] <= checkpoint
                    ):
                        coverage.append(
                            f"Ambiguous fill response at checkpoint {checkpoint}"
                        )
                    else:
                        price = current.exec_price
                        # All orders in this fixture are already resting at their trigger.
                        fee = (
                            Decimal(str(native_qty))
                            * Decimal(str(price))
                            * Decimal(config["maker_fee_rate"])
                        )
                        fills.append(
                            fill(
                                native_qty,
                                price,
                                fee,
                                "SYNTH",
                                event_ns,
                                response[2],
                                "configured_maker_rate",
                            )
                        )
                leaves = current.leaves_qty
                last_checkpoint = checkpoint
                states.append(
                    {
                        "ts_ns": checkpoint,
                        "order_status": statuses[current.status],
                        "order_filled": amount(qty - leaves),
                    }
                )
            native = [
                {
                    key: int(row[key])
                    if key in {"timestamp", "num_trades"}
                    else amount(row[key])
                    for key in ("timestamp", "position", "balance", "fee", "num_trades")
                }
                for row in recorder.get(0)
            ]
            for state, row in zip(states, native, strict=True):
                state.update(
                    position=row["position"], balance=row["balance"], fees=row["fee"]
                )
        finally:
            sim.close()
        runs[name] = {
            "order": order(qty, config["limit_price"], config["submission_ns"]),
            "fills": fills,
            "checkpoints": states,
            "coverage_issues": coverage,
            "native_report": {"name": "Recorder", "rows": native},
        }
    return {
        "engine": "hftbacktest",
        "version": config["version"],
        "config": {
            "matching": "queue trade then ask cross",
            "clock": "relative ns",
            "queue_power": 2,
            "entry_and_response_latency_ns": kit.MS,
            "tick_size": "0.5",
            "lot_size": "1",
            "seed": None,
            "maker_fee_rate": config["maker_fee_rate"],
            "taker_fee_rate": config["taker_fee_rate"],
            "fee_currency": "SYNTH",
            "balance_basis": "gross",
            "starting_balance": "0",
        },
        "runs": runs,
    }


def nautilustrader():
    from nautilus_trader.analysis.reporter import ReportProvider
    from nautilus_trader.model.data import BookOrder, OrderBookDelta
    from nautilus_trader.model.enums import BookAction, BookType, OrderSide, RecordFlag

    kit = SimpleNamespace(**runpy.run_path(str(AUDITS / "nautilustrader/probe.py")))
    config = FIXTURE["nautilustrader"]
    assert version("nautilus-trader") == config["version"]
    inputs = kit.CONFIG["partial_fill"]
    runs = {}
    for name in config["cases"]:
        offers = (
            inputs["partial_offers"] if name == "split" else inputs["control_offers"]
        )
        sim = kit.engine(BookType.L2_MBP)
        try:
            strategy = kit.ExecutionProbe(inputs["quantity"], inputs["limit"])
            sim.add_strategy(strategy)
            inst = kit.INSTRUMENT
            sim.add_data(
                [
                    OrderBookDelta(
                        inst.id,
                        BookAction.ADD,
                        BookOrder(
                            OrderSide.SELL if side == "ask" else OrderSide.BUY,
                            inst.make_price(price),
                            inst.make_qty(qty),
                            0,
                        ),
                        RecordFlag.F_LAST.value,
                        seq,
                        kit.ns(ms),
                        kit.ns(ms),
                    )
                    for seq, (ms, side, price, qty) in enumerate(
                        inputs["book"] + offers, 1
                    )
                ]
            )
            kit.add_signals(sim, inputs["signals"])
            sim.run()
            report = ReportProvider.generate_fills_report([strategy.order])
            native = [
                {
                    "event_ns": int(row.ts_event.value),
                    "quantity": str(row.last_qty),
                    "price": str(row.last_px),
                    "commission": str(row.commission),
                }
                for row in report.itertuples()
            ]
            fills = [
                fill(qty, px, fee, currency, ts_event, ts_init, "fill_callback")
                for ts_event, ts_init, qty, px, fee, currency in strategy.fills
            ]
            states = [
                {
                    "ts_ns": ts,
                    "order_status": {
                        "ACCEPTED": "OPEN",
                        "PARTIALLY_FILLED": "PARTIAL",
                    }.get(status, status),
                    "order_filled": amount(order_filled),
                    "position": amount(pos),
                    "balance": amount(cash),
                    "fees": amount(fees),
                }
                for (ts, status, order_filled, pos), (cash_ts, cash, fees) in zip(
                    strategy.snapshots, strategy.cash_trace, strict=True
                )
                if ts == cash_ts
            ]
            coverage = (
                []
                if len(states) == len(inputs["signals"]) - 1
                else ["Missing or misaligned accounting checkpoint"]
            )
            runs[name] = {
                "order": order(
                    inputs["quantity"], inputs["limit"], kit.ns(inputs["signals"][0][2])
                ),
                "fills": fills,
                "checkpoints": states,
                "coverage_issues": coverage,
                "native_report": {
                    "name": "ReportProvider.generate_fills_report",
                    "rows": native,
                },
            }
        finally:
            sim.dispose()
    return {
        "engine": "nautilustrader",
        "version": config["version"],
        "config": {
            "matching": "crossing L2 depth offers",
            "clock": "epoch ns",
            "seed": kit.CONFIG["seed"],
            "latency_ns": kit.CONFIG["latency_ns"],
            "liquidity_consumption": True,
            "trade_execution": False,
            "fee_currency": "USDT",
            "balance_basis": "net",
            "starting_balance": amount(kit.CONFIG["cash"]),
        },
        "runs": runs,
    }


if __name__ == "__main__":
    collector = {"hftbacktest": hftbacktest, "nautilustrader": nautilustrader}[
        sys.argv[1]
    ]
    print(
        json.dumps(
            {"python": platform.python_version(), **collector()},
            sort_keys=True,
            indent=2,
        )
    )
