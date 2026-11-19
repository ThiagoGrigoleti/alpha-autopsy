"""Offline synthetic probes for the RIFT-002 HftBacktest audit."""

import json
import platform
from importlib.metadata import version
from math import isclose

import hftbacktest as hbt
import numpy as np
from hftbacktest.data.validation import correct_local_timestamp, validate_event_order
from hftbacktest.order import FILLED, PARTIALLY_FILLED

MS = 1_000_000
SECOND = 1_000 * MS
BOTH = hbt.EXCH_EVENT | hbt.LOCAL_EVENT
BID = hbt.BUY_EVENT | hbt.DEPTH_EVENT
ASK = hbt.SELL_EVENT | hbt.DEPTH_EVENT
BID_TICK = 200
MAKER_FEE = 0.001


def event(flags, exchange_time, price, quantity, *, local_time=None, order_id=0):
    if local_time is None:
        local_time = exchange_time
    return (flags, exchange_time, local_time, price, quantity, order_id, 0, 0.0)


def asset(events):
    configured = hbt.BacktestAsset().add_data(events).linear_asset(1.0)
    latency = getattr(configured, "constant_order_latency", configured.constant_latency)
    return (
        latency(MS, MS)
        .trading_value_fee_model(MAKER_FEE, 0.002)
        .tick_size(0.5)
        .lot_size(1.0)
    )


def partial_fill(order_qty, trade, cross):
    rows = [event(BOTH | BID, SECOND, 100, 10), event(BOTH | ASK, SECOND, 100.5, 10)]
    if trade:
        rows.append(event(BOTH | hbt.SELL_EVENT | hbt.TRADE_EVENT, 3 * SECOND, 100, 15))
    if cross:
        rows.append(event(BOTH | ASK, 5 * SECOND, 100, 7))
    rows.append(event(BOTH | ASK, 8 * SECOND, 101, 4))
    events = np.array(rows, dtype=hbt.event_dtype)
    validate_event_order(events)
    configured = asset(events).power_prob_queue_model(2.0).partial_fill_exchange()
    backtest = hbt.HashMapMarketDepthBacktest([configured])
    try:
        assert backtest.elapse(SECOND) == 0
        assert backtest.current_timestamp == 2 * SECOND
        assert (
            backtest.submit_buy_order(0, 1, 100.0, order_qty, hbt.GTC, hbt.LIMIT, False)
            == 0
        )
        assert backtest.elapse(4 * SECOND) == 0
        order = backtest.orders(0).get(1)
        state = backtest.state_values(0)
        assert order is not None
        assert backtest.position(0) == state.position
        return {
            "position": state.position,
            "status": int(order.status),
            "last_exec_qty": order.exec_qty,
            "leaves_qty": order.leaves_qty,
            "balance": state.balance,
            "fee": state.fee,
            "num_trades": int(state.num_trades),
        }
    finally:
        backtest.close()


def check_partial_fills(release):
    results = {
        "full_by_trade": partial_fill(5, True, False),
        "partial_only": partial_fill(20, True, False),
        "partial_then_cross": partial_fill(20, True, True),
        "full_by_cross": partial_fill(20, False, True),
    }
    expected = {
        "full_by_trade": (5, FILLED, 5, 0),
        "partial_only": (0, PARTIALLY_FILLED, 5, 15),
        "partial_then_cross": (15, FILLED, 15, 0)
        if release == "2.4.4"
        else (0, PARTIALLY_FILLED, 5, 15),
        "full_by_cross": (20, FILLED, 20, 0),
    }
    for name, result in results.items():
        position, status, filled, leaves = expected[name]
        assert (
            result["position"],
            result["status"],
            result["last_exec_qty"],
            result["leaves_qty"],
        ) == (position, status, filled, leaves), (name, result)
        assert isclose(result["balance"], -100 * position), (name, result)
        assert isclose(result["fee"], 100 * position * MAKER_FEE), (name, result)
        assert result["num_trades"] == int(position > 0), (name, result)
    return results


def observed_bids(events, native_delay=0):
    validate_event_order(events)
    configured = asset(events).no_partial_fill_exchange()
    if native_delay:
        configured.latency_offset(native_delay)
    backtest = hbt.HashMapMarketDepthBacktest([configured])
    try:
        assert backtest.elapse(1) == 0
        quantities = []
        for elapsed_ms in (50, 200, 300, 400):
            decision_time = 2 * SECOND + elapsed_ms * MS
            assert backtest.elapse(decision_time - backtest.current_timestamp) == 0
            assert backtest.current_timestamp == decision_time
            quantities.append(backtest.depth(0).bid_qty_at_tick(BID_TICK))
        return quantities
    finally:
        backtest.close()


