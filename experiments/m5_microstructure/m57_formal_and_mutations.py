"""M5.7 & M5.8 — Independent bounded reference model, 18-op mutation registry & synthetic workloads.

Disjoint seed namespaces (strictly disjoint from M3/M4 and M5.10 frozen evaluation):
- M5.7/M5.8 dev & workload stress: 8_000_000 .. 8_199_999
- M5.10 frozen confirmatory (reserved, NOT used here): 9_000_000 .. 9_999_999
"""

from __future__ import annotations

import argparse
import copy
import hashlib
import json
import random
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass
from fractions import Fraction
from pathlib import Path
from typing import Any

from experiments.m5_microstructure.microtrace import SCHEMA_ID, verify_microtrace

WORKLOAD_REGIMES = (
    "thin_book_wide_spread",
    "deep_book_narrow_spread",
    "order_flow_imbalance",
    "bursty_feed_delay",
    "l3_mbo_queue_depletion",
    "l2_partial_fill_replenish",
    "out_of_order_serialization",
)


def generate_clean_microtrace(seed: int, regime: str | None = None) -> dict[str, Any]:
    """Independently generate a valid, qualified MicroTrace v1-experimental scenario."""
    rng = random.Random(seed)
    reg = regime or WORKLOAD_REGIMES[seed % len(WORKLOAD_REGIMES)]

    tick = Fraction("0.5") if reg == "thin_book_wide_spread" else Fraction("0.25")
    mid = Fraction(rng.randint(80, 150))
    spread = tick * (
        rng.randint(4, 10) if reg == "thin_book_wide_spread" else rng.randint(1, 2)
    )
    best_bid = mid - spread
    best_ask = mid + spread
    depth_base = (
        rng.randint(2, 6) if reg == "thin_book_wide_spread" else rng.randint(20, 60)
    )

    feed_delay = (
        rng.randint(80, 300) if reg == "bursty_feed_delay" else rng.randint(15, 60)
    )
    min_entry = rng.randint(20, 50)
    min_resp = rng.randint(20, 50)
    offset_ns = rng.choice([0, 500, -300])
    max_skew = rng.choice([0, 5, 10])

    is_mbo = reg == "l3_mbo_queue_depletion"
    sem = {
        "market_model": "interactive_exchange",
        "liquidity_state": "consumable_shared",
        "book_data": "L3_MBO" if is_mbo else "L2_MBP",
        "book_depth": "full",
        "book_scope": "single_venue",
        "snapshot_consistency": "atomic",
        "hidden_liquidity": "absent",
        "matching_priority": "price_time",
        "priority_loss_rule": "cme_like",
        "ioc_fok_atomic_at_arrival": True,
        "post_only_semantics": "reject_if_crossing",
        "feed_gapless": True,
        "decision_provenance": "complete",
        "tick_size": str(tick),
        "lot_size": "1",
        "clock_sync": {
            "model": "bounded_skew",
            "max_skew_ns": max_skew,
            "offset_ns": offset_ns,
        },
        "latency_bounds": {"min_entry_ns": min_entry, "min_response_ns": min_resp},
    }

    events: list[dict[str, Any]] = []
    t_exch = 10_000
    eid_seq = 0

    def next_eid(prefix: str) -> str:
        nonlocal eid_seq
        eid_seq += 1
        return f"{prefix}_{eid_seq}"

    def to_local(exch_t: int, delay: int) -> int:
        # Guarantees (local - offset) - exch >= delay + max_skew
        return exch_t + offset_ns + delay + max_skew + 5

    # Initial book snapshot (or MBO resting order)
    if is_mbo:
        mbo_ref = f"mkt_r_{seed}"
        e_mbo = next_eid("mbo")
        events.append(
            {
                "eid": e_mbo,
                "type": "mbo_add",
                "clock": "exchange",
                "t": t_exch,
                "ref": mbo_ref,
                "side": "bid",
                "px": str(best_bid),
                "qty": "5",
            }
        )
        e_rx = next_eid("rx")
        t_rx = to_local(t_exch, feed_delay)
        events.append(
            {"eid": e_rx, "type": "feed_rx", "clock": "local", "t": t_rx, "msg": e_mbo}
        )
        e_feat = next_eid("feat")
        t_feat = t_rx + 5
        events.append(
            {
                "eid": e_feat,
                "type": "feature",
                "clock": "local",
                "t": t_feat,
                "inputs": [e_rx],
            }
        )
        e_dec = next_eid("dec")
        t_dec = t_feat + 5
        events.append(
            {
                "eid": e_dec,
                "type": "decision",
                "clock": "local",
                "t": t_dec,
                "inputs": [e_feat],
            }
        )
        t_sub = t_dec + 5
        oid = f"o_{seed}_1"
        e_sub = next_eid("sub")
        events.append(
            {
                "eid": e_sub,
                "type": "order_submit",
                "clock": "local",
                "t": t_sub,
                "oid": oid,
                "side": 1,
                "order_type": "LIMIT",
                "limit_px": str(best_bid),
                "qty": "3",
                "post_only": True,
                "decision": e_dec,
            }
        )
        t_arr = (t_sub - offset_ns) + min_entry + max_skew + 15
        e_arr = next_eid("arr")
        events.append(
            {
                "eid": e_arr,
                "type": "order_arrive",
                "clock": "exchange",
                "t": t_arr,
                "oid": oid,
                "submit": e_sub,
            }
        )
        e_acc = next_eid("acc")
        events.append(
            {
                "eid": e_acc,
                "type": "order_accept",
                "clock": "exchange",
                "t": t_arr + 2,
                "oid": oid,
            }
        )
        # Clear earlier resting order completely before maker fill
        events.append(
            {
                "eid": next_eid("mbe"),
                "type": "mbo_exec",
                "clock": "exchange",
                "t": t_arr + 10,
                "ref": mbo_ref,
                "qty": "3",
            }
        )
        events.append(
            {
                "eid": next_eid("mbc"),
                "type": "mbo_cancel",
                "clock": "exchange",
                "t": t_arr + 12,
                "ref": mbo_ref,
                "qty": "2",
            }
        )
        e_ex = next_eid("ex")
        events.append(
            {
                "eid": e_ex,
                "type": "exec",
                "clock": "exchange",
                "t": t_arr + 20,
                "oid": oid,
                "exec_id": f"exec_{seed}_1",
                "px": str(best_bid),
                "qty": "3",
                "liquidity": "maker",
            }
        )
        events.append(
            {
                "eid": next_eid("rrx"),
                "type": "response_rx",
                "clock": "local",
                "t": to_local(t_arr + 20, min_resp + 10),
                "response": e_ex,
            }
        )
    else:
        bid_qty = depth_base * (2 if reg == "order_flow_imbalance" else 1)
        ask_qty = depth_base
        e_bk = next_eid("bk")
        events.append(
            {
                "eid": e_bk,
                "type": "mkt_book",
                "clock": "exchange",
                "t": t_exch,
                "book_seq": 1,
                "bids": [
                    [str(best_bid), str(bid_qty)],
                    [str(best_bid - tick), str(bid_qty + 5)],
                ],
                "asks": [
                    [str(best_ask), str(ask_qty)],
                    [str(best_ask + tick), str(ask_qty + 5)],
                ],
            }
        )
        e_rx = next_eid("rx")
        t_rx = to_local(t_exch, feed_delay)
        events.append(
            {"eid": e_rx, "type": "feed_rx", "clock": "local", "t": t_rx, "msg": e_bk}
        )
        e_feat = next_eid("feat")
        t_feat = t_rx + 5
        events.append(
            {
                "eid": e_feat,
                "type": "feature",
                "clock": "local",
                "t": t_feat,
                "inputs": [e_rx],
            }
        )
        e_dec = next_eid("dec")
        t_dec = t_feat + 5
        events.append(
            {
                "eid": e_dec,
                "type": "decision",
                "clock": "local",
                "t": t_dec,
                "inputs": [e_feat],
            }
        )

        t_sub = t_dec + 5
        side = 1 if (seed % 2 == 0 or reg == "order_flow_imbalance") else -1
        avail = ask_qty if side == 1 else bid_qty
        qty = min(avail, rng.randint(2, max(2, min(6, avail))))
        px = best_ask if side == 1 else best_bid
        oid = f"o_{seed}_1"
        e_sub = next_eid("sub")
        events.append(
            {
                "eid": e_sub,
                "type": "order_submit",
                "clock": "local",
                "t": t_sub,
                "oid": oid,
                "side": side,
                "order_type": "LIMIT",
                "limit_px": str(px),
                "qty": str(qty),
                "decision": e_dec,
            }
        )
        t_arr = (t_sub - offset_ns) + min_entry + max_skew + 15
        e_arr = next_eid("arr")
        events.append(
            {
                "eid": e_arr,
                "type": "order_arrive",
                "clock": "exchange",
                "t": t_arr,
                "oid": oid,
                "submit": e_sub,
            }
        )
        events.append(
            {
                "eid": next_eid("acc"),
                "type": "order_accept",
                "clock": "exchange",
                "t": t_arr + 2,
                "oid": oid,
            }
        )

        if reg == "l2_partial_fill_replenish" and qty >= 2:
            q1 = qty // 2
            q2 = qty - q1
            e_ex1 = next_eid("ex")
            events.append(
                {
                    "eid": e_ex1,
                    "type": "exec",
                    "clock": "exchange",
                    "t": t_arr + 5,
                    "oid": oid,
                    "exec_id": f"exec_{seed}_1",
                    "px": str(px),
                    "qty": str(q1),
                    "liquidity": "taker",
                    "match_mkt_event": e_bk,
                }
            )
            # Liquidity replenishment delta before second partial fill
            events.append(
                {
                    "eid": next_eid("dl"),
                    "type": "mkt_delta",
                    "clock": "exchange",
                    "t": t_arr + 10,
                    "book_seq": 2,
                    "side": "ask" if side == 1 else "bid",
                    "px": str(px),
                    "qty": str(avail + 10),
                }
            )
            e_ex2 = next_eid("ex")
            events.append(
                {
                    "eid": e_ex2,
                    "type": "exec",
                    "clock": "exchange",
                    "t": t_arr + 15,
                    "oid": oid,
                    "exec_id": f"exec_{seed}_2",
                    "px": str(px),
                    "qty": str(q2),
                    "liquidity": "taker",
                    "match_mkt_event": e_bk,
                }
            )
            events.append(
                {
                    "eid": next_eid("rrx"),
                    "type": "response_rx",
                    "clock": "local",
                    "t": to_local(t_arr + 15, min_resp + 10),
                    "response": e_ex2,
                }
            )
        else:
            e_ex = next_eid("ex")
            events.append(
                {
                    "eid": e_ex,
                    "type": "exec",
                    "clock": "exchange",
                    "t": t_arr + 5,
                    "oid": oid,
                    "exec_id": f"exec_{seed}_1",
                    "px": str(px),
                    "qty": str(qty),
                    "liquidity": "taker",
                    "match_mkt_event": e_bk,
                }
            )
            events.append(
                {
                    "eid": next_eid("rrx"),
                    "type": "response_rx",
                    "clock": "local",
                    "t": to_local(t_arr + 5, min_resp + 10),
                    "response": e_ex,
                }
            )

    if reg == "out_of_order_serialization":
        rng.shuffle(events)

    return {"schema": SCHEMA_ID, "semantics": sem, "events": events}


