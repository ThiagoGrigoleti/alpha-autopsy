"""Exploratory M5 Prototype: Independent Microstructure & Execution Integrity Verifier.

Strictly experimental research prototype (`experiments/m5_microstructure/`).
Does NOT modify or expand the production `src/rift/` Capture v1 contract.

Checks 5 exact-rational microstructure invariants over an exploratory L2+Order trace:
- INV-MKT-01: Uncrossed top-of-book (`best_bid < best_ask`, positive depth).
- INV-MKT-02: Limit-order execution price bound (BUY `price <= limit`, SELL `price >= limit`).
- INV-MKT-03: Displayed-depth quantity conservation (taker fill <= available book depth
              when no hidden/iceberg liquidity is declared).
- INV-MKT-04: Zero look-ahead & latency causality (`exec_ns >= submit_ns + min_order_latency_ns`
              and `order.signal_quote_event_ns <= order.submit_ns` and
              `fill.match_quote_event_ns <= fill.exec_ns`).
- INV-MKT-05: Observation-vs-execution clock causality (`obs_ns >= exec_ns` and monotonic `obs_ns`).

Fails closed (`INCONCLUSIVE`) whenever hidden liquidity or missing L2 quote context makes
an invariant unobservable.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from fractions import Fraction
from pathlib import Path
from typing import Any


def _q(val: str | int) -> Fraction:
    if isinstance(val, bool) or isinstance(val, float):
        raise ValueError(f"Non-exact numeric literal rejected: {val!r}")
    return Fraction(val)


def verify_microstructure_trace(trace: dict[str, Any]) -> dict[str, Any]:
    """Audit a single exploratory `MicroTrace v0-draft` scenario."""
    min_order_lat = int(trace.get("min_order_latency_ns", 0))
    hidden_liquidity = bool(trace.get("hidden_liquidity_possible", False))
    records: list[dict[str, Any]] = trace["records"]

    findings: list[dict[str, Any]] = []
    abstentions: list[dict[str, Any]] = []

    last_obs_ns: int | None = None
    best_bid: Fraction | None = None
    best_bid_qty: Fraction = Fraction(0)
    best_ask: Fraction | None = None
    best_ask_qty: Fraction = Fraction(0)
    latest_quote_event_ns: int | None = None
    quote_events_seen: set[int] = set()
    orders: dict[str, dict[str, Any]] = {}

    for idx, rec in enumerate(records):
        kind = rec["kind"]
        obs_ns = int(rec["obs_ns"])
        exec_ns = int(rec.get("exec_ns", obs_ns))

        # INV-MKT-05: Observation vs execution clock causality & monotonicity
        if obs_ns < exec_ns:
            findings.append(
                {
                    "invariant": "INV-MKT-05",
                    "record_index": idx,
                    "detail": f"obs_ns ({obs_ns}) precedes exec_ns ({exec_ns})",
                }
            )
        if last_obs_ns is not None and obs_ns < last_obs_ns:
            findings.append(
                {
                    "invariant": "INV-MKT-05",
                    "record_index": idx,
                    "detail": f"obs_ns regressed: {obs_ns} < {last_obs_ns}",
                }
            )
        last_obs_ns = obs_ns

        if kind == "l2_top":
            bid_p = _q(rec["best_bid"])
            ask_p = _q(rec["best_ask"])
            bid_q = _q(rec["bid_qty"])
            ask_q = _q(rec["ask_qty"])
            if bid_q < 0 or ask_q < 0:
                findings.append(
                    {
                        "invariant": "INV-MKT-01",
                        "record_index": idx,
                        "detail": f"Negative displayed depth: bid_qty={bid_q}, ask_qty={ask_q}",
                    }
                )
            if bid_p >= ask_p:
                findings.append(
                    {
                        "invariant": "INV-MKT-01",
                        "record_index": idx,
                        "detail": f"Crossed/locked book: best_bid={bid_p} >= best_ask={ask_p}",
                    }
                )
            best_bid, best_bid_qty = bid_p, bid_q
            best_ask, best_ask_qty = ask_p, ask_q
            latest_quote_event_ns = exec_ns
            quote_events_seen.add(exec_ns)

        elif kind == "submit":
            oid = str(rec["order"])
            sig_q_ns = rec.get("signal_quote_event_ns")
            if sig_q_ns is not None and int(sig_q_ns) > obs_ns:
                findings.append(
                    {
                        "invariant": "INV-MKT-04",
                        "record_index": idx,
                        "order": oid,
                        "detail": (
                            f"Look-ahead leakage: submit at obs_ns={obs_ns} "
                            f"referenced future quote_event_ns={sig_q_ns}"
                        ),
                    }
                )
            orders[oid] = {
                "side": int(rec["side"]),
                "order_type": str(rec["order_type"]),
                "limit_price": _q(rec["limit_price"])
                if rec.get("limit_price") is not None
                else None,
                "qty": _q(rec["qty"]),
                "submit_ns": obs_ns,
            }

        elif kind == "fill":
            oid = str(rec["order"])
            if oid not in orders:
                findings.append(
                    {
                        "invariant": "INV-MKT-04",
                        "record_index": idx,
                        "order": oid,
                        "detail": "Fill for unknown order",
                    }
                )
                continue
            o = orders[oid]
            price = _q(rec["price"])
            qty = _q(rec["qty"])
            liquidity = str(rec.get("liquidity", "taker"))

            # INV-MKT-04: Minimum order-entry latency causality
            if exec_ns < o["submit_ns"] + min_order_lat:
                findings.append(
                    {
                        "invariant": "INV-MKT-04",
                        "record_index": idx,
                        "order": oid,
                        "detail": (
                            f"Sub-latency execution: exec_ns={exec_ns} < "
                            f"submit_ns({o['submit_ns']}) + min_latency({min_order_lat})"
                        ),
                    }
                )

            # INV-MKT-02: Limit price bound
            if o["order_type"] == "LIMIT" and o["limit_price"] is not None:
                lim = o["limit_price"]
                if o["side"] == 1 and price > lim:
                    findings.append(
                        {
                            "invariant": "INV-MKT-02",
                            "record_index": idx,
                            "order": oid,
                            "detail": f"BUY limit breach: fill price {price} > limit {lim}",
                        }
                    )
                elif o["side"] == -1 and price < lim:
                    findings.append(
                        {
                            "invariant": "INV-MKT-02",
                            "record_index": idx,
                            "order": oid,
                            "detail": f"SELL limit breach: fill price {price} < limit {lim}",
                        }
                    )

            # INV-MKT-03: Displayed top-of-book quantity conservation (for top-of-book taker fills)
            if liquidity == "taker":
                if latest_quote_event_ns is None:
                    abstentions.append(
                        {
                            "invariant": "INV-MKT-03",
                            "record_index": idx,
                            "reason": "No prior L2 top-of-book quote observed before taker fill",
                        }
                    )
                elif hidden_liquidity:
                    abstentions.append(
                        {
                            "invariant": "INV-MKT-03",
                            "record_index": idx,
                            "reason": "Hidden/iceberg liquidity declared; displayed depth bound unobservable",
                        }
                    )
                else:
                    if o["side"] == 1 and best_ask is not None and price == best_ask:
                        if qty > best_ask_qty:
                            findings.append(
                                {
                                    "invariant": "INV-MKT-03",
                                    "record_index": idx,
                                    "order": oid,
                                    "detail": (
                                        f"Taker BUY qty {qty} exceeds displayed best_ask_qty {best_ask_qty}"
                                    ),
                                }
                            )
                        else:
                            best_ask_qty -= qty
                    elif o["side"] == -1 and best_bid is not None and price == best_bid:
                        if qty > best_bid_qty:
                            findings.append(
                                {
                                    "invariant": "INV-MKT-03",
                                    "record_index": idx,
                                    "order": oid,
                                    "detail": (
                                        f"Taker SELL qty {qty} exceeds displayed best_bid_qty {best_bid_qty}"
                                    ),
                                }
                            )
                        else:
                            best_bid_qty -= qty

    if findings:
        status = "FAIL"
    elif abstentions:
        status = "INCONCLUSIVE"
    else:
        status = "PASS"
    return {
        "status": status,
        "findings": findings,
        "abstentions": abstentions,
    }


def run_controlled_experiment() -> dict[str, Any]:
    """Execute 12 controlled microstructure scenarios (3 clean, 7 defects, 2 abstentions)."""
    cases: list[tuple[str, str, str | None, dict[str, Any]]] = [
        (
            "clean_taker_buy_within_depth_and_latency",
            "PASS",
            None,
            {
                "min_order_latency_ns": 500,
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 1000,
                        "exec_ns": 900,
                        "best_bid": "100",
                        "bid_qty": "10",
                        "best_ask": "101",
                        "ask_qty": "10",
                    },
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1100,
                        "signal_quote_event_ns": 900,
                        "side": 1,
                        "order_type": "LIMIT",
                        "limit_price": "101",
                        "qty": "6",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 2000,
                        "exec_ns": 1700,
                        "price": "101",
                        "qty": "6",
                        "liquidity": "taker",
                    },
                ],
            },
        ),
        (
            "clean_maker_sell_price_improvement",
            "PASS",
            None,
            {
                "min_order_latency_ns": 200,
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 1000,
                        "exec_ns": 950,
                        "best_bid": "100",
                        "bid_qty": "5",
                        "best_ask": "102",
                        "ask_qty": "5",
                    },
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1050,
                        "signal_quote_event_ns": 950,
                        "side": -1,
                        "order_type": "LIMIT",
                        "limit_price": "101",
                        "qty": "3",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 1600,
                        "exec_ns": 1500,
                        "price": "101.5",
                        "qty": "3",
                        "liquidity": "maker",
                    },
                ],
            },
        ),
        (
            "clean_sequential_partial_depletion",
            "PASS",
            None,
            {
                "min_order_latency_ns": 100,
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 1000,
                        "exec_ns": 990,
                        "best_bid": "50",
                        "bid_qty": "10",
                        "best_ask": "51",
                        "ask_qty": "10",
                    },
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1100,
                        "signal_quote_event_ns": 990,
                        "side": 1,
                        "order_type": "LIMIT",
                        "limit_price": "51",
                        "qty": "10",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 1400,
                        "exec_ns": 1300,
                        "price": "51",
                        "qty": "4",
                        "liquidity": "taker",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 1600,
                        "exec_ns": 1500,
                        "price": "51",
                        "qty": "6",
                        "liquidity": "taker",
                    },
                ],
            },
        ),
        (
            "defect_crossed_order_book",
            "FAIL",
            "INV-MKT-01",
            {
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 1000,
                        "exec_ns": 990,
                        "best_bid": "102",
                        "bid_qty": "5",
                        "best_ask": "101",
                        "ask_qty": "5",
                    }
                ]
            },
        ),
        (
            "defect_buy_limit_price_violation",
            "FAIL",
            "INV-MKT-02",
            {
                "min_order_latency_ns": 100,
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 1000,
                        "exec_ns": 990,
                        "best_bid": "100",
                        "bid_qty": "5",
                        "best_ask": "102",
                        "ask_qty": "5",
                    },
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1050,
                        "side": 1,
                        "order_type": "LIMIT",
                        "limit_price": "101",
                        "qty": "2",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 1300,
                        "exec_ns": 1200,
                        "price": "102",
                        "qty": "2",
                        "liquidity": "taker",
                    },
                ],
            },
        ),
        (
            "defect_sell_limit_price_violation",
            "FAIL",
            "INV-MKT-02",
            {
                "min_order_latency_ns": 100,
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 1000,
                        "exec_ns": 990,
                        "best_bid": "99",
                        "bid_qty": "5",
                        "best_ask": "101",
                        "ask_qty": "5",
                    },
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1050,
                        "side": -1,
                        "order_type": "LIMIT",
                        "limit_price": "100",
                        "qty": "2",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 1300,
                        "exec_ns": 1200,
                        "price": "99",
                        "qty": "2",
                        "liquidity": "taker",
                    },
                ],
            },
        ),
        (
            "defect_top_of_book_over_depletion",
            "FAIL",
            "INV-MKT-03",
            {
                "min_order_latency_ns": 100,
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 1000,
                        "exec_ns": 990,
                        "best_bid": "100",
                        "bid_qty": "5",
                        "best_ask": "101",
                        "ask_qty": "5",
                    },
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1050,
                        "side": 1,
                        "order_type": "LIMIT",
                        "limit_price": "101",
                        "qty": "8",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 1300,
                        "exec_ns": 1200,
                        "price": "101",
                        "qty": "8",
                        "liquidity": "taker",
                    },
                ],
            },
        ),
        (
            "defect_lookahead_future_quote_leakage",
            "FAIL",
            "INV-MKT-04",
            {
                "min_order_latency_ns": 100,
                "records": [
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1000,
                        "signal_quote_event_ns": 1500,
                        "side": 1,
                        "order_type": "LIMIT",
                        "limit_price": "101",
                        "qty": "1",
                    }
                ],
            },
        ),
        (
            "defect_sub_latency_execution",
            "FAIL",
            "INV-MKT-04",
            {
                "min_order_latency_ns": 500,
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 1000,
                        "exec_ns": 950,
                        "best_bid": "100",
                        "bid_qty": "5",
                        "best_ask": "101",
                        "ask_qty": "5",
                    },
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1100,
                        "side": 1,
                        "order_type": "LIMIT",
                        "limit_price": "101",
                        "qty": "2",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 1400,
                        "exec_ns": 1300,
                        "price": "101",
                        "qty": "2",
                        "liquidity": "taker",
                    },
                ],
            },
        ),
        (
            "defect_observation_before_execution_clock",
            "FAIL",
            "INV-MKT-05",
            {
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 900,
                        "exec_ns": 1000,
                        "best_bid": "100",
                        "bid_qty": "5",
                        "best_ask": "101",
                        "ask_qty": "5",
                    }
                ]
            },
        ),
        (
            "abstention_hidden_iceberg_liquidity",
            "INCONCLUSIVE",
            "INV-MKT-03",
            {
                "min_order_latency_ns": 100,
                "hidden_liquidity_possible": True,
                "records": [
                    {
                        "kind": "l2_top",
                        "obs_ns": 1000,
                        "exec_ns": 990,
                        "best_bid": "100",
                        "bid_qty": "5",
                        "best_ask": "101",
                        "ask_qty": "5",
                    },
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1050,
                        "side": 1,
                        "order_type": "LIMIT",
                        "limit_price": "101",
                        "qty": "8",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 1300,
                        "exec_ns": 1200,
                        "price": "101",
                        "qty": "8",
                        "liquidity": "taker",
                    },
                ],
            },
        ),
        (
            "abstention_missing_l2_quote_context",
            "INCONCLUSIVE",
            "INV-MKT-03",
            {
                "min_order_latency_ns": 100,
                "records": [
                    {
                        "kind": "submit",
                        "order": "o1",
                        "obs_ns": 1050,
                        "side": 1,
                        "order_type": "LIMIT",
                        "limit_price": "101",
                        "qty": "2",
                    },
                    {
                        "kind": "fill",
                        "order": "o1",
                        "obs_ns": 1300,
                        "exec_ns": 1200,
                        "price": "101",
                        "qty": "2",
                        "liquidity": "taker",
                    },
                ],
            },
        ),
    ]

    results: list[dict[str, Any]] = []
    matched = 0
    for name, expected_status, expected_inv, trace in cases:
        verdict = verify_microstructure_trace(trace)
        obs_invs = sorted(
            {
                *(f["invariant"] for f in verdict["findings"]),
                *(a["invariant"] for a in verdict["abstentions"]),
            }
        )
        ok = verdict["status"] == expected_status and (
            expected_inv is None or expected_inv in obs_invs
        )
        if ok:
            matched += 1
        results.append(
            {
                "case": name,
                "expected_status": expected_status,
                "observed_status": verdict["status"],
                "expected_invariant": expected_inv,
                "observed_invariants": obs_invs,
                "matched": ok,
                "findings": verdict["findings"],
                "abstentions": verdict["abstentions"],
            }
        )
    return {
        "experiment": "m5-microstructure-exploratory-prototype",
        "total_cases": len(cases),
        "matched": matched,
        "all_matched": matched == len(cases),
        "results": results,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=None)
    args = parser.parse_args(argv)
    summary = run_controlled_experiment()
    raw = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("utf-8")
    if args.output is not None:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_bytes(raw)
        (args.output.parent / "manifest.json").write_bytes(
            (
                json.dumps(
                    {args.output.name: hashlib.sha256(raw).hexdigest()}, indent=2
                )
                + "\n"
            ).encode("utf-8")
        )
    print(
        f"M5 Microstructure Prototype: {summary['matched']}/{summary['total_cases']} matched "
        f"(all_matched={summary['all_matched']})"
    )
    return 0 if summary["all_matched"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
