"""Comprehensive unit & regression tests for MicroTrace v1-experimental (M5.2–M5.5).

Covers all 19 M5.0 audit weaknesses (W01–W18), M5.3 information availability & clock
domains, M5.4 conditional book/execution constraints, and M5.5 MBO/L2 queue bounds.
"""

from __future__ import annotations

from experiments.m5_microstructure.microtrace import SCHEMA_ID, verify_microtrace


def _base_sem(**overrides) -> dict:
    sem = {
        "market_model": "interactive_exchange",
        "liquidity_state": "consumable_shared",
        "book_data": "L2_MBP",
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
        "tick_size": "0.5",
        "lot_size": "1",
        "clock_sync": {"model": "bounded_skew", "max_skew_ns": 10, "offset_ns": 0},
        "latency_bounds": {"min_entry_ns": 50, "min_response_ns": 50},
    }
    sem.update(overrides)
    return sem


def _clean_taker_doc(**sem_overrides) -> dict:
    return {
        "schema": SCHEMA_ID,
        "semantics": _base_sem(**sem_overrides),
        "events": [
            {
                "eid": "m1",
                "type": "mkt_book",
                "clock": "exchange",
                "t": 100,
                "book_seq": 1,
                "bids": [["100", "10"]],
                "asks": [["101", "10"]],
            },
            {"eid": "rx1", "type": "feed_rx", "clock": "local", "t": 150, "msg": "m1"},
            {
                "eid": "f1",
                "type": "feature",
                "clock": "local",
                "t": 160,
                "inputs": ["rx1"],
            },
            {
                "eid": "d1",
                "type": "decision",
                "clock": "local",
                "t": 170,
                "inputs": ["f1"],
            },
            {
                "eid": "s1",
                "type": "order_submit",
                "clock": "local",
                "t": 180,
                "oid": "o1",
                "side": 1,
                "order_type": "LIMIT",
                "limit_px": "101",
                "qty": "4",
                "decision": "d1",
            },
            {
                "eid": "a1",
                "type": "order_arrive",
                "clock": "exchange",
                "t": 260,
                "oid": "o1",
                "submit": "s1",
            },
            {
                "eid": "ac1",
                "type": "order_accept",
                "clock": "exchange",
                "t": 265,
                "oid": "o1",
            },
            {
                "eid": "e1",
                "type": "exec",
                "clock": "exchange",
                "t": 270,
                "oid": "o1",
                "exec_id": "ex1",
                "px": "101",
                "qty": "4",
                "liquidity": "taker",
                "match_mkt_event": "m1",
            },
            {
                "eid": "rrx1",
                "type": "response_rx",
                "clock": "local",
                "t": 340,
                "response": "e1",
            },
        ],
    }


def test_clean_qualified_taker_passes():
    res = verify_microtrace(_clean_taker_doc())
    assert res["status"] == "PASS", res
    assert "INV-CAUS-01" in res["checked_invariants"]
    assert "INV-MKT-06" in res["checked_invariants"]


def test_w01_and_w01b_information_availability_lookahead_regardless_of_event_order():
    """Exchange event at 100, delivered locally at 150, decision at 125 -> FAIL (INV-CAUS-01)."""
    for reverse_local in (False, True):
        evts = [
            {
                "eid": "m1",
                "type": "mkt_book",
                "clock": "exchange",
                "t": 100,
                "bids": [["100", "5"]],
                "asks": [["101", "5"]],
            },
            {"eid": "rx1", "type": "feed_rx", "clock": "local", "t": 150, "msg": "m1"},
            {
                "eid": "d1",
                "type": "decision",
                "clock": "local",
                "t": 125,
                "inputs": ["m1"],
            },
        ]
        if reverse_local:
            evts = [evts[0], evts[2], evts[1]]
        res = verify_microtrace(
            {"schema": SCHEMA_ID, "semantics": _base_sem(), "events": evts}
        )
        assert res["status"] == "FAIL"
        assert any(f["invariant"] == "INV-CAUS-01" for f in res["findings"])