def translate_timestamps(
    doc: dict[str, Any], delta_exch: int, delta_local: int
) -> dict[str, Any]:
    """Metamorphic transform: shift exchange clock by delta_exch and local clock by delta_local."""
    out = copy.deepcopy(doc)
    for ev in out["events"]:
        if ev["clock"] == "exchange":
            ev["t"] += delta_exch
            if ev["type"] == "mkt_bar":
                ev["bar_open_t"] += delta_exch
                ev["bar_close_t"] += delta_exch
        else:
            ev["t"] += delta_local
    cs = out["semantics"].get("clock_sync", {})
    if cs.get("model") == "bounded_skew":
        cs["offset_ns"] = int(cs.get("offset_ns", 0)) + (delta_local - delta_exch)
    return out


# ---------------------------------------------------------------------------
# Independent Bounded Reference Model (structurally distinct from verifier.py)
# ---------------------------------------------------------------------------


def independent_reference_status(doc: dict[str, Any]) -> str:
    """Minimal, structurally independent reference checker for core causal & execution axioms.

    Used to cross-check `verify_microtrace` on clean controls and bounded mutations.
    """
    events = doc.get("events", [])
    if not events:
        return "INCONCLUSIVE"
    by_id = {e["eid"]: e for e in events}
    sem = doc["semantics"]
    cs = sem["clock_sync"]
    lb = sem.get("latency_bounds", {})

    # 1. Transitive information-availability check on decision/feature
    for e in events:
        if e["type"] in ("decision", "feature"):
            stack = list(e.get("inputs", []))
            seen = {e["eid"]}
            while stack:
                cid = stack.pop()
                if cid == e["eid"]:
                    return "FAIL"
                if cid in seen:
                    continue
                seen.add(cid)
                tgt = by_id.get(cid)
                if tgt is None:
                    return "INCONCLUSIVE"
                if tgt["type"] in ("feed_rx", "feature"):
                    if tgt["t"] > e["t"]:
                        return "FAIL"
                    if tgt["type"] == "feature":
                        stack.extend(tgt.get("inputs", []))
                    else:
                        msg = by_id.get(tgt["msg"])
                        if (
                            msg
                            and msg["type"] == "mkt_bar"
                            and msg["t"] < msg["bar_close_t"]
                        ):
                            return "FAIL"

    # 2. Cross-clock & local round-trip causality
    if cs["model"] == "bounded_skew":
        off = cs.get("offset_ns", 0)
        skew = cs["max_skew_ns"]
        for e in events:
            if e["type"] == "feed_rx":
                msg = by_id[e["msg"]]
                if (e["t"] - off) - msg["t"] + skew < 0:
                    return "FAIL"
            if e["type"] == "order_arrive" and "submit" in e:
                sub = by_id[e["submit"]]
                if e["t"] - (sub["t"] - off) + skew < lb.get("min_entry_ns", 0):
                    return "FAIL"

    # 3. Book uncrossed + order limit/overfill
    subs = {e["oid"]: e for e in events if e["type"] == "order_submit"}
    exec_sum: dict[str, Fraction] = {}
    exec_ids: set[str] = set()
    for e in events:
        if e["type"] == "mkt_book":
            if e.get("market_state", "CONTINUOUS") != "CONTINUOUS":
                return "INCOMPARABLE"
            if (
                e["bids"]
                and e["asks"]
                and Fraction(e["bids"][0][0]) >= Fraction(e["asks"][0][0])
            ):
                return "FAIL"
        if e["type"] == "exec":
            if e["exec_id"] in exec_ids:
                return "FAIL"
            exec_ids.add(e["exec_id"])
            s = subs[e["oid"]]
            px, q = Fraction(e["px"]), Fraction(e["qty"])
            if s["order_type"] == "LIMIT":
                lim = Fraction(s["limit_px"])
                if (s["side"] == 1 and px > lim) or (s["side"] == -1 and px < lim):
                    return "FAIL"
            exec_sum[e["oid"]] = exec_sum.get(e["oid"], Fraction(0)) + q
            if exec_sum[e["oid"]] > Fraction(s["qty"]):
                return "FAIL"
            if s.get("post_only") and e["liquidity"] == "taker":
                return "FAIL"
    return "PASS"