def check_observation_paths():
    initial = [event(BOTH | BID, SECOND, 100, 2), event(BOTH | ASK, SECOND, 101, 4)]
    updates = [(2 * SECOND, 8), (2 * SECOND + 100 * MS, 1)]
    end = [event(BOTH | ASK, 4 * SECOND, 101, 4)]
    exchange_updates = [
        event(hbt.EXCH_EVENT | BID, ts, 100, qty) for ts, qty in updates
    ]
    scenarios = {
        "nominal": [(0, 8), (0, 1)],
        "delay_250ms": [(250, 8), (250, 1)],
        "drop_second": [(0, 8), None],
        "reorder_first": [(250, 8), (0, 1)],
        "alter_first_quantity": [(0, 4), (0, 1)],
    }
    outputs = {}
    reference = None
    for name, deliveries in scenarios.items():
        local_updates = []
        for (ts, _), delivery in zip(updates, deliveries, strict=True):
            if delivery is not None:
                delay_ms, qty = delivery
                local_updates.append(
                    event(
                        hbt.LOCAL_EVENT | BID,
                        ts,
                        100,
                        qty,
                        local_time=ts + delay_ms * MS,
                    )
                )
        local_updates.sort(key=lambda row: row[2])
        events = np.array(
            initial + exchange_updates + local_updates + end, dtype=hbt.event_dtype
        )
        exchange_events = events[events["ev"] & hbt.EXCH_EVENT != 0]
        if reference is None:
            reference = exchange_events
        np.testing.assert_array_equal(exchange_events, reference)
        outputs[name] = observed_bids(events)
        assert observed_bids(events) == outputs[name]

    assert outputs == {
        "nominal": [8, 1, 1, 1],
        "delay_250ms": [2, 2, 8, 1],
        "drop_second": [8, 8, 8, 8],
        "reorder_first": [2, 1, 8, 8],
        "alter_first_quantity": [4, 1, 1, 1],
    }, outputs
    native_input = (
        initial + [event(BOTH | BID, ts, 100, qty) for ts, qty in updates] + end
    )
    outputs["native_delay_250ms"] = observed_bids(
        np.array(native_input, dtype=hbt.event_dtype), 250 * MS
    )
    assert outputs["native_delay_250ms"] == outputs["delay_250ms"]
    return outputs


def check_timestamp_preparation():
    events = np.array(
        [
            event(BOTH | BID, SECOND, 100, 2, local_time=SECOND + 10),
            event(BOTH | BID, 2 * SECOND, 100, 3, local_time=2 * SECOND - 5),
        ],
        dtype=hbt.event_dtype,
    )
    validate_event_order(events)
    try:
        validate_event_order(events[::-1].copy())
    except ValueError:
        pass
    else:
        raise AssertionError("The validator accepted descending stream timestamps.")
    corrected = correct_local_timestamp(events.copy(), 100.0)
    np.testing.assert_array_equal(corrected["exch_ts"], events["exch_ts"])
    offsets = (corrected["local_ts"] - corrected["exch_ts"]).tolist()
    assert offsets == [115, 100]
    return offsets


def compare_threshold_decisions(observations):
    # The audit supplies this alignment and comparison outside HftBacktest.
    decisions = [quantity > 5 for quantity in observations["nominal"]]
    counts = {
        name: sum(
            nominal != (quantity > 5)
            for nominal, quantity in zip(decisions, quantities, strict=True)
        )
        for name, quantities in observations.items()
    }
    assert counts == {
        "nominal": 0,
        "delay_250ms": 2,
        "drop_second": 3,
        "reorder_first": 3,
        "alter_first_quantity": 1,
        "native_delay_250ms": 2,
    }, counts
    return counts


def check_l3_depth():
    events = np.array(
        [
            event(
                BOTH | hbt.BUY_EVENT | hbt.ADD_ORDER_EVENT, SECOND, 100, 2, order_id=10
            ),
            event(
                BOTH | hbt.SELL_EVENT | hbt.ADD_ORDER_EVENT, SECOND, 101, 4, order_id=11
            ),
            event(
                BOTH | hbt.BUY_EVENT | hbt.MODIFY_ORDER_EVENT,
                2 * SECOND,
                100,
                5,
                order_id=10,
            ),
            event(
                BOTH | hbt.BUY_EVENT | hbt.CANCEL_ORDER_EVENT,
                3 * SECOND,
                100,
                0,
                order_id=10,
            ),
            event(
                BOTH | hbt.SELL_EVENT | hbt.ADD_ORDER_EVENT,
                4 * SECOND,
                102,
                1,
                order_id=12,
            ),
        ],
        dtype=hbt.event_dtype,
    )
    validate_event_order(events)
    configured = asset(events).l3_fifo_queue_model().no_partial_fill_exchange()
    backtest = hbt.HashMapMarketDepthBacktest([configured])
    try:
        assert backtest.elapse(50 * MS) == 0
        quantities = [backtest.depth(0).bid_qty_at_tick(BID_TICK)]
        for _ in range(2):
            assert backtest.elapse(SECOND) == 0
            quantities.append(backtest.depth(0).bid_qty_at_tick(BID_TICK))
        assert quantities == [2, 5, 0]
        return quantities
    finally:
        backtest.close()


if __name__ == "__main__":
    release = version("hftbacktest")
    assert release in {"2.3.0", "2.4.4"}
    print(
        json.dumps(
            {
                "python": platform.python_version(),
                "hftbacktest": release,
                "numpy": version("numpy"),
                "numba": version("numba"),
                "llvmlite": version("llvmlite"),
            },
            sort_keys=True,
        )
    )
    print(json.dumps({"partial_fills": check_partial_fills(release)}, sort_keys=True))
    if release == "2.4.4":
        observations = check_observation_paths()
        print(
            json.dumps(
                {
                    "observed_bid_quantities": observations,
                    "threshold_decision_divergence": compare_threshold_decisions(
                        observations
                    ),
                },
                sort_keys=True,
            )
        )
        print(
            json.dumps(
                {
                    "corrected_clock_offsets_ns": check_timestamp_preparation(),
                    "l3_bid_quantities": check_l3_depth(),
                },
                sort_keys=True,
            )
        )