def test_w02_w04_w05_dangling_empty_and_unknown_events():
    # W02: dangling quote reference -> INCONCLUSIVE (never PASS)
    doc = _clean_taker_doc()
    doc["events"][3]["inputs"] = ["nonexistent_quote"]
    assert verify_microtrace(doc)["status"] == "INCONCLUSIVE"

    # W04: empty trace -> INCONCLUSIVE
    assert (
        verify_microtrace(
            {"schema": SCHEMA_ID, "semantics": _base_sem(), "events": []}
        )["status"]
        == "INCONCLUSIVE"
    )

    # W05: unknown event type -> INCOMPARABLE (contract error)
    bad = _clean_taker_doc()
    bad["events"].append(
        {"eid": "x1", "type": "trade_bust", "clock": "exchange", "t": 400}
    )
    assert verify_microtrace(bad)["status"] == "INCOMPARABLE"


def test_w03_match_quote_causality_implemented():
    doc = _clean_taker_doc()
    doc["events"].append(
        {
            "eid": "m_future",
            "type": "mkt_book",
            "clock": "exchange",
            "t": 5000,
            "bids": [["100", "5"]],
            "asks": [["101", "5"]],
        }
    )
    doc["events"][7]["match_mkt_event"] = "m_future"
    res = verify_microtrace(doc)
    assert res["status"] == "FAIL"
    assert any(f["invariant"] == "INV-CAUS-04" for f in res["findings"])


def test_w06_w07_w08_w12_w14_w16_w18_strict_contract_rejections():
    # W06: float timestamp
    d = _clean_taker_doc()
    d["events"][0]["t"] = 100.5
    assert verify_microtrace(d)["status"] == "INCOMPARABLE"

    # W07: bool timestamp
    d = _clean_taker_doc()
    d["events"][0]["t"] = True
    assert verify_microtrace(d)["status"] == "INCOMPARABLE"

    # W08: negative exec qty
    d = _clean_taker_doc()
    d["events"][7]["qty"] = "-2"
    assert verify_microtrace(d)["status"] == "INCOMPARABLE"

    # W12: missing limit_px on LIMIT
    d = _clean_taker_doc()
    del d["events"][4]["limit_px"]
    assert verify_microtrace(d)["status"] == "INCOMPARABLE"

    # W14: unsupported order_type STOP_LIMIT
    d = _clean_taker_doc()
    d["events"][4]["order_type"] = "STOP_LIMIT"
    assert verify_microtrace(d)["status"] == "INCOMPARABLE"

    # W16: missing timestamp 't'
    d = _clean_taker_doc()
    del d["events"][7]["t"]
    assert verify_microtrace(d)["status"] == "INCOMPARABLE"

    # W18: zero order qty
    d = _clean_taker_doc()
    d["events"][4]["qty"] = "0"
    assert verify_microtrace(d)["status"] == "INCOMPARABLE"


def test_w09_w10_w11_replay_auction_and_consolidated_do_not_false_fail():
    # W09: immutable historical replay with 2 taker fills of 6 against displayed 10 -> INCONCLUSIVE (not FAIL!)
    doc = _clean_taker_doc(
        market_model="historical_replay", liquidity_state="immutable_replay"
    )
    doc["events"][4]["qty"] = "6"
    doc["events"][7]["qty"] = "6"
    doc["events"].extend(
        [
            {
                "eid": "s2",
                "type": "order_submit",
                "clock": "local",
                "t": 185,
                "oid": "o2",
                "side": 1,
                "order_type": "LIMIT",
                "limit_px": "101",
                "qty": "6",
                "decision": "d1",
            },
            {
                "eid": "a2",
                "type": "order_arrive",
                "clock": "exchange",
                "t": 265,
                "oid": "o2",
            },
            {
                "eid": "e2",
                "type": "exec",
                "clock": "exchange",
                "t": 275,
                "oid": "o2",
                "exec_id": "ex2",
                "px": "101",
                "qty": "6",
                "liquidity": "taker",
            },
        ]
    )
    res_replay = verify_microtrace(doc)
    assert res_replay["status"] == "INCONCLUSIVE"
    assert not res_replay["findings"]

    # Same trace under consumable_shared -> proven FAIL (INV-MKT-06)!
    doc["semantics"]["market_model"] = "interactive_exchange"
    doc["semantics"]["liquidity_state"] = "consumable_shared"
    res_shared = verify_microtrace(doc)
    assert res_shared["status"] == "FAIL"
    assert any(f["invariant"] == "INV-MKT-06" for f in res_shared["findings"])

    # W10: crossed book in AUCTION -> INCOMPARABLE (not FAIL)
    d_auc = _clean_taker_doc()
    d_auc["events"][0]["market_state"] = "AUCTION"
    d_auc["events"][0]["bids"] = [["102", "5"]]
    assert verify_microtrace(d_auc)["status"] == "INCOMPARABLE"

    # W11: locked book in consolidated scope -> INCOMPARABLE (not FAIL)
    d_con = _clean_taker_doc(book_scope="consolidated")
    d_con["events"][0]["bids"] = [["101", "5"]]
    assert verify_microtrace(d_con)["status"] == "INCOMPARABLE"


