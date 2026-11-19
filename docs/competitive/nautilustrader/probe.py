"""Synthetic offline probes for NautilusTrader 1.231.0."""

import hashlib
import json
import platform
import random
from importlib.metadata import version
from pathlib import Path
from tempfile import TemporaryDirectory

from nautilus_trader.backtest.engine import BacktestDataIterator, BacktestEngine
from nautilus_trader.backtest.models import FillModel, LatencyModel, MakerTakerFeeModel
from nautilus_trader.backtest.node import BacktestNode
from nautilus_trader.config import (
    BacktestDataConfig,
    BacktestEngineConfig,
    BacktestRunConfig,
    BacktestVenueConfig,
    CacheConfig,
    LoggingConfig,
)
from nautilus_trader.core.data import Data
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
    TradingState,
)
from nautilus_trader.model.identifiers import ClientId
from nautilus_trader.model.objects import Money
from nautilus_trader.persistence.catalog.parquet import ParquetDataCatalog
from nautilus_trader.test_kit.providers import TestInstrumentProvider
from nautilus_trader.trading.strategy import Strategy

ROOT = Path(__file__).resolve().parent
CONFIG = json.loads((ROOT / "fixture.json").read_text(encoding="utf-8"))
CLIENT = ClientId("RIFT-AUDIT")
INSTRUMENT = TestInstrumentProvider.btcusdt_binance()


def ns(ms):
    return CONFIG["epoch_ns"] + ms * 1_000_000


class Signal(Data):
    def __init__(self, kind, value, event_ms, init_ms):
        self.kind = kind
        self.value = value
        self._event = ns(event_ms)
        self._init = ns(init_ms)

    @property
    def ts_event(self):
        return self._event

    @property
    def ts_init(self):
        return self._init


SIGNAL = DataType(Signal)


def engine_config():
    return BacktestEngineConfig(
        cache=CacheConfig(database=None),
        logging=LoggingConfig(bypass_logging=True),
        run_analysis=False,
    )


def engine(book_type=BookType.L1_MBP):
    sim = BacktestEngine(engine_config())
    sim.add_venue(
        venue=INSTRUMENT.id.venue,
        oms_type=OmsType.NETTING,
        account_type=AccountType.CASH,
        starting_balances=[Money(CONFIG["cash"], INSTRUMENT.quote_currency)],
        book_type=book_type,
        fill_model=FillModel(random_seed=CONFIG["seed"]),
        fee_model=MakerTakerFeeModel(),
        latency_model=LatencyModel(CONFIG["latency_ns"]),
        liquidity_consumption=True,
        trade_execution=False,
    )
    sim.add_instrument(INSTRUMENT)
    return sim


def add_signals(sim, signals):
    sim.add_data(
        [CustomData(SIGNAL, Signal(*row)) for row in signals], client_id=CLIENT
    )


def quote(ms, bid, ask):
    return QuoteTick(
        INSTRUMENT.id,
        INSTRUMENT.make_price(bid),
        INSTRUMENT.make_price(ask),
        INSTRUMENT.make_qty(100),
        INSTRUMENT.make_qty(100),
        ns(ms),
        ns(ms),
    )


class Observer(Strategy):
    def __init__(self):
        super().__init__()
        self.received = []
        self.reference = []
        self.decisions = []
        self.last = None

    def on_start(self):
        self.subscribe_data(SIGNAL, client_id=CLIENT)
        self.subscribe_quote_ticks(INSTRUMENT.id)

    def on_quote_tick(self, tick):
        self.reference.append([tick.ts_event, tick.ts_init, float(tick.bid_price)])

    def on_data(self, data):
        clock = self.clock.timestamp_ns()
        self.received.append(
            [data.kind, data.value, data.ts_event, data.ts_init, clock]
        )
        if data.kind == "observation":
            self.last = data
        elif data.kind == "decision":
            assert self.last.ts_event <= self.last.ts_init <= clock
            self.decisions.append(
                [
                    clock,
                    self.last.ts_event,
                    self.last.ts_init,
                    self.last.value > CONFIG["threshold"],
                ],
            )