# ---------------------------------------------------------------------------
# 18-Operator Systematic Microstructure Mutation Registry (M5.7)
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class MicroMutation:
    mut_id: str
    family: str
    expected_status: str
    expected_invariant: str | None
    apply_fn: Callable[[dict[str, Any]], dict[str, Any] | None]


def _find(doc: dict[str, Any], etype: str) -> dict[str, Any] | None:
    return next((e for e in doc["events"] if e["type"] == etype), None)


def _m_future_feed_rx(d: dict[str, Any]) -> dict[str, Any] | None:
    rx = _find(d, "feed_rx")
    dec = _find(d, "decision")
    if not rx or not dec:
        return None
    # Individually plausible timestamps, but feed arrives AFTER decision!
    rx["t"] = dec["t"] + 25
    return d


def _m_transitive_feature_la(d: dict[str, Any]) -> dict[str, Any] | None:
    feat = _find(d, "feature")
    dec = _find(d, "decision")
    if not feat or not dec:
        return None
    feat["t"] = dec["t"] + 15
    return d


def _m_bar_close_la(d: dict[str, Any]) -> dict[str, Any] | None:
    dec = _find(d, "decision")
    if not dec:
        return None
    d["events"].append(
        {
            "eid": "bar_bad",
            "type": "mkt_bar",
            "clock": "exchange",
            "t": 1000,
            "bar_open_t": 900,
            "bar_close_t": 1200,
        }
    )
    d["events"].append(
        {
            "eid": "rx_bar",
            "type": "feed_rx",
            "clock": "local",
            "t": dec["t"] - 5,
            "msg": "bar_bad",
        }
    )
    dec["inputs"].append("rx_bar")
    return d


