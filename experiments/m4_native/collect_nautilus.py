"""Declarative 36-scenario native NautilusTrader 1.231.0 campaign collector (M4.5).

Runs inside the isolated NautilusTrader 1.231.0 Python 3.12 environment.
Separates raw native engine observations (`raw_native`) from normalized Capture v1 traces.
Covers CASH & MARGIN accounts, OmsType.NETTING, multi-level L2 partials, partial cancels,
post-only rejections, concurrent interleaved orders, maker rebates, mixed maker/taker,
fee rounding, multi-cycle reopens, reversals, contract multipliers, and distinct timestamp
geometries.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
from decimal import Decimal
from pathlib import Path
from typing import Any

START_NS = 1_704_067_200_000_000_000
MS = 1_000_000


def _ns(ms: int, scale_ns: int = MS) -> int:
    return START_NS + ms * scale_ns


def _record(kind: str, ts_ns: int, key: str, **fields: Any) -> dict[str, Any]:
    return {
        "kind": kind,
        "ts_ns": int(ts_ns),
        ("id" if kind == "checkpoint" else "order"): key,
        **fields,
    }


def run_nautilus_scenario(
    spec: dict[str, Any],
) -> tuple[dict[str, Any], dict[str, Any]]:
    from nautilus_trader.backtest.config import BacktestEngineConfig
    from nautilus_trader.backtest.engine import BacktestEngine
    from nautilus_trader.backtest.models import (
        FillModel,
        LatencyModel,
        MakerTakerFeeModel,
    )
    from nautilus_trader.config import CacheConfig, LoggingConfig, StrategyConfig
    from nautilus_trader.core.data import Data
    from nautilus_trader.model.currencies import BTC, USDT
    from nautilus_trader.model.data import (
        BookOrder,
        CustomData,
        DataType,
        OrderBookDelta,
        QuoteTick,
    )
    from nautilus_trader.model.enums import (
        AccountType,
        AssetClass,
        BookAction,
        BookType,
        OmsType,
        OrderSide,
        RecordFlag,
    )
    from nautilus_trader.model.identifiers import ClientId, InstrumentId, Symbol, Venue
    from nautilus_trader.model.instruments import CryptoFuture, CurrencyPair
    from nautilus_trader.model.objects import Money, Price, Quantity
    from nautilus_trader.trading.strategy import Strategy

    name = spec["name"]
    commands = spec["commands"]
    book = spec.get("book")
    quotes = spec.get("quotes")
    account_type_name = spec.get("account_type", "CASH")
    maker_fee = str(spec.get("maker_fee", "0.001"))
    taker_fee = str(spec.get("taker_fee", "0.002"))
    multiplier = str(spec.get("multiplier", "1"))
    scale_ns = int(spec.get("time_scale_ns", MS))
    latency_ns = int(spec.get("latency_ns", 0))
    starting_cash = int(spec.get("starting_cash", 1_000_000))

    client_id = ClientId("RIFT-M45")
    venue = Venue("SIM")

    class Signal(Data):
        def __init__(self, idx: int, ts_event: int, ts_init: int):
            self.idx = idx
            self._ts_event = ts_event
            self._ts_init = ts_init

        @property
        def ts_event(self) -> int:
            return self._ts_event

        @property
        def ts_init(self) -> int:
            return self._ts_init

    if multiplier == "1":
        inst: Any = CurrencyPair(
            instrument_id=InstrumentId(Symbol("SYNTHUSDT"), venue),
            raw_symbol=Symbol("SYNTHUSDT"),
            base_currency=BTC,
            quote_currency=USDT,
            price_precision=2,
            size_precision=0,
            price_increment=Price.from_str("0.01"),
            size_increment=Quantity.from_str("1"),
            maker_fee=Decimal(maker_fee),
            taker_fee=Decimal(taker_fee),
            margin_init=Decimal("0.1"),
            margin_maint=Decimal("0.05"),
            ts_event=0,
            ts_init=0,
        )
    else:
        inst = CryptoFuture(
            instrument_id=InstrumentId(Symbol("SYNTHFUT"), venue),
            raw_symbol=Symbol("SYNTHFUT"),
            underlying=BTC,
            quote_currency=USDT,
            settlement_currency=USDT,
            is_inverse=False,
            activation_ns=0,
            expiration_ns=START_NS + 10**16,
            price_precision=2,
            size_precision=0,
            price_increment=Price.from_str("0.01"),
            size_increment=Quantity.from_str("1"),
            multiplier=Quantity.from_str(multiplier),
            lot_size=Quantity.from_str("1"),
            maker_fee=Decimal(maker_fee),
            taker_fee=Decimal(taker_fee),
            margin_init=Decimal("0.1"),
            margin_maint=Decimal("0.05"),
            ts_event=0,
            ts_init=0,
        )
        # Keep AssetClass referenced cleanly if needed
        _ = AssetClass

    capture_run: dict[str, Any] = {
        "currency": inst.quote_currency.code,
        "basis": "linear_average_cost",
        "multiplier": multiplier,
        "instrument": str(inst.id),
        "records": [],
        "coverage": [],
        "checkpoints": [row[2] for row in commands if row[1] == "checkpoint"],
    }
    raw_native: dict[str, Any] = {
        "scenario": name,
        "geometry": spec["geometry"],
        "adapter_assumptions": {
            "account_type": account_type_name,
            "oms_type": "NETTING",
            "multiplier": multiplier,
            "maker_fee": maker_fee,
            "taker_fee": taker_fee,
            "time_scale_ns": scale_ns,
            "latency_ns": latency_ns,
            "realized_pnl_source": "portfolio.realized_pnl(inst.id)",
            "gross_flow_available": account_type_name == "CASH" and multiplier == "1",
        },
        "checkpoints": [],
    }
    records = capture_run["records"]

    class ProbeStrategy(Strategy):
        def __init__(self):
            super().__init__(StrategyConfig())
            self.orders = {}
            self.alias = {}

        def on_start(self):
            self.subscribe_data(DataType(Signal), client_id=client_id)

        def on_data(self, data):
            if not isinstance(data, Signal):
                return
            _, kind, key, *values = commands[data.idx]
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
                records.append(_record("submit", now, key, side=side, qty=str(qty)))
                self.submit_order(order)
            elif kind == "cancel":
                records.append(_record("cancel_request", now, key))
                self.cancel_order(self.orders[key])
            else:
                currency = inst.quote_currency
                account = self.cache.account_for_venue(venue)
                commission = account.commission(currency)
                fees = commission.as_decimal() if commission is not None else Decimal(0)
                cash = account.balance_total(currency).as_decimal()
                all_positions = list(self.cache.positions())
                snapshots = list(self.cache.position_snapshots())
                port_rpnl = self.portfolio.realized_pnl(inst.id)
                net = port_rpnl.as_decimal() if port_rpnl is not None else Decimal(0)
                pos = sum(
                    (Decimal(str(p.signed_qty)) for p in all_positions), Decimal(0)
                )
                order_map = {
                    k: {
                        "state": {
                            "INITIALIZED": "SUBMITTED",
                            "SUBMITTED": "SUBMITTED",
                            "ACCEPTED": "OPEN",
                            "PARTIALLY_FILLED": "PARTIAL",
                            "FILLED": "FILLED",
                            "CANCELED": "CANCELED",
                            "REJECTED": "REJECTED",
                        }.get(o.status_string(), o.status_string()),
                        "executed": str(o.filled_qty.as_decimal()),
                    }
                    for k, o in self.orders.items()
                }
                raw_native["checkpoints"].append(
                    {
                        "id": key,
                        "balance_total": str(cash),
                        "commission": str(fees),
                        "position": str(pos),
                        "portfolio_realized_pnl": str(net),
                        "active_position_count": len(all_positions),
                        "archived_snapshot_count": len(snapshots),
                    }
                )
                actual: dict[str, Any] = {
                    "position": str(pos),
                    "fees": str(fees),
                    "realized_gross": str(net + fees),
                    "realized_net": str(net),
                    "orders": order_map,
                }
                if account_type_name == "CASH" and multiplier == "1":
                    actual["gross_flow"] = str(cash - Decimal(starting_cash) + fees)
                records.append(_record("checkpoint", now, key, actual=actual))

        def on_order_accepted(self, event):
            records.append(
                _record(
                    "accept",
                    self.clock.timestamp_ns(),
                    self.alias[event.client_order_id],
                )
            )

        def on_order_rejected(self, event):
            records.append(
                _record(
                    "reject",
                    self.clock.timestamp_ns(),
                    self.alias[event.client_order_id],
                )
            )

        def on_order_canceled(self, event):
            records.append(
                _record(
                    "cancel_ack",
                    self.clock.timestamp_ns(),
                    self.alias[event.client_order_id],
                )
            )

        def on_order_cancel_rejected(self, event):
            records.append(
                _record(
                    "cancel_reject",
                    self.clock.timestamp_ns(),
                    self.alias[event.client_order_id],
                )
            )

        def on_order_filled(self, event):
            records.append(
                _record(
                    "fill",
                    self.clock.timestamp_ns(),
                    self.alias[event.client_order_id],
                    id=str(event.trade_id),
                    event_ns=int(event.ts_event),
                    side=1 if event.order_side == OrderSide.BUY else -1,
                    qty=str(event.last_qty.as_decimal()),
                    price=str(event.last_px.as_decimal()),
                    fee=str(event.commission.as_decimal()),
                    currency=event.commission.currency.code,
                )
            )

    use_l2 = book is not None
    engine = BacktestEngine(
        config=BacktestEngineConfig(
            trader_id="RIFT-M45",
            logging=LoggingConfig(log_level="ERROR", bypass_logging=True),
            cache=CacheConfig(timestamps_as_iso8601=False),
        )
    )
    engine.add_venue(
        venue=venue,
        oms_type=OmsType.NETTING,
        account_type=AccountType.CASH
        if account_type_name == "CASH"
        else AccountType.MARGIN,
        starting_balances=[Money(starting_cash, USDT), Money(1000, BTC)]
        if account_type_name == "CASH"
        else [Money(starting_cash, USDT)],
        book_type=BookType.L2_MBP if use_l2 else BookType.L1_MBP,
        fill_model=FillModel(prob_fill_on_limit=1.0, prob_slippage=0.0, random_seed=7),
        fee_model=MakerTakerFeeModel(),
        latency_model=LatencyModel(base_latency_nanos=latency_ns),
        liquidity_consumption=True,
        trade_execution=False,
    )
    engine.add_instrument(inst)

    if use_l2:
        deltas = []
        for idx, (t, action, side_name, px, qty, is_last) in enumerate(book or []):
            ts = _ns(t, scale_ns)
            act = {
                "clear": BookAction.CLEAR,
                "add": BookAction.ADD,
                "update": BookAction.UPDATE,
            }[action]
            side = (
                OrderSide.BUY
                if side_name == "buy"
                else (
                    OrderSide.SELL if side_name == "sell" else OrderSide.NO_ORDER_SIDE
                )
            )
            order = (
                None
                if act == BookAction.CLEAR
                else BookOrder(side, inst.make_price(px), inst.make_qty(qty), idx + 1)
            )
            deltas.append(
                OrderBookDelta(
                    instrument_id=inst.id,
                    action=act,
                    order=order,
                    flags=RecordFlag.F_LAST if is_last else 0,
                    sequence=idx + 1,
                    ts_event=ts,
                    ts_init=ts,
                )
            )
        engine.add_data(deltas)
    else:
        q_objs = [
            QuoteTick(
                instrument_id=inst.id,
                bid_price=inst.make_price(bid),
                ask_price=inst.make_price(ask),
                bid_size=inst.make_qty(bsz),
                ask_size=inst.make_qty(asz),
                ts_event=_ns(t, scale_ns),
                ts_init=_ns(t, scale_ns),
            )
            for t, bid, ask, bsz, asz in (quotes or [])
        ]
        engine.add_data(q_objs)

    signals = [
        CustomData(
            DataType(Signal), Signal(i, _ns(row[0], scale_ns), _ns(row[0], scale_ns))
        )
        for i, row in enumerate(commands)
    ]
    engine.add_data(signals, client_id=client_id)
    engine.add_strategy(ProbeStrategy())
    try:
        engine.run()
    finally:
        engine.dispose()
    return capture_run, raw_native


def build_nautilus_specs() -> list[dict[str, Any]]:
    """36 genuinely distinct NautilusTrader scenario/configuration geometries."""
    q_up = [
        [0, "99.00", "100.00", 50, 50],
        [20, "105.00", "106.00", 50, 50],
        [40, "110.00", "111.00", 50, 50],
        [60, "102.00", "103.00", 50, 50],
    ]
    q_v = [
        [0, "100.00", "101.00", 50, 50],
        [20, "94.00", "95.00", 50, 50],
        [40, "108.00", "109.00", 50, 50],
        [60, "103.00", "104.00", 50, 50],
    ]
    l2_3lvl_ask = [
        [0, "clear", "none", "0.00", 0, False],
        [0, "add", "buy", "99.00", 20, False],
        [0, "add", "sell", "100.00", 2, False],
        [0, "add", "sell", "101.00", 3, False],
        [0, "add", "sell", "102.00", 4, True],
        [30, "clear", "none", "0.00", 0, False],
        [30, "add", "buy", "103.00", 20, False],
        [30, "add", "sell", "104.00", 20, True],
    ]
    l2_4lvl_bid = [
        [0, "clear", "none", "0.00", 0, False],
        [0, "add", "sell", "105.00", 20, False],
        [0, "add", "buy", "104.00", 1, False],
        [0, "add", "buy", "103.00", 2, False],
        [0, "add", "buy", "102.00", 2, False],
        [0, "add", "buy", "101.00", 3, True],
        [30, "clear", "none", "0.00", 0, False],
        [30, "add", "buy", "99.00", 20, False],
        [30, "add", "sell", "100.00", 20, True],
    ]
    return [
        # 1-5: L2 multi-level partials & partial cancels
        {
            "name": "nt_01_l2_3lvl_partial_cancel_buy",
            "geometry": "multi_partial_distinct_prices",
            "book": l2_3lvl_ask,
            "commands": [
                [10, "buy", "b1", 12, "102.00"],
                [15, "checkpoint", "partial"],
                [20, "cancel", "b1"],
                [25, "checkpoint", "canceled"],
            ],
        },
        {
            "name": "nt_02_l2_3lvl_full_fill_buy",
            "geometry": "multi_partial_complete",
            "book": l2_3lvl_ask,
            "commands": [
                [10, "buy", "b1", 9, "102.00"],
                [20, "checkpoint", "filled"],
                [35, "sell", "s1", 9, "103.00"],
                [45, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_03_l2_4lvl_partial_cancel_sell_margin",
            "geometry": "short_multi_partial_cancel",
            "book": l2_4lvl_bid,
            "account_type": "MARGIN",
            "commands": [
                [10, "sell", "s1", 10, "101.00"],
                [15, "checkpoint", "partial"],
                [20, "cancel", "s1"],
                [25, "checkpoint", "canceled"],
            ],
        },
        {
            "name": "nt_04_l2_partial_then_resting_fill",
            "geometry": "partial_then_complete",
            "book": l2_3lvl_ask,
            "commands": [
                [10, "buy", "b1", 5, "101.00"],
                [20, "checkpoint", "filled5"],
                [35, "sell", "s1", 5, "103.00"],
                [45, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_05_l2_cancel_near_final_exec",
            "geometry": "cancel_near_completion",
            "book": l2_3lvl_ask,
            "commands": [
                [10, "buy", "b1", 10, "102.00"],
                [15, "cancel", "b1"],
                [25, "checkpoint", "after_cancel"],
            ],
        },
        # 6-10: Fee models (zero, high precision rounding, maker rebates, mixed maker/taker)
        {
            "name": "nt_06_zero_fee_round_trip",
            "geometry": "zero_fee",
            "quotes": q_up,
            "maker_fee": "0.0",
            "taker_fee": "0.0",
            "commands": [
                [5, "buy", "b1", 4, "100.00"],
                [15, "checkpoint", "open"],
                [25, "sell", "s1", 4, "105.00"],
                [35, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_07_maker_rebate_round_trip",
            "geometry": "maker_rebate",
            "quotes": q_v,
            "maker_fee": "-0.0005",
            "taker_fee": "0.002",
            "commands": [
                [5, "buy", "b1", 4, "98.00"],
                [25, "checkpoint", "maker_bought"],
                [30, "sell", "s1", 4, "106.00"],
                [50, "checkpoint", "maker_flat"],
            ],
        },
        {
            "name": "nt_08_deep_maker_rebate_neg10bps",
            "geometry": "maker_rebate",
            "quotes": q_v,
            "maker_fee": "-0.001",
            "taker_fee": "0.003",
            "commands": [
                [5, "buy", "b1", 6, "98.00"],
                [25, "checkpoint", "bought"],
                [30, "sell", "s1", 6, "107.00"],
                [50, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_09_mixed_maker_rebate_and_taker_fee",
            "geometry": "mixed_maker_taker",
            "quotes": q_v,
            "maker_fee": "-0.0005",
            "taker_fee": "0.002",
            "commands": [
                [5, "buy", "b1", 5, "98.00"],
                [25, "checkpoint", "maker_open"],
                [45, "sell", "s1", 5, "108.00"],
                [55, "checkpoint", "taker_flat"],
            ],
        },
        {
            "name": "nt_10_fee_rounding_odd_rate_33bps",
            "geometry": "fee_rounding",
            "quotes": q_up,
            "maker_fee": "0.00033",
            "taker_fee": "0.00077",
            "commands": [
                [5, "buy", "b1", 7, "100.00"],
                [15, "checkpoint", "open"],
                [25, "sell", "s1", 7, "105.00"],
                [35, "checkpoint", "flat"],
            ],
        },
        # 11-15: Post-only rejections & lifecycle variants
        {
            "name": "nt_11_post_only_reject_buy",
            "geometry": "order_rejection",
            "quotes": q_up,
            "commands": [
                [5, "buy", "b1", 2, "100.00", True],
                [15, "checkpoint", "rejected"],
            ],
        },
        {
            "name": "nt_12_post_only_reject_sell",
            "geometry": "order_rejection",
            "quotes": q_up,
            "commands": [
                [5, "sell", "s1", 2, "99.00", True],
                [15, "checkpoint", "rejected"],
            ],
        },
        {
            "name": "nt_13_post_only_accept_then_fill",
            "geometry": "post_only_maker_fill",
            "quotes": q_v,
            "commands": [
                [5, "buy", "b1", 3, "98.00", True],
                [10, "checkpoint", "resting"],
                [25, "checkpoint", "filled"],
            ],
        },
        {
            "name": "nt_14_reject_then_valid_rt",
            "geometry": "reject_then_valid",
            "quotes": q_up,
            "commands": [
                [5, "buy", "rej1", 2, "100.00", True],
                [10, "checkpoint", "after_rej"],
                [12, "buy", "ok1", 2, "100.00"],
                [25, "sell", "ok2", 2, "105.00"],
                [35, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_15_cancel_resting_unfilled",
            "geometry": "cancel_unfilled",
            "quotes": q_up,
            "commands": [
                [5, "buy", "b1", 3, "90.00"],
                [10, "checkpoint", "open"],
                [12, "cancel", "b1"],
                [18, "checkpoint", "canceled"],
            ],
        },
        # 16-20: Concurrent & interleaved orders
        {
            "name": "nt_16_interleaved_two_buys_one_cancel",
            "geometry": "interleaved_orders",
            "quotes": q_v,
            "commands": [
                [5, "buy", "b1", 3, "96.00"],
                [6, "buy", "b2", 4, "90.00"],
                [15, "cancel", "b2"],
                [25, "checkpoint", "b1_filled"],
            ],
        },
        {
            "name": "nt_17_concurrent_three_orders_l2",
            "geometry": "concurrent_orders",
            "book": l2_3lvl_ask,
            "commands": [
                [10, "buy", "b1", 2, "100.00"],
                [10, "buy", "b2", 3, "101.00"],
                [10, "buy", "b3", 4, "102.00"],
                [20, "checkpoint", "all_filled"],
            ],
        },
        {
            "name": "nt_18_interleaved_scale_in_and_out",
            "geometry": "interleaved_scale",
            "quotes": q_up,
            "commands": [
                [5, "buy", "b1", 2, "100.00"],
                [10, "buy", "b2", 3, "100.00"],
                [15, "checkpoint", "pos5"],
                [25, "sell", "s1", 2, "105.00"],
                [30, "checkpoint", "pos3"],
                [45, "sell", "s2", 3, "110.00"],
                [55, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_19_concurrent_cancel_and_fill",
            "geometry": "concurrent_cancel_fill",
            "quotes": q_v,
            "commands": [
                [5, "buy", "b1", 2, "96.00"],
                [5, "buy", "b2", 2, "80.00"],
                [5, "buy", "b3", 2, "101.00"],
                [15, "cancel", "b2"],
                [25, "checkpoint", "done"],
            ],
        },
        {
            "name": "nt_20_four_concurrent_resting_grid",
            "geometry": "concurrent_grid",
            "quotes": q_v,
            "commands": [
                [5, "buy", "g1", 1, "98.00"],
                [5, "buy", "g2", 1, "96.00"],
                [5, "buy", "g3", 1, "95.00"],
                [5, "buy", "g4", 1, "90.00"],
                [25, "checkpoint", "after_drop"],
                [30, "cancel", "g4"],
                [35, "checkpoint", "final"],
            ],
        },
        # 21-24: Multi-cycle reopens (NETTING PositionSnapshot archiving)
        {
            "name": "nt_21_reopen_two_cash_cycles",
            "geometry": "reopen_closed_position",
            "quotes": q_up,
            "commands": [
                [5, "buy", "b1", 2, "100.00"],
                [10, "checkpoint", "c1_open"],
                [25, "sell", "s1", 2, "105.00"],
                [30, "checkpoint", "c1_flat"],
                [35, "buy", "b2", 3, "106.00"],
                [45, "sell", "s2", 3, "110.00"],
                [55, "checkpoint", "c2_flat"],
            ],
        },
        {
            "name": "nt_22_reopen_three_cash_cycles",
            "geometry": "reopen_three_cycles",
            "quotes": q_v,
            "commands": [
                [2, "buy", "b1", 2, "101.00"],
                [5, "sell", "s1", 2, "100.00"],
                [10, "checkpoint", "flat1"],
                [22, "buy", "b2", 3, "95.00"],
                [25, "sell", "s2", 3, "94.00"],
                [30, "checkpoint", "flat2"],
                [42, "buy", "b3", 1, "109.00"],
                [45, "sell", "s3", 1, "108.00"],
                [50, "checkpoint", "flat3"],
            ],
        },
        {
            "name": "nt_23_reopen_cash_partial_then_full_cycles",
            "geometry": "reopen_partial_cycle",
            "book": l2_3lvl_ask,
            "commands": [
                [10, "buy", "b1", 5, "101.00"],
                [32, "sell", "s1", 5, "103.00"],
                [35, "checkpoint", "flat1"],
                [38, "buy", "b2", 3, "104.00"],
                [42, "sell", "s2", 3, "103.00"],
                [48, "checkpoint", "flat2"],
            ],
        },
        {
            "name": "nt_24_reopen_four_cycles_dense_cp",
            "geometry": "dense_checkpoints",
            "quotes": q_up,
            "commands": [
                [2, "buy", "b1", 1, "100.00"],
                [4, "checkpoint", "c1"],
                [6, "sell", "s1", 1, "99.00"],
                [8, "checkpoint", "c2"],
                [22, "buy", "b2", 2, "106.00"],
                [24, "checkpoint", "c3"],
                [26, "sell", "s2", 2, "105.00"],
                [28, "checkpoint", "c4"],
                [42, "buy", "b3", 3, "111.00"],
                [44, "checkpoint", "c5"],
                [46, "sell", "s3", 3, "110.00"],
                [48, "checkpoint", "c6"],
            ],
        },
        # 25-30: MARGIN reversals & shorting (short RT, long->short, short->long, double reversal)
        {
            "name": "nt_25_margin_short_round_trip",
            "geometry": "short_round_trip",
            "quotes": q_v,
            "account_type": "MARGIN",
            "commands": [
                [5, "sell", "s1", 4, "100.00"],
                [15, "checkpoint", "short"],
                [25, "buy", "b1", 4, "95.00"],
                [35, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_26_margin_long_to_short_reversal",
            "geometry": "long_to_short_reversal",
            "quotes": q_up,
            "account_type": "MARGIN",
            "commands": [
                [5, "buy", "b1", 3, "100.00"],
                [15, "checkpoint", "long3"],
                [25, "sell", "s1", 5, "105.00"],
                [35, "checkpoint", "short2"],
                [45, "buy", "b2", 2, "111.00"],
                [55, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_27_margin_short_to_long_reversal",
            "geometry": "short_to_long_reversal",
            "quotes": q_v,
            "account_type": "MARGIN",
            "commands": [
                [5, "sell", "s1", 3, "100.00"],
                [15, "checkpoint", "short3"],
                [25, "buy", "b1", 7, "95.00"],
                [35, "checkpoint", "long4"],
                [45, "sell", "s2", 4, "108.00"],
                [55, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_28_margin_double_reversal",
            "geometry": "double_reversal",
            "quotes": q_v,
            "account_type": "MARGIN",
            "commands": [
                [5, "buy", "o1", 2, "101.00"],
                [15, "checkpoint", "l2"],
                [25, "sell", "o2", 5, "94.00"],
                [35, "checkpoint", "s3"],
                [45, "buy", "o3", 6, "109.00"],
                [55, "checkpoint", "l3"],
                [65, "sell", "o4", 3, "103.00"],
                [75, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_29_margin_reopen_short_then_long",
            "geometry": "reopen_opposite_side",
            "quotes": q_up,
            "account_type": "MARGIN",
            "commands": [
                [5, "sell", "s1", 3, "99.00"],
                [25, "buy", "b1", 3, "106.00"],
                [30, "checkpoint", "flat1"],
                [35, "buy", "b2", 4, "106.00"],
                [45, "sell", "s2", 4, "110.00"],
                [55, "checkpoint", "flat2"],
            ],
        },
        {
            "name": "nt_30_margin_rebate_reversal",
            "geometry": "maker_rebate_reversal",
            "quotes": q_v,
            "account_type": "MARGIN",
            "maker_fee": "-0.0005",
            "taker_fee": "0.002",
            "commands": [
                [5, "buy", "b1", 2, "98.00"],
                [25, "checkpoint", "long2"],
                [30, "sell", "s1", 5, "106.00"],
                [50, "checkpoint", "short3"],
            ],
        },
        # 31-33: Distinct timestamp & latency geometries
        {
            "name": "nt_31_microsecond_timestamp_geometry",
            "geometry": "timestamp_geometry",
            "quotes": q_up,
            "time_scale_ns": 100_000,
            "commands": [
                [5, "buy", "b1", 2, "100.00"],
                [15, "checkpoint", "open"],
                [25, "sell", "s1", 2, "105.00"],
                [35, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_32_multisecond_timestamp_geometry",
            "geometry": "timestamp_geometry",
            "quotes": q_up,
            "time_scale_ns": 1_000_000_000,
            "commands": [
                [5, "buy", "b1", 2, "100.00"],
                [15, "checkpoint", "open"],
                [25, "sell", "s1", 2, "105.00"],
                [35, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_33_nonzero_venue_latency_2ms",
            "geometry": "latency_geometry",
            "quotes": q_up,
            "latency_ns": 2_000_000,
            "commands": [
                [5, "buy", "b1", 3, "100.00"],
                [15, "checkpoint", "open"],
                [25, "sell", "s1", 3, "105.00"],
                [45, "checkpoint", "flat"],
            ],
        },
        # 34-36: Contract multipliers on CryptoFuture (mult=2, 5, 10)
        {
            "name": "nt_34_future_mult2_long_rt",
            "geometry": "contract_multiplier",
            "quotes": q_up,
            "account_type": "MARGIN",
            "multiplier": "2",
            "commands": [
                [5, "buy", "b1", 3, "100.00"],
                [15, "checkpoint", "open"],
                [25, "sell", "s1", 3, "105.00"],
                [35, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_35_future_mult5_short_rt",
            "geometry": "contract_multiplier",
            "quotes": q_v,
            "account_type": "MARGIN",
            "multiplier": "5",
            "commands": [
                [5, "sell", "s1", 2, "100.00"],
                [15, "checkpoint", "open"],
                [25, "buy", "b1", 2, "95.00"],
                [35, "checkpoint", "flat"],
            ],
        },
        {
            "name": "nt_36_future_mult10_reversal",
            "geometry": "contract_multiplier_reversal",
            "quotes": q_up,
            "account_type": "MARGIN",
            "multiplier": "10",
            "commands": [
                [5, "buy", "b1", 2, "100.00"],
                [15, "checkpoint", "long2"],
                [25, "sell", "s1", 5, "105.00"],
                [35, "checkpoint", "short3"],
                [45, "buy", "b2", 3, "111.00"],
                [55, "checkpoint", "flat"],
            ],
        },
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--capture-out", required=True, type=Path)
    parser.add_argument("--raw-out", required=True, type=Path)
    args = parser.parse_args(argv)

    ver = importlib.metadata.version("nautilus_trader")
    specs = build_nautilus_specs()
    runs: dict[str, Any] = {}
    raw_all: dict[str, Any] = {}
    for spec in specs:
        cap_run, raw_ev = run_nautilus_scenario(spec)
        runs[spec["name"]] = cap_run
        raw_all[spec["name"]] = raw_ev

    capture_payload = {
        "schema_version": 1,
        "engine": "nautilustrader",
        "version": ver,
        "python": platform.python_version(),
        "system": platform.system(),
        "seed": 7,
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
                "engine": "nautilustrader",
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
    print(f"nautilustrader {ver}: collected {len(specs)} scenarios")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