def node_batch():
    with TemporaryDirectory() as scratch:
        catalog = ParquetDataCatalog(scratch)
        catalog.write_data([INSTRUMENT])
        catalog.write_data([quote(*row) for row in CONFIG["batch_quotes"]])
        venue = BacktestVenueConfig(
            name=str(INSTRUMENT.id.venue),
            oms_type="NETTING",
            account_type="CASH",
            starting_balances=[f"{CONFIG['cash']} {INSTRUMENT.quote_currency}"],
        )
        data = BacktestDataConfig(
            catalog_path=scratch,
            data_cls="nautilus_trader.model.data:QuoteTick",
            instrument_id=INSTRUMENT.id,
        )
        configs = [
            BacktestRunConfig(
                venues=[venue],
                data=[data],
                engine=engine_config(),
                start=ns(0),
                end=ns(end),
                raise_exception=True,
            )
            for end in CONFIG["batch_end_ms"]
        ]
        node = BacktestNode(configs)
        try:
            results = node.run()
            assert [item.run_config_id for item in results] == [
                item.id for item in configs
            ]
            iterations = [item.iterations for item in results]
            assert iterations == [1, 2], iterations
            return iterations
        finally:
            node.dispose()


def fill_rng_is_process_global():
    before = random.getstate()
    try:
        first = FillModel(prob_fill_on_limit=0.5, random_seed=CONFIG["seed"])
        seeded = random.getstate()
        FillModel(prob_fill_on_limit=0.5, random_seed=CONFIG["seed"] + 1)
        reseeded = random.getstate()
        first.is_limit_filled()
        assert seeded != reseeded and random.getstate() != reseeded
        return True
    finally:
        random.setstate(before)


def nt01():
    rows = CONFIG["equal_timestamp_signals"]

    def stream_order(prepend):
        iterator = BacktestDataIterator()
        iterator.add_data("a", [Signal(*rows[0])])
        iterator.add_data("b", [Signal(*rows[1])], append_data=not prepend)
        return [item.value for item in iterator]

    sim = engine()
    try:
        strategy = Observer()
        sim.add_strategy(strategy)
        add_signals(sim, rows)
        sim.run()
        trace = strategy.received.copy()
        assert [item[1] for item in trace] == [1, 2, 3]
        assert all(item[-1] == item[-2] for item in trace)
        assert trace[0][2] > trace[1][2]  # arrival tie does not sort by event time
        sim.reset()
        assert strategy.received == trace
        strategy.received.clear()
        sim.run()
        assert strategy.received == trace
        assert stream_order(False) == [1, 2]
        assert stream_order(True) == [2, 1]
        return {
            "trace": trace,
            "append": [1, 2],
            "prepend": [2, 1],
            "reset_repeats": True,
            "strategy_trace_survives_reset": True,
            "fill_model_uses_process_global_rng": fill_rng_is_process_global(),
            "node_batch_iterations": node_batch(),
        }
    finally:
        sim.dispose()


def nt02():
    inputs = CONFIG["staleness"]

    def trial(delay):
        sim = engine()
        try:
            strategy = Observer()
            sim.add_strategy(strategy)
            sim.add_data(
                [quote(ms, price, price + 1) for ms, price in inputs["market"]]
            )
            observations = [
                (
                    "observation",
                    price,
                    ms,
                    ms + (delay if ms == inputs["delayed_event_ms"] else 0),
                )
                for ms, price in inputs["market"]
            ]
            decisions = [("decision", 0, ms, ms) for ms in inputs["decision_ms"]]
            add_signals(sim, observations + decisions)
            sim.run()
            return {"reference": strategy.reference, "decisions": strategy.decisions}
        finally:
            sim.dispose()

    nominal = trial(0)
    delayed = trial(inputs["delay_ms"])
    assert nominal == trial(0)
    assert delayed == trial(inputs["delay_ms"])
    assert nominal["reference"] == delayed["reference"]
    assert [d[-1] for d in nominal["decisions"]] == [True, False, False]
    assert [d[-1] for d in delayed["decisions"]] == [True, True, False]
    return {"nominal": nominal, "delayed": delayed}


class ExecutionProbe(Observer):
    def __init__(self, quantity, limit_price, risk_engine=None, guard=False):
        super().__init__()
        self.quantity = quantity
        self.limit_price = limit_price
        self.risk_engine = risk_engine
        self.guard = guard
        self.order = None
        self.fills = []
        self.denials = []
        self.snapshots = []
        self.cash_trace = []

    def on_data(self, data):
        super().on_data(data)
        if data.kind == "submit":
            limit_ns = CONFIG["max_age_ms"] * 1_000_000
            if self.guard and self.clock.timestamp_ns() - self.last.ts_event > limit_ns:
                self.risk_engine.set_trading_state(TradingState.HALTED)
            self.order = self.order_factory.limit(
                instrument_id=INSTRUMENT.id,
                order_side=OrderSide.BUY,
                quantity=INSTRUMENT.make_qty(self.quantity),
                price=INSTRUMENT.make_price(self.limit_price),
            )
            self.submit_order(self.order)
        elif data.kind == "snapshot":
            currency = INSTRUMENT.quote_currency
            account = self.cache.account_for_venue(INSTRUMENT.id.venue)
            commission = account.commission(currency)
            self.cash_trace.append(
                [
                    self.clock.timestamp_ns(),
                    float(account.balance_total(currency).as_decimal()),
                    float(commission.as_decimal()) if commission else 0.0,
                ]
            )
            self.snapshots.append(
                [
                    self.clock.timestamp_ns(),
                    self.order.status.name,
                    float(self.order.filled_qty),
                    float(self.portfolio.net_position(INSTRUMENT.id)),
                ],
            )

    def on_order_filled(self, event):
        self.fills.append(
            [
                event.ts_event,
                event.ts_init,
                float(event.last_qty),
                float(event.last_px),
                float(event.commission.as_decimal()),
                event.commission.currency.code,
            ]
        )

    def on_order_denied(self, event):
        self.denials.append([event.ts_event, event.ts_init, event.reason])