def _m_match_future_quote(d: dict[str, Any]) -> dict[str, Any] | None:
    ex = _find(d, "exec")
    if not ex:
        return None
    d["events"].append(
        {
            "eid": "bk_future",
            "type": "mkt_book",
            "clock": "exchange",
            "t": ex["t"] + 500,
            "bids": [["100", "5"]],
            "asks": [["101", "5"]],
        }
    )
    ex["match_mkt_event"] = "bk_future"
    return d


def _m_sub_latency_entry(d: dict[str, Any]) -> dict[str, Any] | None:
    sub = _find(d, "order_submit")
    arr = _find(d, "order_arrive")
    if not sub or not arr:
        return None
    off = d["semantics"]["clock_sync"]["offset_ns"]
    arr["t"] = sub["t"] - off + 1  # violates min_entry >= 20
    return d


def _m_local_rt_breach(d: dict[str, Any]) -> dict[str, Any] | None:
    sub = _find(d, "order_submit")
    rrx = _find(d, "response_rx")
    if not sub or not rrx:
        return None
    rrx["t"] = sub["t"] + 5  # violates min_entry + min_response >= 40
    return d


def _m_exec_before_arrive(d: dict[str, Any]) -> dict[str, Any] | None:
    arr = _find(d, "order_arrive")
    ex = _find(d, "exec")
    if not arr or not ex:
        return None
    ex["t"] = arr["t"] - 5
    return d


