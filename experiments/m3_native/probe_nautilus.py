"""Adversarial native conformance probes for NautilusTrader 1.231.0 (Track E/I).

Runs offline inside the isolated NautilusTrader 1.231.0 interpreter. Exercises:
1. multi_partial_cancel: 3 fills across 3 L2 ask price levels (100, 101, 102) + cancel
2. margin_long_to_short_reversal: AccountType.MARGIN + OmsType.NETTING single-order reversal +3 -> -2 -> 0
3. margin_short_round_trip: short 3 @ 110, cover 3 @ 100 on MARGIN/NETTING
4. interleaved_two_orders: two overlapping limit orders, partial fill + cancel on second + complete first
5. maker_rebate_round_trip: negative maker fee (-0.0005 rebate) across resting buy & sell fills!
6. zero_fee_round_trip: 0 maker / 0 taker fee control
"""

from __future__ import annotations

import importlib.metadata
import json
import platform
from decimal import Decimal
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
START_NS = 1_704_067_200_000_000_000  # 2024-01-01T00:00:00Z
MS = 1_000_000


def _ns(ms: int) -> int:
    return START_NS + ms * MS


def _record(kind: str, ts_ns: int, key: str, **fields) -> dict:
    return {
        "kind": kind,
        "ts_ns": int(ts_ns),
        ("id" if kind == "checkpoint" else "order"): key,
        **fields,
    }