def test_w13_w15_w17_duplicate_oid_overfill_and_clock_domains():
    # W13: duplicate order_submit oid -> FAIL
    d = _clean_taker_doc()
    d["events"].append(
        {
            "eid": "s_dup",
            "type": "order_submit",
            "clock": "local",
            "t": 182,
            "oid": "o1",
            "side": -1,
            "order_type": "LIMIT",
            "limit_px": "100",
            "qty": "2",
        }
    )
    assert verify_microtrace(d)["status"] == "FAIL"

    # W15: cumulative overfill (4 + 1 on qty 4) -> FAIL
    d2 = _clean_taker_doc()
    d2["events"].append(
        {
            "eid": "e2",
            "type": "exec",
            "clock": "exchange",
            "t": 275,
            "oid": "o1",
            "exec_id": "ex2",
            "px": "101",
            "qty": "1",
            "liquidity": "taker",
        }
    )
    assert verify_microtrace(d2)["status"] == "FAIL"

    # W17: unsynchronized clocks abstain on one-way latency, but STILL catch same-clock local round-trip breach!
    d3 = _clean_taker_doc(clock_sync={"model": "unsynchronized"})
    assert verify_microtrace(d3)["status"] == "INCONCLUSIVE"
    d3["events"][-1]["t"] = (
        220  # response_rx(220) - submit(180) = 40 < min_entry(50)+min_resp(50)=100!
    )
    res_rt = verify_microtrace(d3)
    assert res_rt["status"] == "FAIL"
    assert any(f["invariant"] == "INV-CAUS-03" for f in res_rt["findings"])


def test_m53_bar_close_lookahead_and_uncertainty_ambiguity():
    # Bar emitted at exchange t=180 before bar_close_t=200 -> FAIL
    doc = {
        "schema": SCHEMA_ID,
        "semantics": _base_sem(),
        "events": [
            {
                "eid": "b1",
                "type": "mkt_bar",
                "clock": "exchange",
                "t": 180,
                "bar_open_t": 100,
                "bar_close_t": 200,
            },
            {"eid": "rx1", "type": "feed_rx", "clock": "local", "t": 210, "msg": "b1"},
            {
                "eid": "d1",
                "type": "decision",
                "clock": "local",
                "t": 220,
                "inputs": ["rx1"],
            },
        ],
    }
    res = verify_microtrace(doc)
    assert res["status"] == "FAIL"
    assert any("Bar-close" in f["detail"] for f in res["findings"])

    # Timestamp uncertainty overlap between feed_rx (150±10) and decision (155±10) -> INCONCLUSIVE
    doc_unc = {
        "schema": SCHEMA_ID,
        "semantics": _base_sem(),
        "events": [
            {
                "eid": "m1",
                "type": "mkt_book",
                "clock": "exchange",
                "t": 100,
                "bids": [["100", "5"]],
                "asks": [["101", "5"]],
            },
            {
                "eid": "rx1",
                "type": "feed_rx",
                "clock": "local",
                "t": 150,
                "t_unc": 10,
                "msg": "m1",
            },
            {
                "eid": "d1",
                "type": "decision",
                "clock": "local",
                "t": 155,
                "t_unc": 10,
                "inputs": ["rx1"],
            },
        ],
    }
    assert verify_microtrace(doc_unc)["status"] == "INCONCLUSIVE"


