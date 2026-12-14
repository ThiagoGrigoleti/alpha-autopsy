"""Adversarial native conformance probes for HftBacktest 2.4.4 (Track E/I).

Runs offline inside the isolated HftBacktest 2.4.4 interpreter. Exercises:
1. buy_partial_cancel_repro: pinned reproduction of issue #316 (BUY partial fill + cancel)
2. sell_short_partial_cancel: NEW short-side partial fill + cancel probe
3. multi_partial_then_full_fill: NEW non-coalesced 2-partial + 1-final completion probe
4. full_fill_short_control: clean short-side full-fill control
5. noisy_multi_order_partial_cancel: multi-order scenario for live native command minimization!

Also supports `--commands-json <json>` mode for live `minimize_native_commands` invocation.
"""

from __future__ import annotations

import argparse
import importlib.metadata
import json
import platform
import runpy
from fractions import Fraction
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[2]
PROBE_PATH = ROOT / "docs/competitive/hftbacktest-probe.py"


def _load_kit():
    return SimpleNamespace(**runpy.run_path(str(PROBE_PATH)))


def _record(kind: str, ts_ns: int, key: str, **fields) -> dict:
    return {
        "kind": kind,
        "ts_ns": int(ts_ns),
        ("id" if kind == "checkpoint" else "order"): key,
        **fields,
    }


def run_hft_case(
    *,
    market_rows: list[list],
    commands: list[list],
    fee_rates: dict[str, str] | None = None,
    maker_fee: float = 0.001,
    taker_fee: float = 0.002,
) -> dict:
    import hftbacktest as hbt
    import numpy as np
    from hftbacktest.order import CANCELED, FILLED, NEW, PARTIALLY_FILLED

    kit = _load_kit()
    statuses = {
        NEW: "OPEN",
        PARTIALLY_FILLED: "PARTIAL",
        FILLED: "FILLED",
        CANCELED: "CANCELED",
    }
    flags = {
        "bid": kit.BID,
        "ask": kit.ASK,
        "sell_trade": hbt.SELL_EVENT | hbt.TRADE_EVENT,
        "buy_trade": hbt.BUY_EVENT | hbt.TRADE_EVENT,
    }
    run: dict = {
        "currency": "SYNTH",
        "basis": "linear_average_cost",
        "multiplier": "1",
        "instrument": "SYNTH-HFT",
        "records": [],
        "coverage": [],
        "checkpoints": [row[2] for row in commands if row[1] == "checkpoint"],
        "response_samples": [],
    }
    raw = run["response_samples"]
    previous: dict[str, tuple] = {}
    rows = sorted(market_rows, key=lambda r: r[1])
    events = np.array(
        [
            kit.event(kit.BOTH | flags[k], ms * kit.MS, px, qty)
            for k, ms, px, qty in rows
        ],
        dtype=hbt.event_dtype,
    )
    asset = (
        hbt.BacktestAsset()
        .data(events)
        .linear_asset(1.0)
        .constant_order_latency(kit.MS, kit.MS)
        .risk_adverse_queue_model()
        .no_partial_fill_exchange()
        .trading_value_fee_model(maker_fee, taker_fee)
        .tick_size(0.5)
        .lot_size(1.0)
        .power_prob_queue_model(2.0)
        .partial_fill_exchange()
    )
    sim = hbt.HashMapMarketDepthBacktest([asset])
    rates = fee_rates or {}

    def sample():
        now = sim.current_timestamp
        latency = sim.order_latency(0)
        for key, (side, before, old_state, total, _) in list(previous.items()):
            order = sim.orders(0).get(int(key))
            if order is None:
                continue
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
                    rate = Fraction(rates.get(key, str(maker_fee)))
                    run["records"].append(
                        _record(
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
                        _record("accept" if state == "OPEN" else "cancel_ack", now, key)
                    )
                else:
                    run["coverage"].append(
                        f"Unmapped HftBacktest response {state} at {now}"
                    )
            previous[key] = (side, leaves, state, total, total - leaves)

    try:
        assert sim.elapse(1) == 0
        for ms, kind, key, *values in commands:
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
                    fun(0, int(key), float(price), qty, hbt.GTC, hbt.LIMIT, False) == 0
                )
                run["records"].append(
                    _record("submit", end, key, side=side, qty=str(qty))
                )
            elif kind == "cancel":
                assert sim.cancel(0, int(key), False) == 0
                run["records"].append(_record("cancel_request", end, key))
            else:
                st = sim.state_values(0)
                actual = {
                    "position": str(st.position),
                    "gross_flow": str(st.balance),
                    "fees": str(st.fee),
                    "orders": {
                        ok: {"state": v[2], "executed": str(v[4])}
                        for ok, v in previous.items()
                    },
                }
                run["records"].append(_record("checkpoint", end, key, actual=actual))
    finally:
        sim.close()
    return run


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--case-json", help="Optional single-case JSON for live minimization"
    )
    args = parser.parse_args(argv)

    ver = importlib.metadata.version("hftbacktest")
    if ver != "2.4.4":
        raise SystemExit(f"Expected hftbacktest 2.4.4, got {ver}")

    if args.case_json:
        spec = json.loads(args.case_json)
        print(json.dumps(run_hft_case(**spec), sort_keys=True))
        return 0

    base_book = [
        ["bid", 1000, 100.0, 10.0],
        ["ask", 1000, 100.5, 10.0],
        ["bid", 10000, 100.0, 10.0],
    ]

    runs = {
        "buy_partial_cancel_repro": run_hft_case(
            market_rows=base_book + [["sell_trade", 3000, 100.0, 15.0]],
            commands=[
                [2000, "buy", "1", 20, 100.0],
                [4000, "cancel", "1"],
                [6000, "checkpoint", "final"],
            ],
            fee_rates={"1": "0.001"},
        ),
        "sell_short_partial_cancel": run_hft_case(
            market_rows=base_book + [["buy_trade", 3000, 100.5, 15.0]],
            commands=[
                [2000, "sell", "1", 20, 100.5],
                [4000, "cancel", "1"],
                [6000, "checkpoint", "final"],
            ],
            fee_rates={"1": "0.001"},
        ),
        "multi_partial_then_full_fill": run_hft_case(
            market_rows=base_book
            + [
                ["sell_trade", 3000, 100.0, 15.0],  # 5 filled (leaves 15)
                ["sell_trade", 4000, 100.0, 5.0],  # 5 filled (leaves 10)
                ["ask", 5000, 100.0, 10.0],  # crossing ask fills remaining 10
            ],
            commands=[
                [2000, "buy", "1", 20, 100.0],
                [3500, "checkpoint", "after_partial_1"],
                [4500, "checkpoint", "after_partial_2"],
                [6000, "checkpoint", "after_full"],
            ],
            fee_rates={"1": "0.001"},
        ),
        "full_fill_short_control": run_hft_case(
            market_rows=base_book + [["buy_trade", 3000, 100.5, 15.0]],
            commands=[
                [2000, "sell", "1", 5, 100.5],
                [6000, "checkpoint", "final"],
            ],
            fee_rates={"1": "0.001"},
        ),
        "maker_rebate_full_fill_control": run_hft_case(
            market_rows=base_book + [["sell_trade", 3000, 100.0, 15.0]],
            commands=[
                [2000, "buy", "1", 5, 100.0],
                [6000, "checkpoint", "final"],
            ],
            fee_rates={"1": "-0.0005"},
            maker_fee=-0.0005,
        ),
    }

    print(
        json.dumps(
            {
                "schema_version": 1,
                "engine": "hftbacktest",
                "version": ver,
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