def _m_dag_cycle(d: dict[str, Any]) -> dict[str, Any] | None:
    feat = _find(d, "feature")
    if not feat:
        return None
    d["events"].append(
        {
            "eid": "feat_cyc",
            "type": "feature",
            "clock": "local",
            "t": feat["t"],
            "inputs": [feat["eid"]],
        }
    )
    feat["inputs"].append("feat_cyc")
    return d


def _m_crossed_book(d: dict[str, Any]) -> dict[str, Any] | None:
    bk = _find(d, "mkt_book")
    if not bk or not bk["bids"] or not bk["asks"]:
        return None
    bk["bids"][0][0] = bk["asks"][0][0]
    return d


def _m_limit_breach(d: dict[str, Any]) -> dict[str, Any] | None:
    sub = _find(d, "order_submit")
    ex = _find(d, "exec")
    if not sub or not ex or sub["order_type"] != "LIMIT":
        return None
    tick = Fraction(d["semantics"]["tick_size"])
    lim = Fraction(sub["limit_px"])
    ex["px"] = str(lim + tick if sub["side"] == 1 else lim - tick)
    return d


def _m_overfill(d: dict[str, Any]) -> dict[str, Any] | None:
    ex = _find(d, "exec")
    if not ex:
        return None
    d["events"].append(
        {**ex, "eid": "ex_over", "exec_id": "exec_over_1", "qty": "1", "t": ex["t"] + 1}
    )
    return d


