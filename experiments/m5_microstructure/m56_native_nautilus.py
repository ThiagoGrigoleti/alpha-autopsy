"""M5.6 Native NautilusTrader 1.231.0 controlled microstructure & latency experiments.

Runs inside the isolated external `nautilus` venv (no core dependency).
Captures raw native NautilusTrader `OrderBookDeltas` + `OrderFilled` / `OrderRejected`
observations with `ts_event` vs `ts_init`, explicit `LatencyModel`, and `liquidity_consumption`
toggles, emitting MicroTrace v1-experimental traces.
"""

from __future__ import annotations

import argparse
import json
from decimal import Decimal
from pathlib import Path
from typing import Any

import nautilus_trader
from nautilus_trader.backtest.engine import BacktestEngine, BacktestEngineConfig
from nautilus_trader.backtest.models import LatencyModel
from nautilus_trader.config import LoggingConfig, StrategyConfig
from nautilus_trader.model.currencies import USD
from nautilus_trader.model.data import BookOrder, OrderBookDelta, OrderBookDeltas
from nautilus_trader.model.enums import (
    AccountType,
    BookAction,
    BookType,
    OmsType,
    OrderSide,
    TimeInForce,
)
from nautilus_trader.model.identifiers import InstrumentId, Symbol, Venue
from nautilus_trader.model.instruments import Equity
from nautilus_trader.model.objects import Money, Price, Quantity
from nautilus_trader.trading.strategy import Strategy

SCHEMA_ID = "rift.microtrace/1-experimental"
MS = 1_000_000


class _MicroProbeConfig(StrategyConfig, frozen=True):
    instrument_id: str
    orders: tuple[dict[str, Any], ...]


class _MicroProbeStrategy(Strategy):
    def __init__(self, config: _MicroProbeConfig) -> None:
        super().__init__(config)
        self.iid = InstrumentId.from_str(config.instrument_id)
        self.submitted = False
        self.rx_events: list[dict[str, Any]] = []
        self.submits: list[dict[str, Any]] = []
        self.fills: list[dict[str, Any]] = []
        self.rejects: list[dict[str, Any]] = []
        self.cancels: list[dict[str, Any]] = []

    def on_start(self) -> None:
        self.subscribe_order_book_deltas(self.iid, book_type=BookType.L2_MBP)

    def on_order_book_deltas(self, deltas: OrderBookDeltas) -> None:
        self.rx_events.append(
            {
                "ts_event": int(deltas.ts_event),
                "ts_init": int(deltas.ts_init),
                "now_ns": int(self.clock.timestamp_ns()),
            }
        )
        if not self.submitted:
            self.submitted = True
            for spec in self.config.orders:
                tif = getattr(TimeInForce, spec["tif"])
                side = OrderSide.BUY if spec["side"] == 1 else OrderSide.SELL
                order = self.order_factory.limit(
                    instrument_id=self.iid,
                    order_side=side,
                    quantity=Quantity.from_str(str(spec["qty"])),
                    price=Price.from_str(str(spec["px"])),
                    time_in_force=tif,
                    post_only=bool(spec.get("post_only", False)),
                )
                self.submits.append(
                    {
                        "oid": str(order.client_order_id),
                        "side": spec["side"],
                        "px": str(spec["px"]),
                        "qty": str(spec["qty"]),
                        "tif": spec["tif"],
                        "post_only": bool(spec.get("post_only", False)),
                        "t_submit": int(self.clock.timestamp_ns()),
                        "rx_index": len(self.rx_events) - 1,
                    }
                )
                self.submit_order(order)

    def on_order_filled(self, event) -> None:
        self.fills.append(
            {
                "oid": str(event.client_order_id),
                "exec_id": str(event.trade_id),
                "px": str(event.last_px),
                "qty": str(event.last_qty),
                "liquidity": "maker"
                if str(event.liquidity_side) == "MAKER"
                else "taker",
                "ts_event": int(event.ts_event),
                "ts_init": int(event.ts_init),
                "now_ns": int(self.clock.timestamp_ns()),
            }
        )

    def on_order_rejected(self, event) -> None:
        self.rejects.append(
            {
                "oid": str(event.client_order_id),
                "ts_event": int(event.ts_event),
                "ts_init": int(event.ts_init),
                "reason": str(event.reason),
            }
        )

    def on_order_canceled(self, event) -> None:
        self.cancels.append(
            {
                "oid": str(event.client_order_id),
                "ts_event": int(event.ts_event),
                "ts_init": int(event.ts_init),
            }
        )