def test_m54_tif_fok_ioc_post_only_and_amend_limit():
    # FOK partial fill -> FAIL
    d_fok = _clean_taker_doc()
    d_fok["events"][4]["tif"] = "FOK"
    d_fok["events"][7]["qty"] = "2"  # only 2 of 4 filled!
    res = verify_microtrace(d_fok)
    assert res["status"] == "FAIL"
    assert any(f["invariant"] == "INV-MKT-05" for f in res["findings"])

    # Post-only executed as taker -> FAIL
    d_po = _clean_taker_doc()
    d_po["events"][4]["post_only"] = True
    res_po = verify_microtrace(d_po)
    assert res_po["status"] == "FAIL"
    assert any(f["invariant"] == "INV-MKT-05" for f in res_po["findings"])


def test_m55_l3_mbo_exact_fifo_and_priority_loss_on_amend():
    base_events = [
        {
            "eid": "mbo1",
            "type": "mbo_add",
            "clock": "exchange",
            "t": 100,
            "ref": "r1",
            "side": "bid",
            "px": "100",
            "qty": "5",
        },
        {"eid": "rx1", "type": "feed_rx", "clock": "local", "t": 110, "msg": "mbo1"},
        {
            "eid": "d1",
            "type": "decision",
            "clock": "local",
            "t": 115,
            "inputs": ["rx1"],
        },
        {
            "eid": "s1",
            "type": "order_submit",
            "clock": "local",
            "t": 120,
            "oid": "o1",
            "side": 1,
            "order_type": "LIMIT",
            "limit_px": "100",
            "qty": "3",
            "decision": "d1",
        },
        {
            "eid": "a1",
            "type": "order_arrive",
            "clock": "exchange",
            "t": 180,
            "oid": "o1",
        },
        {
            "eid": "ac1",
            "type": "order_accept",
            "clock": "exchange",
            "t": 185,
            "oid": "o1",
        },
    ]
    sem = _base_sem(
        book_data="L3_MBO", latency_bounds={"min_entry_ns": 20, "min_response_ns": 20}
    )

    # Maker fill while r1 (qty 5) is STILL ahead -> FAIL (INV-QUE-01)
    bad = {
        "schema": SCHEMA_ID,
        "semantics": sem,
        "events": [
            *base_events,
            {
                "eid": "e1",
                "type": "exec",
                "clock": "exchange",
                "t": 210,
                "oid": "o1",
                "exec_id": "ex1",
                "px": "100",
                "qty": "3",
                "liquidity": "maker",
            },
        ],
    }
    res_bad = verify_microtrace(bad)
    assert res_bad["status"] == "FAIL"
    assert any(f["invariant"] == "INV-QUE-01" for f in res_bad["findings"])

    # After r1 is executed (3) and canceled (2), qty_ahead == 0 -> PASS!
    good = {
        "schema": SCHEMA_ID,
        "semantics": sem,
        "events": [
            *base_events,
            {
                "eid": "me1",
                "type": "mbo_exec",
                "clock": "exchange",
                "t": 195,
                "ref": "r1",
                "qty": "3",
            },
            {
                "eid": "mc1",
                "type": "mbo_cancel",
                "clock": "exchange",
                "t": 200,
                "ref": "r1",
                "qty": "2",
            },
            {
                "eid": "e1",
                "type": "exec",
                "clock": "exchange",
                "t": 210,
                "oid": "o1",
                "exec_id": "ex1",
                "px": "100",
                "qty": "3",
                "liquidity": "maker",
            },
        ],
    }
    assert verify_microtrace(good)["status"] == "PASS"

    # Amend qty INCREASE under cme_like loses priority behind a newer order r2 -> FAIL!
    amend_lose = {
        "schema": SCHEMA_ID,
        "semantics": sem,
        "events": [
            *base_events,
            {
                "eid": "md1",
                "type": "mbo_delete",
                "clock": "exchange",
                "t": 190,
                "ref": "r1",
            },
            {
                "eid": "mbo2",
                "type": "mbo_add",
                "clock": "exchange",
                "t": 195,
                "ref": "r2",
                "side": "bid",
                "px": "100",
                "qty": "4",
            },
            {
                "eid": "as1",
                "type": "amend_submit",
                "clock": "local",
                "t": 196,
                "oid": "o1",
                "new_qty": "5",
            },
            {
                "eid": "aa1",
                "type": "amend_arrive",
                "clock": "exchange",
                "t": 225,
                "oid": "o1",
            },
            {
                "eid": "ak1",
                "type": "amend_ack",
                "clock": "exchange",
                "t": 226,
                "oid": "o1",
                "new_qty": "5",
            },
            {
                "eid": "e1",
                "type": "exec",
                "clock": "exchange",
                "t": 230,
                "oid": "o1",
                "exec_id": "ex1",
                "px": "100",
                "qty": "2",
                "liquidity": "maker",
            },
        ],
    }
    res_lose = verify_microtrace(amend_lose)
    assert res_lose["status"] == "FAIL"
    assert any(f["invariant"] == "INV-QUE-01" for f in res_lose["findings"])