def _m_dup_exec_id(d: dict[str, Any]) -> dict[str, Any] | None:
    ex = _find(d, "exec")
    if not ex:
        return None
    d["events"].append({**ex, "eid": "ex_dup", "t": ex["t"] + 1})
    return d


def _m_post_only_taker(d: dict[str, Any]) -> dict[str, Any] | None:
    sub = _find(d, "order_submit")
    ex = _find(d, "exec")
    if not sub or not ex or ex["liquidity"] != "taker":
        return None
    sub["post_only"] = True
    return d


def _m_fok_partial(d: dict[str, Any]) -> dict[str, Any] | None:
    sub = _find(d, "order_submit")
    ex = _find(d, "exec")
    if not sub or not ex or Fraction(sub["qty"]) < 2:
        return None
    sub["tif"] = "FOK"
    ex["qty"] = "1"
    return d


def _m_depth_over_deplete(d: dict[str, Any]) -> dict[str, Any] | None:
    bk = _find(d, "mkt_book")
    sub = _find(d, "order_submit")
    ex = _find(d, "exec")
    if not bk or not sub or not ex or ex["liquidity"] != "taker":
        return None
    # Shrink displayed depth below exec qty
    lvl = bk["asks"][0] if sub["side"] == 1 else bk["bids"][0]
    lvl[1] = "1"
    if Fraction(ex["qty"]) <= 1:
        sub["qty"] = "2"
        ex["qty"] = "2"
    return d


def _m_mbo_queue_jump(d: dict[str, Any]) -> dict[str, Any] | None:
    if d["semantics"]["book_data"] != "L3_MBO":
        return None
    # Remove the mbo_cancel that cleared the resting order ahead -> maker jumps queue!
    d["events"] = [e for e in d["events"] if e["type"] != "mbo_cancel"]
    return d


def _m_replay_ambiguity(d: dict[str, Any]) -> dict[str, Any] | None:
    ex = _find(d, "exec")
    if not ex or ex["liquidity"] != "taker":
        return None
    d["semantics"]["market_model"] = "historical_replay"
    d["semantics"]["liquidity_state"] = "immutable_replay"
    return d


def _m_auction_crossed(d: dict[str, Any]) -> dict[str, Any] | None:
    bk = _find(d, "mkt_book")
    if not bk or not bk["bids"] or not bk["asks"]:
        return None
    bk["market_state"] = "AUCTION"
    bk["bids"][0][0] = bk["asks"][0][0]
    # Pure auction snapshot (remove continuous taker exec so only auction book state is evaluated)
    d["events"] = [e for e in d["events"] if e["type"] not in ("exec", "response_rx")]
    return d