def _run_nt_scenario(
    name: str,
    *,
    liquidity_consumption: bool,
    base_lat_ns: int,
    insert_lat_ns: int,
    ask_qty: str,
    orders: list[dict[str, Any]],
) -> tuple[dict[str, Any], dict[str, Any]]:
    venue = Venue("SIM")
    iid = InstrumentId(Symbol("TEST"), venue)
    inst = Equity(
        instrument_id=iid,
        raw_symbol=Symbol("TEST"),
        currency=USD,
        price_precision=2,
        price_increment=Price.from_str("0.50"),
        lot_size=Quantity.from_str("1"),
        isin=None,
        ts_event=0,
        ts_init=0,
        maker_fee=Decimal(0),
        taker_fee=Decimal(0),
    )
    engine = BacktestEngine(
        config=BacktestEngineConfig(
            trader_id="M5-PROBE",
            logging=LoggingConfig(bypass_logging=True),
        )
    )
    engine.add_venue(
        venue=venue,
        oms_type=OmsType.NETTING,
        account_type=AccountType.CASH,
        starting_balances=[Money(100_000, USD)],
        book_type=BookType.L2_MBP,
        liquidity_consumption=liquidity_consumption,
        latency_model=LatencyModel(
            base_latency_nanos=base_lat_ns,
            insert_latency_nanos=insert_lat_ns,
            update_latency_nanos=0,
            cancel_latency_nanos=0,
        ),
    )
    engine.add_instrument(inst)

    t_exch_bk = 10 * MS
    t_init_bk = 12 * MS  # 2 ms feed delay
    deltas = OrderBookDeltas(
        instrument_id=iid,
        deltas=[
            OrderBookDelta.clear(iid, 0, t_exch_bk, t_init_bk),
            OrderBookDelta(
                iid,
                BookAction.ADD,
                BookOrder(
                    OrderSide.BUY, Price.from_str("100.00"), Quantity.from_str("10"), 1
                ),
                0,
                1,
                t_exch_bk,
                t_init_bk,
            ),
            OrderBookDelta(
                iid,
                BookAction.ADD,
                BookOrder(
                    OrderSide.SELL,
                    Price.from_str("101.00"),
                    Quantity.from_str(ask_qty),
                    2,
                ),
                0,
                2,
                t_exch_bk,
                t_init_bk,
            ),
        ],
    )
    # Second quiet tick to advance clock past order response latency
    deltas_end = OrderBookDeltas(
        instrument_id=iid,
        deltas=[
            OrderBookDelta(
                iid,
                BookAction.UPDATE,
                BookOrder(
                    OrderSide.BUY, Price.from_str("100.00"), Quantity.from_str("10"), 1
                ),
                0,
                3,
                40 * MS,
                42 * MS,
            )
        ],
    )
    engine.add_data([deltas, deltas_end])

    strat = _MicroProbeStrategy(
        _MicroProbeConfig(instrument_id=str(iid), orders=tuple(orders))
    )
    engine.add_strategy(strat)
    engine.run()

    raw_obs = {
        "scenario": name,
        "engine": "nautilustrader",
        "version": nautilus_trader.__version__,
        "liquidity_consumption": liquidity_consumption,
        "base_lat_ns": base_lat_ns,
        "insert_lat_ns": insert_lat_ns,
        "rx_events": strat.rx_events,
        "submits": strat.submits,
        "fills": strat.fills,
        "rejects": strat.rejects,
        "cancels": strat.cancels,
    }
    engine.dispose()

    # Normalize into MicroTrace v1-experimental
    events: list[dict[str, Any]] = [
        {
            "eid": "m_0",
            "type": "mkt_book",
            "clock": "exchange",
            "t": t_exch_bk,
            "book_seq": 1,
            "bids": [["100", "10"]],
            "asks": [["101", ask_qty]],
        },
        {
            "eid": "rx_0",
            "type": "feed_rx",
            "clock": "local",
            "t": t_init_bk,
            "msg": "m_0",
        },
        {
            "eid": "d_0",
            "type": "decision",
            "clock": "local",
            "t": t_init_bk,
            "inputs": ["rx_0"],
        },
    ]
    min_entry = base_lat_ns + insert_lat_ns
    for i, s in enumerate(strat.submits):
        events.append(
            {
                "eid": f"sub_{i}",
                "type": "order_submit",
                "clock": "local",
                "t": s["t_submit"],
                "oid": s["oid"],
                "side": s["side"],
                "order_type": "LIMIT",
                "limit_px": str(Decimal(s["px"]).normalize()),
                "qty": str(Decimal(s["qty"]).normalize()),
                "tif": s["tif"],
                "post_only": s["post_only"],
                "decision": "d_0",
            }
        )
        events.append(
            {
                "eid": f"arr_{i}",
                "type": "order_arrive",
                "clock": "exchange",
                "t": s["t_submit"] + min_entry,
                "oid": s["oid"],
                "submit": f"sub_{i}",
            }
        )
    for i, f in enumerate(strat.fills):
        events.append(
            {
                "eid": f"ex_{i}",
                "type": "exec",
                "clock": "exchange",
                "t": f["ts_event"],
                "oid": f["oid"],
                "exec_id": f["exec_id"],
                "px": str(Decimal(f["px"]).normalize()),
                "qty": str(Decimal(f["qty"]).normalize()),
                "liquidity": f["liquidity"],
                "match_mkt_event": "m_0",
            }
        )
        events.append(
            {
                "eid": f"rrx_{i}",
                "type": "response_rx",
                "clock": "local",
                "t": f["now_ns"],
                "response": f"ex_{i}",
            }
        )
    for i, rj in enumerate(strat.rejects):
        events.append(
            {
                "eid": f"rej_{i}",
                "type": "order_reject",
                "clock": "exchange",
                "t": rj["ts_event"],
                "oid": rj["oid"],
            }
        )

    microtrace = {
        "schema": SCHEMA_ID,
        "semantics": {
            "market_model": "interactive_exchange"
            if liquidity_consumption
            else "historical_replay",
            "liquidity_state": "consumable_shared"
            if liquidity_consumption
            else "immutable_replay",
            "book_data": "L2_MBP",
            "book_depth": "full",
            "book_scope": "single_venue",
            "snapshot_consistency": "atomic",
            "hidden_liquidity": "absent",
            "matching_priority": "price_time",
            "ioc_fok_atomic_at_arrival": True,
            "post_only_semantics": "reject_if_crossing",
            "feed_gapless": True,
            "decision_provenance": "complete",
            "tick_size": "0.5",
            "lot_size": "1",
            "clock_sync": {"model": "bounded_skew", "max_skew_ns": 0, "offset_ns": 0},
            # NautilusTrader backtest stamps OrderFilled.ts_event == ts_init == delivery clock;
            # one-way entry latency is verified on submit->fill while response delta is 0 by design.
            "latency_bounds": {
                "min_entry_ns": min_entry,
                "min_response_ns": 0,
            },
        },
        "events": events,
    }
    return raw_obs, microtrace


