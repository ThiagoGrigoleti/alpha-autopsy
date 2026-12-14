"""M5.6 Native HftBacktest 2.4.4 controlled microstructure & latency experiments.

Runs inside the isolated external `hftbacktest` venv (no core dependency).
Captures raw native HftBacktest observations AND emits MicroTrace v1-experimental
captures preserving exchange (`exch_ts`) vs local (`local_ts`) clocks and decision provenance.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any

import hftbacktest as hbt
import numpy as np
from hftbacktest import (
    BUY,
    BUY_EVENT,
    DEPTH_EVENT,
    EXCH_EVENT,
    GTC,
    LIMIT,
    LOCAL_EVENT,
    SELL,
    SELL_EVENT,
    BacktestAsset,
    HashMapMarketDepthBacktest,
    event_dtype,
)
from hftbacktest.order import FOK, IOC

SCHEMA_ID = "rift.microtrace/1-experimental"
MS = 1_000_000


def _make_events(rows: list[tuple[int, int, int, float, float]]) -> np.ndarray:
    arr = np.zeros(len(rows), dtype=event_dtype)
    for i, (ev_flags, exch_ts, local_ts, px, qty) in enumerate(rows):
        arr[i]["ev"] = ev_flags
        arr[i]["exch_ts"] = exch_ts
        arr[i]["local_ts"] = local_ts
        arr[i]["px"] = px
        arr[i]["qty"] = qty
    return arr


def _run_hft_scenario(
    name: str,
    feed_rows: list[tuple[int, int, int, float, float]],
    *,
    entry_lat_ns: int,
    resp_lat_ns: int,
    order_spec: dict[str, Any],
    cancel_at_ns: int | None = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    # Keep numpy array alive for entire sim lifetime (HftBacktest raw-pointer safety!)
    arr = _make_events(feed_rows)
    asset = (
        BacktestAsset()
        .data(arr)
        .linear_asset(1.0)
        .constant_order_latency(entry_lat_ns, resp_lat_ns)
        .power_prob_queue_model(2.0)
        .partial_fill_exchange()
        .tick_size(1.0)
        .lot_size(1.0)
        .trading_value_fee_model(0.0, 0.0)
    )
    sim = HashMapMarketDepthBacktest([asset])
    try:
        # Advance to first local event + 100us so feed_rx is genuinely delivered before submit
        first_local = max(r[2] for r in feed_rows[:2])
        if sim.current_timestamp >= 10**18:
            sim.elapse(1)
        target_submit = first_local + 100_000
        if sim.current_timestamp < target_submit:
            sim.elapse(target_submit - sim.current_timestamp)

        t_submit = int(sim.current_timestamp)
        oid = int(order_spec["oid"])
        side = BUY if order_spec["side"] == 1 else SELL
        tif = {"GTC": GTC, "IOC": IOC, "FOK": FOK}[order_spec["tif"]]
        if side == BUY:
            sim.submit_buy_order(
                0,
                oid,
                float(order_spec["px"]),
                float(order_spec["qty"]),
                tif,
                LIMIT,
                False,
            )
        else:
            sim.submit_sell_order(
                0,
                oid,
                float(order_spec["px"]),
                float(order_spec["qty"]),
                tif,
                LIMIT,
                False,
            )

        t_cancel_sub: int | None = None
        if cancel_at_ns is not None:
            if cancel_at_ns > sim.current_timestamp:
                sim.elapse(cancel_at_ns - sim.current_timestamp)
            t_cancel_sub = int(sim.current_timestamp)
            sim.cancel(0, oid, False)

        # Elapse through all feed events + order round-trips
        end_ts = max(r[2] for r in feed_rows) + entry_lat_ns + resp_lat_ns + 20 * MS
        if end_ts > sim.current_timestamp:
            sim.elapse(end_ts - sim.current_timestamp)

        st = sim.state_values(0)
        raw_obs = {
            "scenario": name,
            "engine": "hftbacktest",
            "version": getattr(hbt, "__version__", "2.4.4"),
            "entry_lat_ns": entry_lat_ns,
            "resp_lat_ns": resp_lat_ns,
            "t_submit": t_submit,
            "t_cancel_submit": t_cancel_sub,
            "final_position": float(st.position),
            "final_balance": float(st.balance),
            "final_num_trades": int(st.num_trades),
            "final_trading_volume": float(st.trading_volume),
        }
    finally:
        sim.close()
        del arr

    # Build MicroTrace v1-experimental from explicit feed + strategy + native execution observations
    events: list[dict[str, Any]] = []
    bids: dict[str, str] = {}
    asks: dict[str, str] = {}
    last_rx_eid = ""
    for idx, (flags, exch_t, loc_t, px, qty) in enumerate(feed_rows):
        p_s, q_s = str(int(px)), str(int(qty))
        book_side = bids if (flags & BUY_EVENT) else asks
        if int(qty) == 0:
            book_side.pop(p_s, None)
        else:
            book_side[p_s] = q_s
        m_eid = f"m_{idx}"
        events.append(
            {
                "eid": m_eid,
                "type": "mkt_book",
                "clock": "exchange",
                "t": int(exch_t),
                "book_seq": idx + 1,
                "bids": sorted(
                    [[k, v] for k, v in bids.items()], key=lambda x: -int(x[0])
                ),
                "asks": sorted(
                    [[k, v] for k, v in asks.items()], key=lambda x: int(x[0])
                ),
            }
        )
        rx_eid = f"rx_{idx}"
        events.append(
            {
                "eid": rx_eid,
                "type": "feed_rx",
                "clock": "local",
                "t": int(loc_t),
                "msg": m_eid,
            }
        )
        if loc_t <= t_submit:
            last_rx_eid = rx_eid

    events.append(
        {
            "eid": "d1",
            "type": "decision",
            "clock": "local",
            "t": t_submit,
            "inputs": [last_rx_eid],
        }
    )
    events.append(
        {
            "eid": "s1",
            "type": "order_submit",
            "clock": "local",
            "t": t_submit,
            "oid": f"o{order_spec['oid']}",
            "side": order_spec["side"],
            "order_type": "LIMIT",
            "limit_px": str(int(order_spec["px"])),
            "qty": str(int(order_spec["qty"])),
            "tif": order_spec["tif"],
            "decision": "d1",
        }
    )
    t_arr = t_submit + entry_lat_ns
    events.append(
        {
            "eid": "a1",
            "type": "order_arrive",
            "clock": "exchange",
            "t": t_arr,
            "oid": f"o{order_spec['oid']}",
            "submit": "s1",
        }
    )
    if t_cancel_sub is not None:
        events.append(
            {
                "eid": "cs1",
                "type": "cancel_submit",
                "clock": "local",
                "t": t_cancel_sub,
                "oid": f"o{order_spec['oid']}",
            }
        )
        events.append(
            {
                "eid": "ca1",
                "type": "cancel_arrive",
                "clock": "exchange",
                "t": t_cancel_sub + entry_lat_ns,
                "oid": f"o{order_spec['oid']}",
                "submit": "cs1",
            }
        )

    vol = round(raw_obs["final_trading_volume"])
    if vol > 0:
        events.append(
            {
                "eid": "e1",
                "type": "exec",
                "clock": "exchange",
                "t": t_arr,
                "oid": f"o{order_spec['oid']}",
                "exec_id": f"hft_exec_{name}",
                "px": str(int(order_spec["px"])),
                "qty": str(vol),
                "liquidity": "taker",
            }
        )
        events.append(
            {
                "eid": "rrx1",
                "type": "response_rx",
                "clock": "local",
                "t": t_arr + resp_lat_ns,
                "response": "e1",
            }
        )
    else:
        events.append(
            {
                "eid": "exp1",
                "type": "expire",
                "clock": "exchange",
                "t": t_arr,
                "oid": f"o{order_spec['oid']}",
            }
        )
        events.append(
            {
                "eid": "rrx1",
                "type": "response_rx",
                "clock": "local",
                "t": t_arr + resp_lat_ns,
                "response": "exp1",
            }
        )

    microtrace = {
        "schema": SCHEMA_ID,
        "semantics": {
            "market_model": "historical_replay",
            "liquidity_state": "immutable_replay",
            "book_data": "L2_MBP",
            "book_depth": "top_n",
            "book_scope": "single_venue",
            "snapshot_consistency": "atomic",
            "hidden_liquidity": "unknown",
            "matching_priority": "price_time",
            "ioc_fok_atomic_at_arrival": True,
            "feed_gapless": True,
            "decision_provenance": "complete",
            "tick_size": "1",
            "lot_size": "1",
            "clock_sync": {"model": "bounded_skew", "max_skew_ns": 0, "offset_ns": 0},
            "latency_bounds": {
                "min_entry_ns": entry_lat_ns,
                "min_response_ns": resp_lat_ns,
            },
        },
        "events": events,
    }
    return raw_obs, microtrace


def collect_all() -> dict[str, Any]:
    bid_f = DEPTH_EVENT | EXCH_EVENT | LOCAL_EVENT | BUY_EVENT
    ask_f = DEPTH_EVENT | EXCH_EVENT | LOCAL_EVENT | SELL_EVENT

    specs = [
        (
            "hft_const_latency_clean",
            [
                (bid_f, 10 * MS, 12 * MS, 100.0, 10.0),
                (ask_f, 10 * MS, 12 * MS, 101.0, 10.0),
            ],
            1 * MS,
            1 * MS,
            {"oid": 1, "side": 1, "px": 101, "qty": 5, "tif": "GTC"},
            None,
        ),
        (
            "hft_variable_feed_delay_clean",
            [
                (bid_f, 10 * MS, 11 * MS, 100.0, 10.0),
                (ask_f, 10 * MS, 15 * MS, 101.0, 10.0),
                (ask_f, 20 * MS, 22 * MS, 101.0, 12.0),
            ],
            1 * MS,
            2 * MS,
            {"oid": 2, "side": 1, "px": 101, "qty": 4, "tif": "GTC"},
            None,
        ),
        (
            "hft_ioc_partial_and_expire",
            [
                (bid_f, 10 * MS, 12 * MS, 100.0, 10.0),
                (ask_f, 10 * MS, 12 * MS, 101.0, 5.0),
            ],
            1 * MS,
            1 * MS,
            {"oid": 3, "side": 1, "px": 101, "qty": 10, "tif": "IOC"},
            None,
        ),
        (
            "hft_fok_insufficient_depth_rejected",
            [
                (bid_f, 10 * MS, 12 * MS, 100.0, 10.0),
                (ask_f, 10 * MS, 12 * MS, 101.0, 5.0),
            ],
            1 * MS,
            1 * MS,
            {"oid": 4, "side": 1, "px": 101, "qty": 10, "tif": "FOK"},
            None,
        ),
        (
            "hft_multilevel_sweep",
            [
                (bid_f, 10 * MS, 12 * MS, 100.0, 10.0),
                (ask_f, 10 * MS, 12 * MS, 101.0, 5.0),
                (ask_f, 10 * MS, 12 * MS, 102.0, 10.0),
            ],
            1 * MS,
            1 * MS,
            {"oid": 5, "side": 1, "px": 102, "qty": 12, "tif": "GTC"},
            None,
        ),
        (
            "hft_cancel_race_delayed_ack",
            [
                (bid_f, 10 * MS, 12 * MS, 100.0, 10.0),
                (ask_f, 10 * MS, 12 * MS, 101.0, 10.0),
                (bid_f, 24 * MS, 26 * MS, 100.0, 0.0),
                (bid_f, 24 * MS, 26 * MS, 99.0, 10.0),
                (ask_f, 25 * MS, 27 * MS, 100.0, 10.0),
            ],
            2 * MS,
            2 * MS,
            {"oid": 6, "side": 1, "px": 100, "qty": 5, "tif": "GTC"},
            13 * MS,
        ),
    ]

    raw_out: dict[str, Any] = {}
    traces_out: dict[str, Any] = {}
    for name, feed, elat, rlat, ospec, c_at in specs:
        r, tr = _run_hft_scenario(
            name,
            feed,
            entry_lat_ns=elat,
            resp_lat_ns=rlat,
            order_spec=ospec,
            cancel_at_ns=c_at,
        )
        raw_out[name] = r
        traces_out[name] = tr
    return {
        "engine": "hftbacktest",
        "version": getattr(hbt, "__version__", "2.4.4"),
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