MICRO_MUTATIONS: tuple[MicroMutation, ...] = (
    MicroMutation(
        "MMUT-FUTURE-FEED-RX", "causality", "FAIL", "INV-CAUS-01", _m_future_feed_rx
    ),
    MicroMutation(
        "MMUT-TRANSITIVE-FEATURE-LA",
        "causality",
        "FAIL",
        "INV-CAUS-01",
        _m_transitive_feature_la,
    ),
    MicroMutation(
        "MMUT-BAR-CLOSE-LA", "causality", "FAIL", "INV-CAUS-01", _m_bar_close_la
    ),
    MicroMutation(
        "MMUT-MATCH-FUTURE-QUOTE",
        "causality",
        "FAIL",
        "INV-CAUS-04",
        _m_match_future_quote,
    ),
    MicroMutation(
        "MMUT-SUB-LATENCY-ENTRY",
        "causality",
        "FAIL",
        "INV-CAUS-03",
        _m_sub_latency_entry,
    ),
    MicroMutation(
        "MMUT-LOCAL-RT-BREACH", "causality", "FAIL", "INV-CAUS-03", _m_local_rt_breach
    ),
    MicroMutation(
        "MMUT-EXEC-BEFORE-ARRIVE",
        "causality",
        "FAIL",
        "INV-CAUS-03",
        _m_exec_before_arrive,
    ),
    MicroMutation("MMUT-DAG-CYCLE", "causality", "FAIL", "INV-CAUS-01", _m_dag_cycle),
    MicroMutation("MMUT-CROSSED-BOOK", "book", "FAIL", "INV-MKT-01", _m_crossed_book),
    MicroMutation(
        "MMUT-LIMIT-BREACH", "execution", "FAIL", "INV-MKT-03", _m_limit_breach
    ),
    MicroMutation("MMUT-OVERFILL", "execution", "FAIL", "INV-MKT-04", _m_overfill),
    MicroMutation(
        "MMUT-DUP-EXEC-ID", "execution", "FAIL", "INV-MKT-04", _m_dup_exec_id
    ),
    MicroMutation(
        "MMUT-POST-ONLY-TAKER", "execution", "FAIL", "INV-MKT-05", _m_post_only_taker
    ),
    MicroMutation(
        "MMUT-FOK-PARTIAL", "execution", "FAIL", "INV-MKT-05", _m_fok_partial
    ),
    MicroMutation(
        "MMUT-DEPTH-OVER-DEPLETE", "book", "FAIL", "INV-MKT-06", _m_depth_over_deplete
    ),
    MicroMutation(
        "MMUT-MBO-QUEUE-JUMP", "queue", "FAIL", "INV-QUE-01", _m_mbo_queue_jump
    ),
    MicroMutation(
        "MMUT-REPLAY-AMBIGUITY",
        "abstention",
        "INCONCLUSIVE",
        "INV-MKT-06",
        _m_replay_ambiguity,
    ),
    MicroMutation(
        "MMUT-AUCTION-CROSSED",
        "incomparable",
        "INCOMPARABLE",
        "INV-MKT-01",
        _m_auction_crossed,
    ),
)