def _run_nautilus_case(
    *,
    commands: list[list],
    book: list[list] | None = None,
    quotes: list[list] | None = None,
    account_type_name: str = "CASH",
    oms_type_name: str = "NETTING",
    maker_fee: str = "0.001",
    taker_fee: str = "0.002",
    starting_cash: int = 1_000_000,
) -> dict:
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
        BookAction,
        BookType,
        OmsType,
        OrderSide,
        RecordFlag,
    )
    from nautilus_trader.model.identifiers import ClientId, InstrumentId, Symbol, Venue
    from nautilus_trader.model.instruments import CurrencyPair
    from nautilus_trader.model.objects import Money, Price, Quantity
    from nautilus_trader.trading.strategy import Strategy

    client_id = ClientId("RIFT-M3")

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

    venue = Venue("SIM")
    inst = CurrencyPair(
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

    run: dict = {
        "currency": inst.quote_currency.code,
        "basis": "linear_average_cost",
        "multiplier": "1",
        "instrument": str(inst.id),
        "records": [],
        "coverage": [],
        "checkpoints": [row[2] for row in commands if row[1] == "checkpoint"],
        "native": {"position_snapshots": [], "account_snapshots": []},
    }
    records = run["records"]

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
                run["native"]["position_snapshots"].append(
                    {
                        "checkpoint": key,
                        "active_count": len(all_positions),
                        "archived_snapshot_count": len(snapshots),
                        "portfolio_realized_pnl": str(net),
                        "positions": [
                            {
                                "id": str(pos.id),
                                "side": pos.side.name,
                                "signed_qty": str(pos.signed_qty),
                                "realized_pnl": (
                                    str(pos.realized_pnl.as_decimal())
                                    if pos.realized_pnl is not None
                                    else None
                                ),
                                "is_closed": pos.is_closed,
                            }
                            for pos in all_positions
                        ],
                        "archived_snapshots": [
                            {
                                "id_prefix": str(snap.id).rsplit("-", 5)[0],
                                "has_uuid_suffix": len(str(snap.id).split("-")) >= 6,
                                "side": snap.side.name,
                                "realized_pnl": (
                                    str(snap.realized_pnl.as_decimal())
                                    if snap.realized_pnl is not None
                                    else None
                                ),
                            }
                            for snap in snapshots
                        ],
                    }
                )
                run["native"]["account_snapshots"].append(
                    {
                        "checkpoint": key,
                        "account_type": account_type_name,
                        "balance_total": str(cash),
                        "commission": str(fees),
                        "net_position": str(self.portfolio.net_position(inst.id)),
                    }
                )
                states = {
                    "ACCEPTED": "OPEN",
                    "PARTIALLY_FILLED": "PARTIAL",
                    "DENIED": "REJECTED",
                }
                actual = {
                    "position": str(self.portfolio.net_position(inst.id)),
                    "fees": str(fees),
                    "realized_net": str(net),
                    "realized_gross": str(net + fees),
                    "orders": {
                        ok: {
                            "state": states.get(o.status.name, o.status.name),
                            "executed": str(o.filled_qty),
                        }
                        for ok, o in self.orders.items()
                    },
                }
                # Only CASH accounts settle full spot notional into balance_total;
                # MARGIN accounts settle realized PnL + fees, so gross_flow is omitted.
                if account_type_name == "CASH":
                    actual["gross_flow"] = str(cash - Decimal(starting_cash) + fees)
                records.append(_record("checkpoint", now, key, actual=actual))

        def _ack(self, kind: str, event) -> None:
            records.append(
                _record(
                    kind,
                    self.clock.timestamp_ns(),
                    self.alias[event.client_order_id],
                    event_ns=event.ts_event,
                )
            )

        def on_order_accepted(self, event):
            self._ack("accept", event)

        def on_order_canceled(self, event):
            self._ack("cancel_ack", event)

        def on_order_rejected(self, event):
            self._ack("reject", event)

        def on_order_cancel_rejected(self, event):
            self._ack("cancel_reject", event)

        def on_order_filled(self, event):
            records.append(
                _record(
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

    eng = BacktestEngine(
        config=BacktestEngineConfig(
            cache=CacheConfig(database=None),
            logging=LoggingConfig(bypass_logging=True),
            run_analysis=False,
        )
    )
    try:
        venue_kwargs = {
            "venue": venue,
            "oms_type": getattr(OmsType, oms_type_name),
            "account_type": getattr(AccountType, account_type_name),
            "starting_balances": [Money(starting_cash, USDT)],
            "book_type": BookType.L2_MBP if book is not None else BookType.L1_MBP,
            "fill_model": FillModel(random_seed=7),
            "fee_model": MakerTakerFeeModel(),
            "latency_model": LatencyModel(0),
            "liquidity_consumption": True,
            "trade_execution": False,
        }
        if account_type_name == "MARGIN":
            venue_kwargs["base_currency"] = USDT
        eng.add_venue(**venue_kwargs)
        eng.add_instrument(inst)
        eng.add_strategy(ProbeStrategy())
        if book is not None:
            eng.add_data(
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
                        _ns(ms),
                        _ns(ms),
                    )
                    for seq, (ms, side, px, qty) in enumerate(book, 1)
                ]
            )
        if quotes is not None:
            eng.add_data(
                [
                    QuoteTick(
                        inst.id,
                        inst.make_price(bid),
                        inst.make_price(ask),
                        inst.make_qty(100),
                        inst.make_qty(100),
                        _ns(ms),
                        _ns(ms),
                    )
                    for ms, bid, ask in quotes
                ]
            )
        sig_type = DataType(Signal)
        eng.add_data(
            [
                CustomData(sig_type, Signal(i, _ns(row[0]), _ns(row[0])))
                for i, row in enumerate(commands)
            ],
            client_id=client_id,
        )
        eng.run()
    finally:
        eng.dispose()
    return run


def main() -> int:
    ver = importlib.metadata.version("nautilus-trader")
    if ver != "1.231.0":
        raise SystemExit(f"Expected nautilus-trader 1.231.0, got {ver}")

    runs = {
        "multi_partial_cancel": _run_nautilus_case(
            book=[
                [1, "bid", 99, 50],
                [1, "ask", 100, 3],
                [1, "ask", 101, 4],
                [1, "ask", 102, 5],
            ],
            commands=[
                [2, "buy", "o1", 20, 102],
                [5, "checkpoint", "after_3_partials"],
                [6, "cancel", "o1"],
                [10, "checkpoint", "after_cancel"],
            ],
        ),
        "margin_long_to_short_reversal": _run_nautilus_case(
            account_type_name="MARGIN",
            oms_type_name="NETTING",
            quotes=[
                [1, 99, 100],
                [10, 110, 111],
                [20, 104, 105],
            ],
            commands=[
                [2, "buy", "open_long", 3, 100],
                [5, "checkpoint", "long_open"],
                [12, "sell", "reverse_short", 5, 110],
                [15, "checkpoint", "reversed_short"],
                [22, "buy", "flatten_short", 2, 105],
                [25, "checkpoint", "flattened"],
            ],
        ),
        "margin_short_round_trip": _run_nautilus_case(
            account_type_name="MARGIN",
            oms_type_name="NETTING",
            quotes=[
                [1, 110, 111],
                [10, 99, 100],
            ],
            commands=[
                [2, "sell", "short_open", 3, 110],
                [5, "checkpoint", "short_opened"],
                [12, "buy", "short_cover", 3, 100],
                [15, "checkpoint", "short_closed"],
            ],
        ),
        "interleaved_two_orders": _run_nautilus_case(
            book=[
                [1, "bid", 98, 50],
                [1, "ask", 100, 4],
                [15, "ask", 100, 6],
            ],
            commands=[
                [2, "buy", "o1", 10, 100],
                [3, "buy", "o2", 5, 99],
                [5, "checkpoint", "o1_partial_o2_open"],
                [8, "cancel", "o2"],
                [10, "checkpoint", "o2_canceled"],
                [20, "checkpoint", "o1_filled"],
            ],
        ),
        "maker_rebate_round_trip": _run_nautilus_case(
            maker_fee="-0.0005",
            taker_fee="0.002",
            quotes=[
                [1, 99, 101],
                [5, 99, 100],
                [10, 109, 111],
                [15, 110, 111],
            ],
            commands=[
                [2, "buy", "maker_buy", 4, 100],
                [7, "checkpoint", "opened_rebate"],
                [12, "sell", "maker_sell", 4, 110],
                [17, "checkpoint", "closed_rebate"],
            ],
        ),
        "two_round_trips_cash_netting_cycle": _run_nautilus_case(
            account_type_name="CASH",
            oms_type_name="NETTING",
            quotes=[
                [1, 99, 100],
                [10, 110, 111],
                [20, 104, 105],
                [30, 115, 116],
            ],
            commands=[
                [2, "buy", "b1", 2, 100],
                [5, "checkpoint", "cycle1_open"],
                [12, "sell", "s1", 2, 110],
                [15, "checkpoint", "cycle1_closed"],
                [22, "buy", "b2", 3, 105],
                [25, "checkpoint", "cycle2_open"],
                [32, "sell", "s2", 3, 115],
                [35, "checkpoint", "cycle2_closed"],
            ],
        ),
        "zero_fee_round_trip": _run_nautilus_case(
            maker_fee="0.0",
            taker_fee="0.0",
            quotes=[
                [1, 99, 100],
                [10, 110, 111],
            ],
            commands=[
                [2, "buy", "entry", 2, 100],
                [5, "checkpoint", "opened"],
                [12, "sell", "exit", 2, 110],
                [15, "checkpoint", "closed"],
            ],
        ),
    }

    print(
        json.dumps(
            {
                "schema_version": 1,
                "engine": "nautilustrader",
                "version": ver,
                "python": platform.python_version(),
                "system": platform.system(),
                "seed": 0,
                "runs": runs,
            },
            indent=2,
            sort_keys=True,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