def execution_result(strategy):
    return {
        "fills": strategy.fills,
        "snapshots": strategy.snapshots,
        "denials": strategy.denials,
        "cash_trace": strategy.cash_trace,
    }


def nt03():
    inputs = CONFIG["partial_fill"]

    def trial(offers):
        sim = engine(BookType.L2_MBP)
        try:
            strategy = ExecutionProbe(inputs["quantity"], inputs["limit"])
            sim.add_strategy(strategy)
            rows = [
                OrderBookDelta(
                    INSTRUMENT.id,
                    BookAction.ADD,
                    BookOrder(
                        OrderSide.SELL if side == "ask" else OrderSide.BUY,
                        INSTRUMENT.make_price(price),
                        INSTRUMENT.make_qty(qty),
                        0,
                    ),
                    RecordFlag.F_LAST.value,
                    seq,
                    ns(ms),
                    ns(ms),
                )
                for seq, (ms, side, price, qty) in enumerate(inputs["book"] + offers, 1)
            ]
            sim.add_data(rows)
            add_signals(sim, inputs["signals"])
            sim.run()
            return execution_result(strategy)
        finally:
            sim.dispose()

    partial = trial(inputs["partial_offers"])
    control = trial(inputs["control_offers"])
    assert [f[2:] for f in partial["fills"]] == [
        [5, 100, 0.5, "USDT"],
        [15, 100, 1.5, "USDT"],
    ], partial
    assert [f[2:] for f in control["fills"]] == [[20, 100, 2, "USDT"]], control
    assert [s[1:] for s in partial["snapshots"]] == [
        ["PARTIALLY_FILLED", 5, 5],
        ["FILLED", 20, 20],
    ], partial
    assert control["snapshots"][-1][1:] == ["FILLED", 20, 20], control
    assert [row[1:] for row in partial["cash_trace"]] == [
        [999499.5, 0.5],
        [997998, 2],
    ], partial
    assert control["cash_trace"][-1][1:] == [997998, 2], control
    assert not partial["denials"] and not control["denials"]
    return {"partial": partial, "control": control}


def nt04():
    inputs = CONFIG["risk"]

    def trial(stale, guard):
        sim = engine()
        try:
            strategy = ExecutionProbe(1, inputs["limit"], sim.kernel.risk_engine, guard)
            sim.add_strategy(strategy)
            sim.add_data([quote(*row) for row in inputs["quotes"]])
            signal = inputs["stale_signal"] if stale else inputs["fresh_signal"]
            add_signals(sim, [signal, *inputs["signals"]])
            sim.run()
            return execution_result(strategy)
        finally:
            sim.dispose()

    fresh = trial(False, True)
    stale_open = trial(True, False)
    stale_halted = trial(True, True)
    assert fresh == stale_open
    assert fresh["snapshots"][-1][1:] == ["FILLED", 1, 1], fresh
    assert stale_halted["snapshots"][-1][1:] == ["DENIED", 0, 0], stale_halted
    assert not stale_halted["fills"] and len(stale_halted["denials"]) == 1
    assert stale_halted["cash_trace"][-1][1:] == [CONFIG["cash"], 0], stale_halted
    assert "HALTED" in stale_halted["denials"][0][-1]
    return {
        "fresh_guarded": fresh,
        "stale_unguarded": stale_open,
        "stale_guarded": stale_halted,
    }


if __name__ == "__main__":
    assert version("nautilus-trader") == "1.231.0"
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "os": platform.system(),
                "nautilus": version("nautilus-trader"),
                "inputs_sha256": hashlib.sha256(
                    (ROOT / "fixture.json").read_bytes()
                ).hexdigest(),
                "NT-01": nt01(),
                "NT-02": nt02(),
                "NT-03": nt03(),
                "NT-04": nt04(),
            },
            indent=2,
            sort_keys=True,
        )
    )