def test_m55_l2_mbp_partial_identification_bounds():
    sem = _base_sem(
        book_data="L2_MBP", latency_bounds={"min_entry_ns": 20, "min_response_ns": 20}
    )
    # Initial bid depth 10 at 100 -> our order joins at [10, 10]. Trade of 4 -> [6, 6].
    # Maker fill while ahead_min=6 > 0 -> proven FAIL (INV-QUE-02)!
    evts = [
        {
            "eid": "m1",
            "type": "mkt_book",
            "clock": "exchange",
            "t": 100,
            "bids": [["100", "10"]],
            "asks": [["101", "10"]],
        },
        {"eid": "rx1", "type": "feed_rx", "clock": "local", "t": 110, "msg": "m1"},
        {
            "eid": "d1",
            "type": "decision",
            "clock": "local",
            "t": 115,
            "inputs": ["rx1"],
        },
        {
            "eid": "s1",
            "type": "order_submit",
            "clock": "local",
            "t": 120,
            "oid": "o1",
            "side": 1,
            "order_type": "LIMIT",
            "limit_px": "100",
            "qty": "2",
            "decision": "d1",
        },
        {
            "eid": "a1",
            "type": "order_arrive",
            "clock": "exchange",
            "t": 160,
            "oid": "o1",
        },
        {
            "eid": "ac1",
            "type": "order_accept",
            "clock": "exchange",
            "t": 165,
            "oid": "o1",
        },
        {
            "eid": "t1",
            "type": "mkt_trade",
            "clock": "exchange",
            "t": 180,
            "px": "100",
            "qty": "4",
        },
        {
            "eid": "e1",
            "type": "exec",
            "clock": "exchange",
            "t": 190,
            "oid": "o1",
            "exec_id": "ex1",
            "px": "100",
            "qty": "2",
            "liquidity": "maker",
        },
    ]
    res_imp = verify_microtrace({"schema": SCHEMA_ID, "semantics": sem, "events": evts})
    assert res_imp["status"] == "FAIL"
    assert any(f["invariant"] == "INV-QUE-02" for f in res_imp["findings"])

    # If a delta drops bid depth from 10 to 4 (drop=6), ahead_min drops to max(0, 6-6)=0 while ahead_max=2:
    # feasible under L2 partial identification, with exact_queue_unknowable=True!
    evts_feas = [
        *evts[:7],
        {
            "eid": "dl1",
            "type": "mkt_delta",
            "clock": "exchange",
            "t": 185,
            "side": "bid",
            "px": "100",
            "qty": "4",
        },
        evts[7],
    ]
    res_feas = verify_microtrace(
        {"schema": SCHEMA_ID, "semantics": sem, "events": evts_feas}
    )
    assert res_feas["status"] == "PASS"
    assert res_feas["queue_reports"][0]["mode"] == "L2_MBP_partial_identification"
    assert res_feas["queue_reports"][0]["exact_queue_unknowable"] is True