def run_m57_dev_campaign(out_dir: Path | None = None) -> dict[str, Any]:
    t0 = time.perf_counter()

    # 1. 500 clean multi-regime workloads + dual-oracle agreement
    clean_ok = 0
    dual_agree = 0
    regime_counts: Counter[str] = Counter()
    for i in range(500):
        seed = 8_000_000 + i
        reg = WORKLOAD_REGIMES[i % len(WORKLOAD_REGIMES)]
        doc = generate_clean_microtrace(seed, reg)
        v = verify_microtrace(doc)
        ref = independent_reference_status(doc)
        if v["status"] == "PASS":
            clean_ok += 1
        if v["status"] == ref:
            dual_agree += 1
        regime_counts[reg] += 1

    # 2. 200 timestamp-translation metamorphic invariance checks
    meta_ok = 0
    for i in range(200):
        seed = 8_010_000 + i
        doc = generate_clean_microtrace(seed)
        shifted = translate_timestamps(
            doc, delta_exch=50_000 + i * 7, delta_local=90_000 + i * 13
        )
        if (
            verify_microtrace(doc)["status"]
            == verify_microtrace(shifted)["status"]
            == "PASS"
        ):
            meta_ok += 1

    # 3. 18-operator mutation campaign (25 seeds per operator)
    mut_stats: dict[str, dict[str, int]] = {}
    mut_matched = 0
    mut_total = 0
    mut_skipped = 0
    for idx, mut in enumerate(MICRO_MUTATIONS):
        matched_op = 0
        total_op = 0
        for rep in range(25):
            base_seed = 8_020_000 + idx * 100 + rep
            # MBO mutation targets MBO regime specifically; others target L2/general regimes
            reg = (
                "l3_mbo_queue_depletion"
                if mut.mut_id == "MMUT-MBO-QUEUE-JUMP"
                else "deep_book_narrow_spread"
            )
            mutated = mut.apply_fn(generate_clean_microtrace(base_seed, reg))
            if mutated is None:
                mut_skipped += 1
                continue
            total_op += 1
            mut_total += 1
            v = verify_microtrace(mutated)
            inv_ok = mut.expected_invariant is None or any(
                x.get("invariant") == mut.expected_invariant
                for x in (*v["findings"], *v["abstentions"], *v["incompatibilities"])
            )
            if v["status"] == mut.expected_status and inv_ok:
                matched_op += 1
                mut_matched += 1
        mut_stats[mut.mut_id] = {"matched": matched_op, "total": total_op}

    # 4. M5.8 Bursty 10,000-event workload performance check
    t_perf = time.perf_counter()
    big_events: list[dict[str, Any]] = [
        {
            "eid": "bk0",
            "type": "mkt_book",
            "clock": "exchange",
            "t": 1000,
            "book_seq": 1,
            "bids": [["100", "500"]],
            "asks": [["101", "500"]],
        }
    ]
    for k in range(1, 5000):
        t_e = 1000 + k * 10
        big_events.append(
            {
                "eid": f"dl_{k}",
                "type": "mkt_delta",
                "clock": "exchange",
                "t": t_e,
                "book_seq": k + 1,
                "side": "ask",
                "px": "101",
                "qty": str(500 + (k % 20)),
            }
        )
        big_events.append(
            {
                "eid": f"rx_{k}",
                "type": "feed_rx",
                "clock": "local",
                "t": t_e + 25,
                "msg": f"dl_{k}",
            }
        )
    big_doc = {
        "schema": SCHEMA_ID,
        "semantics": generate_clean_microtrace(8_100_000, "deep_book_narrow_spread")[
            "semantics"
        ],
        "events": big_events,
    }
    big_v = verify_microtrace(big_doc)
    perf_sec = round(time.perf_counter() - t_perf, 4)

    summary = {
        "campaign": "m57-m58-formal-mutations-and-workloads",
        "clean_matched": clean_ok,
        "clean_total": 500,
        "dual_oracle_agreed": dual_agree,
        "regime_counts": dict(regime_counts),
        "metamorphic_translation_matched": meta_ok,
        "metamorphic_translation_total": 200,
        "mutation_matched": mut_matched,
        "mutation_total": mut_total,
        "mutation_skipped": mut_skipped,
        "per_mutation": mut_stats,
        "bursty_10k_events": {
            "event_count": len(big_events),
            "status": big_v["status"],
            "elapsed_sec": perf_sec,
            "events_per_sec": round(len(big_events) / max(perf_sec, 1e-6), 1),
        },
        "all_passed": (
            clean_ok == 500
            and dual_agree == 500
            and meta_ok == 200
            and mut_matched == mut_total
            and mut_skipped == 0
            and big_v["status"] == "PASS"
        ),
        "elapsed_sec": round(time.perf_counter() - t0, 3),
    }
    if out_dir is not None:
        out_dir.mkdir(parents=True, exist_ok=True)
        raw = (json.dumps(summary, indent=2, sort_keys=True) + "\n").encode("utf-8")
        (out_dir / "m57_dev_campaign.json").write_bytes(raw)
        (out_dir / "manifest.json").write_text(
            json.dumps(
                {"m57_dev_campaign.json": hashlib.sha256(raw).hexdigest()}, indent=2
            )
            + "\n",
            encoding="utf-8",
        )
    return summary


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args(argv)
    s = run_m57_dev_campaign(args.output)
    print(
        f"M5.7/M5.8 Dev Campaign: all_passed={s['all_passed']} | "
        f"clean={s['clean_matched']}/{s['clean_total']} (dual={s['dual_oracle_agreed']}/500) | "
        f"meta={s['metamorphic_translation_matched']}/200 | "
        f"mut={s['mutation_matched']}/{s['mutation_total']} | "
        f"10k_burst={s['bursty_10k_events']['events_per_sec']} ev/s ({s['elapsed_sec']}s)"
    )
    return 0 if s["all_passed"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
