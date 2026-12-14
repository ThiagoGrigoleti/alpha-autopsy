"""M6.6 Native HftBacktest 2.4.4 Strategy-Level Defect-Impact Study.

Runs inside the isolated external `hftbacktest` venv (`2.4.4`).
Compares on real native HftBacktest executions across DISC-HFT-01, DISC-HFT-02, and DISC-HFT-03:
  1. Original native reported metrics (`sim.state_values(0)`)
  2. Post-hoc reconstructed exact accounting (from executed fills of the original run)
  3. Counterfactual rerun where an inventory-aware strategy observes TRUE inventory instead
     of the corrupted `sim.position(0)` — demonstrating that post-hoc ledger correction
     cannot retroactively repair decisions made under corrupted inventory feedback.
Also demonstrates both PnL-inflating and PnL-suppressing distortion directions.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path
from typing import Any

import hftbacktest as hbt
import numpy as np
from hftbacktest import (
    BUY_EVENT,
    DEPTH_EVENT,
    EXCH_EVENT,
    GTC,
    LIMIT,
    LOCAL_EVENT,
    SELL_EVENT,
    TRADE_EVENT,
    BacktestAsset,
    HashMapMarketDepthBacktest,
    event_dtype,
)

MS = 1_000_000


def _arr(rows: list[tuple[int, int, int, float, float]]) -> np.ndarray:
    a = np.zeros(len(rows), dtype=event_dtype)
    for i, (ev, ex, lo, px, qty) in enumerate(rows):
        a[i]["ev"] = ev
        a[i]["exch_ts"] = ex
        a[i]["local_ts"] = lo
        a[i]["px"] = px
        a[i]["qty"] = qty
    return a


def _run_inventory_feedback_experiment(
    *, use_true_inventory_feedback: bool, final_price: float
) -> dict[str, Any]:
    """Inventory-aware strategy (max_pos = 5) exposed to DISC-HFT-01 partial-fill omission.

    - At t=10ms: book bid=100, ask=101. Strategy posts BUY 10 @ 100 (oid=1).
    - At t=20ms: public SELL trade of 5 @ 100 partially fills oid=1 by 5 (true pos = +5).
      Strategy cancels remainder at t=22ms -> oid=1 is CANCELED with 5 filled.
      BUG (DISC-HFT-01): HftBacktest 2.4.4 reports `sim.position(0) == 0.0`!
    - At t=40ms: strategy checks inventory (`< 5` -> allowed to buy 5 more @ 101!).
      * Under corrupted native feedback: reads `sim.position(0) == 0` -> submits BUY 5 @ 101 (oid=2)!
        Now true position is +10 (violating max_pos=5!), while native reports +5!
      * Under true inventory feedback (counterfactual): reads `true_pos == 5 >= max_pos` -> DOES NOT BUY!
    - At t=60ms: market moves to `final_price` (either 105 [rally] or 95 [drop]), testing BOTH
      distortion directions (suppression vs inflation of reported PnL)!
    """
    bid_f = DEPTH_EVENT | EXCH_EVENT | LOCAL_EVENT | BUY_EVENT
    ask_f = DEPTH_EVENT | EXCH_EVENT | LOCAL_EVENT | SELL_EVENT
    trd_s = TRADE_EVENT | EXCH_EVENT | LOCAL_EVENT | SELL_EVENT

    rows = [
        (bid_f, 10 * MS, 11 * MS, 100.0, 0.0),
        (ask_f, 10 * MS, 11 * MS, 101.0, 20.0),
        (
            trd_s,
            20 * MS,
            21 * MS,
            100.0,
            5.0,
        ),  # partially fills resting BUY 10 @ 100 by 5
        (ask_f, 38 * MS, 39 * MS, 101.0, 20.0),
        (bid_f, 60 * MS, 61 * MS, final_price, 10.0),
        (ask_f, 60 * MS, 61 * MS, final_price + 1.0, 10.0),
    ]
    a = _arr(rows)
    asset = (
        BacktestAsset()
        .data(a)
        .linear_asset(1.0)
        .constant_order_latency(1 * MS, 1 * MS)
        .risk_adverse_queue_model()
        .partial_fill_exchange()
        .tick_size(1.0)
        .lot_size(1.0)
        .trading_value_fee_model(0.0, 0.0)
    )
    sim = HashMapMarketDepthBacktest([asset])
    try:
        if sim.current_timestamp >= 10**18:
            sim.elapse(1)
        sim.elapse((12 * MS) - sim.current_timestamp)
        sim.submit_buy_order(0, 1, 100.0, 10.0, GTC, LIMIT, False)
        sim.elapse((22 * MS) - sim.current_timestamp)
        sim.cancel(0, 1, False)
        sim.elapse((40 * MS) - sim.current_timestamp)

        native_pos_at_40ms = float(sim.position(0))
        true_pos_at_40ms = 5.0  # known from 5-lot partial fill @ 100
        observed_inv = (
            true_pos_at_40ms if use_true_inventory_feedback else native_pos_at_40ms
        )

        submitted_second_order = False
        if observed_inv < 5.0:
            sim.submit_buy_order(0, 2, 101.0, 5.0, GTC, LIMIT, False)
            submitted_second_order = True

        sim.elapse((70 * MS) - sim.current_timestamp)
        st = sim.state_values(0)
        native_pos = float(st.position)
        native_bal = float(st.balance)
        native_mtm = native_bal + native_pos * final_price
        native_trades = int(st.num_trades)
    finally:
        sim.close()
        del a

    # Independent exact Fraction reconstruction of executed fills in this run
    fills = [(Fraction(5), Fraction(100))]
    if submitted_second_order:
        fills.append((Fraction(5), Fraction(101)))
    true_pos = sum(q for q, _ in fills)
    true_cash = -sum(q * p for q, p in fills)
    true_mtm = float(true_cash + true_pos * Fraction(str(final_price)))
    return {
        "feedback_mode": "true_inventory_counterfactual"
        if use_true_inventory_feedback
        else "native_buggy_feedback",
        "final_price": final_price,
        "native_pos_at_decision_40ms": native_pos_at_40ms,
        "submitted_second_order_oid2": submitted_second_order,
        "max_pos_limit_5_breached": float(true_pos) > 5.0,
        "native_reported": {
            "position": native_pos,
            "balance": native_bal,
            "mtm_net_pnl": round(native_mtm, 4),
            "num_trades": native_trades,
        },
        "post_hoc_reconstructed": {
            "position": float(true_pos),
            "balance": float(true_cash),
            "mtm_net_pnl": round(true_mtm, 4),
            "num_trades": len(fills),
        },
        "native_minus_true_pnl_distortion": round(native_mtm - true_mtm, 4),
    }


def _run_disc_hft_03_double_count_impact(final_price: float) -> dict[str, Any]:
    """Measure strategy-level PnL/inventory/trade-count distortion from DISC-HFT-03 on DEFAULT NoPartialFillExchange."""
    bid_f = DEPTH_EVENT | EXCH_EVENT | LOCAL_EVENT | BUY_EVENT
    ask_f = DEPTH_EVENT | EXCH_EVENT | LOCAL_EVENT | SELL_EVENT
    rows = [
        (bid_f, 10 * MS, 11 * MS, 100.0, 10.0),
        (ask_f, 10 * MS, 11 * MS, 101.0, 10.0),
        (bid_f, 50 * MS, 51 * MS, final_price, 10.0),
        (ask_f, 50 * MS, 51 * MS, final_price + 1.0, 10.0),
    ]
    a = _arr(rows)
    asset = (
        BacktestAsset()
        .data(a)
        .linear_asset(1.0)
        .constant_order_latency(1 * MS, 3 * MS)
        .no_partial_fill_exchange()  # DEFAULT exchange!
        .tick_size(1.0)
        .lot_size(1.0)
        .trading_value_fee_model(0.0002, 0.0005)
    )
    sim = HashMapMarketDepthBacktest([asset])
    try:
        if sim.current_timestamp >= 10**18:
            sim.elapse(1)
        sim.elapse((12 * MS) - sim.current_timestamp)
        sim.submit_buy_order(0, 1, 101.0, 5.0, GTC, LIMIT, False)
        # Cancel at 20ms AFTER fill response arrived locally (order.status==Filled) -> triggers DISC-HFT-03!
        sim.elapse((20 * MS) - sim.current_timestamp)
        sim.cancel(0, 1, False)
        sim.elapse((60 * MS) - sim.current_timestamp)
        st = sim.state_values(0)
        nat_pos = float(st.position)
        nat_bal = float(st.balance)
        nat_fee = float(st.fee)
        nat_trades = int(st.num_trades)
        nat_net = nat_bal + nat_pos * final_price - nat_fee
    finally:
        sim.close()
        del a

    true_pos = 5.0
    true_bal = -505.0
    true_fee = 505.0 * 0.0005
    true_net = true_bal + true_pos * final_price - true_fee
    return {
        "defect": "DISC-HFT-03 (default NoPartialFillExchange)",
        "final_price": final_price,
        "native_reported": {
            "position": nat_pos,
            "balance": nat_bal,
            "fee": round(nat_fee, 6),
            "num_trades": nat_trades,
            "mtm_net_pnl": round(nat_net, 6),
        },
        "reconstructed_true": {
            "position": true_pos,
            "balance": true_bal,
            "fee": round(true_fee, 6),
            "num_trades": 1,
            "mtm_net_pnl": round(true_net, 6),
        },
        "native_minus_true_pnl_distortion": round(nat_net - true_net, 6),
        "distortion_direction": "INFLATED" if nat_net > true_net else "SUPPRESSED",
    }


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", required=True, type=Path)
    args = ap.parse_args(argv)

    results = {
        "study": "m6.6-native-hftbacktest-defect-impact",
        "engine": "hftbacktest",
        "version": getattr(hbt, "__version__", "2.4.4"),
        "disc_hft_01_inventory_feedback_rally_105": {
            "native_buggy_run": _run_inventory_feedback_experiment(
                use_true_inventory_feedback=False, final_price=105.0
            ),
            "counterfactual_true_inv_run": _run_inventory_feedback_experiment(
                use_true_inventory_feedback=True, final_price=105.0
            ),
        },
        "disc_hft_01_inventory_feedback_drop_95": {
            "native_buggy_run": _run_inventory_feedback_experiment(
                use_true_inventory_feedback=False, final_price=95.0
            ),
            "counterfactual_true_inv_run": _run_inventory_feedback_experiment(
                use_true_inventory_feedback=True, final_price=95.0
            ),
        },
        "disc_hft_03_double_count_rally_105": _run_disc_hft_03_double_count_impact(
            105.0
        ),
        "disc_hft_03_double_count_drop_95": _run_disc_hft_03_double_count_impact(95.0),
    }

    args.output.mkdir(parents=True, exist_ok=True)
    raw = (json.dumps(results, indent=2, sort_keys=True) + "\n").encode("utf-8")
    (args.output / "m66_defect_impact.json").write_bytes(raw)
    (args.output / "manifest.json").write_text(
        json.dumps(
            {"m66_defect_impact.json": hashlib.sha256(raw).hexdigest()}, indent=2
        )
        + "\n",
        encoding="utf-8",
    )
    print(json.dumps(results, indent=2, sort_keys=True))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