def collect_all() -> dict[str, Any]:
    specs = [
        (
            "nt_const_latency_consumable_clean",
            True,
            2 * MS,
            1 * MS,
            "10",
            [{"side": 1, "px": "101.00", "qty": "4", "tif": "GTC"}],
        ),
        (
            "nt_immutable_replay_two_takers_ambiguous",
            False,
            2 * MS,
            1 * MS,
            "10",
            [
                {"side": 1, "px": "101.00", "qty": "6", "tif": "GTC"},
                {"side": 1, "px": "101.00", "qty": "6", "tif": "GTC"},
            ],
        ),
        (
            "nt_consumable_depletion_two_takers_clean",
            True,
            2 * MS,
            1 * MS,
            "10",
            [
                {"side": 1, "px": "101.00", "qty": "6", "tif": "GTC"},
                {"side": 1, "px": "101.00", "qty": "6", "tif": "GTC"},
            ],
        ),
        (
            "nt_ioc_partial_fill_clean",
            True,
            1 * MS,
            1 * MS,
            "5",
            [{"side": 1, "px": "101.00", "qty": "8", "tif": "IOC"}],
        ),
        (
            "nt_fok_insufficient_depth_rejected",
            True,
            1 * MS,
            1 * MS,
            "5",
            [{"side": 1, "px": "101.00", "qty": "8", "tif": "FOK"}],
        ),
        (
            "nt_post_only_crossing_rejected",
            True,
            1 * MS,
            1 * MS,
            "10",
            [{"side": 1, "px": "101.00", "qty": "3", "tif": "GTC", "post_only": True}],
        ),
    ]
    raw_out: dict[str, Any] = {}
    traces_out: dict[str, Any] = {}
    for name, lc, blat, ilat, aq, ords in specs:
        r, tr = _run_nt_scenario(
            name,
            liquidity_consumption=lc,
            base_lat_ns=blat,
            insert_lat_ns=ilat,
            ask_qty=aq,
            orders=ords,
        )
        raw_out[name] = r
        traces_out[name] = tr
    return {
        "engine": "nautilustrader",
        "version": nautilus_trader.__version__,
        "raw": raw_out,
        "traces": traces_out,
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args(argv)
    data = collect_all()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_bytes(
        (json.dumps(data, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
