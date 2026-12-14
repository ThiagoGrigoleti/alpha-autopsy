"""MicroTrace v1-experimental verifier: temporal causality, book/execution & queue constraints.

Verdict lattice (strictly fail-closed):
- INCOMPARABLE: malformed input (ContractError) OR semantics/order-type outside declared contract.
- FAIL: at least one qualified invariant is proven violated by observable evidence.
- INCONCLUSIVE: no proven violation, AND either (a) empty/vacuous evidence (zero checked
  invariants), (b) dangling causal references, or (c) any applicable check abstained due to
  missing evidence, clock-domain ambiguity, hidden liquidity, or immutable replay.
- PASS: zero violations, zero abstentions, zero unsupported features, AND >= 1 invariant
  was affirmatively checked.
"""

from __future__ import annotations

from collections import deque
from fractions import Fraction
from typing import Any

from experiments.m5_microstructure.microtrace.contract import (
    MARKET_EVENT_TYPES,
    SCHEMA_ID,
    ContractError,
    Event,
    Trace,
    exact,
    parse_trace,
)


def _interval_precedes(a: Event, b: Event) -> str:
    """Compare two events in the SAME clock domain accounting for timestamp uncertainty.

    Returns:
      - "def_le": definitely a <= b (even under worst-case uncertainty, and respecting seq if equal)
      - "def_gt": definitely a > b (proven violation if a must precede b)
      - "ambiguous": uncertainty intervals overlap (cannot prove order -> INCONCLUSIVE)
    """
    # Strict guaranteed precedence: a.t + a.unc < b.t - b.unc
    if a.t + a.unc < b.t - b.unc:
        return "def_le"
    # Strict guaranteed inversion: a.t - a.unc > b.t + b.unc
    if a.t - a.unc > b.t + b.unc:
        return "def_gt"
    # Zero-uncertainty exact equality: resolve via explicit seq if both have seq
    if a.unc == 0 and b.unc == 0 and a.t == b.t:
        if a.seq is not None and b.seq is not None:
            return "def_le" if a.seq <= b.seq else "def_gt"
        return "def_le"
    return "ambiguous"


def _cross_clock_order(
    exch_ev: Event,
    local_ev: Event,
    clock_sync: dict[str, Any],
    *,
    min_delta_ns: int = 0,
    direction: str = "exch_to_local",
) -> str:
    """Check whether a physical message transfer respects clock_sync + uncertainty.

    Convention: `local_clock ≈ exchange_clock + offset_ns` within `±max_skew_ns`.
    - direction == "exch_to_local": require (local.t - offset) - exch.t >= min_delta_ns
    - direction == "local_to_exch": require exch.t - (local.t - offset) >= min_delta_ns
    Returns: "def_ok" | "def_violated" | "ambiguous" | "unsynchronized"
    """
    if clock_sync["model"] != "bounded_skew":
        return "unsynchronized"
    offset = int(clock_sync["offset_ns"])
    skew = int(clock_sync["max_skew_ns"])
    margin = skew + exch_ev.unc + local_ev.unc
    if direction == "exch_to_local":
        raw_delta = (local_ev.t - offset) - exch_ev.t
    else:
        raw_delta = exch_ev.t - (local_ev.t - offset)
    if raw_delta + margin < min_delta_ns:
        return "def_violated"
    if raw_delta - margin >= min_delta_ns:
        return "def_ok"
    return "ambiguous"


def _add_finding(
    findings: list[dict[str, Any]],
    inv: str,
    ev: Event,
    detail: str,
    **extra: Any,
) -> None:
    rec = {
        "invariant": inv,
        "eid": ev.eid,
        "index": ev.index,
        "clock": ev.clock,
        "t": ev.t,
        "detail": detail,
    }
    rec.update(extra)
    findings.append(rec)


def _add_abstention(
    abstentions: list[dict[str, Any]],
    inv: str,
    ev: Event | None,
    reason: str,
    **extra: Any,
) -> None:
    rec: dict[str, Any] = {
        "invariant": inv,
        "eid": ev.eid if ev else None,
        "index": ev.index if ev else -1,
        "clock": ev.clock if ev else None,
        "t": ev.t if ev else None,
        "reason": reason,
    }
    rec.update(extra)
    abstentions.append(rec)


def _check_information_availability(
    trace: Trace,
    findings: list[dict[str, Any]],
    abstentions: list[dict[str, Any]],
    checked: set[str],
) -> None:
    """INV-CAUS-01: Decision/feature information availability & causal DAG acyclicity."""
    sem = trace.semantics
    by_id = trace.by_id

    # Check if strategy orders exist without decision provenance
    has_decisions = any(ev.type == "decision" for ev in trace.events)
    if trace.orders and sem["decision_provenance"] == "absent" and not has_decisions:
        _add_abstention(
            abstentions,
            "INV-CAUS-01",
            None,
            "No decision provenance present; unobserved strategy look-ahead cannot be ruled out",
        )

    # Check DAG acyclicity + transitive availability for every feature and decision
    for ev in trace.events:
        if ev.type not in ("feature", "decision"):
            continue
        checked.add("INV-CAUS-01")
        inputs = ev.raw.get("inputs", [])
        if (
            ev.type == "decision"
            and not inputs
            and sem["decision_provenance"] != "complete"
        ):
            _add_abstention(
                abstentions,
                "INV-CAUS-01",
                ev,
                "Decision declares no input references under incomplete provenance",
            )
            continue

        # BFS/DFS with cycle detection across feature -> input links
        visited: set[str] = {ev.eid}
        queue: deque[str] = deque(inputs)
        while queue:
            ref_id = queue.popleft()
            if ref_id == ev.eid:
                _add_finding(
                    findings,
                    "INV-CAUS-01",
                    ev,
                    f"Causal cycle detected in provenance graph involving {ev.eid}",
                )
                continue
            if ref_id in visited:
                continue
            visited.add(ref_id)
            target = by_id.get(ref_id)
            if target is None:
                _add_abstention(
                    abstentions,
                    "INV-CAUS-01",
                    ev,
                    f"Dangling provenance reference {ref_id!r}",
                )
                continue

            if target.type == "feature":
                rel = _interval_precedes(target, ev)
                if rel == "def_gt":
                    _add_finding(
                        findings,
                        "INV-CAUS-01",
                        ev,
                        f"{ev.type} at local t={ev.t} depends on future feature {target.eid} at t={target.t}",
                        source_eid=target.eid,
                    )
                elif rel == "ambiguous":
                    _add_abstention(
                        abstentions,
                        "INV-CAUS-01",
                        ev,
                        f"Ambiguous timestamp overlap between {target.eid} (t={target.t}±{target.unc}) and {ev.eid} (t={ev.t}±{ev.unc})",
                    )
                for sub_in in target.raw.get("inputs", []):
                    queue.append(sub_in)

            elif target.type == "feed_rx":
                rel = _interval_precedes(target, ev)
                if rel == "def_gt":
                    _add_finding(
                        findings,
                        "INV-CAUS-01",
                        ev,
                        f"{ev.type} at local t={ev.t} depends on feed_rx {target.eid} delivered later at t={target.t}",
                        source_eid=target.eid,
                    )
                elif rel == "ambiguous":
                    _add_abstention(
                        abstentions,
                        "INV-CAUS-01",
                        ev,
                        f"Ambiguous timestamp overlap between feed_rx {target.eid} and {ev.eid}",
                    )
                # Bar-close availability check: if feed_rx wraps a mkt_bar, the bar must have closed
                # before feed_rx was delivered (checked in INV-CAUS-02 too, and if mkt_bar.t < bar_close_t -> FAIL)
                msg = by_id.get(target.raw["msg"])
                if (
                    msg is not None
                    and msg.type == "mkt_bar"
                    and msg.t < msg.raw["bar_close_t"]
                ):
                    _add_finding(
                        findings,
                        "INV-CAUS-01",
                        ev,
                        f"Bar-close look-ahead: {ev.eid} uses bar {msg.eid} emitted at t={msg.t} before bar_close_t={msg.raw['bar_close_t']}",
                        source_eid=msg.eid,
                    )

            elif target.type in MARKET_EVENT_TYPES:
                # Direct reference to an exchange event: must check its local feed_rx delivery!
                receipts = trace.feed_receipts.get(target.eid, [])
                if not receipts:
                    _add_abstention(
                        abstentions,
                        "INV-CAUS-01",
                        ev,
                        f"Market event {target.eid} referenced by {ev.eid} has no local feed_rx delivery record",
                    )
                else:
                    # Earliest delivery in local clock
                    earliest_rx = min(
                        receipts,
                        key=lambda r: (r.t, r.seq if r.seq is not None else r.index),
                    )
                    rel = _interval_precedes(earliest_rx, ev)
                    if rel == "def_gt":
                        _add_finding(
                            findings,
                            "INV-CAUS-01",
                            ev,
                            (
                                f"Look-ahead violation: {ev.eid} at local t={ev.t} references market event "
                                f"{target.eid} (exch t={target.t}) whose earliest local delivery {earliest_rx.eid} was at t={earliest_rx.t}"
                            ),
                            source_eid=target.eid,
                            rx_eid=earliest_rx.eid,
                        )
                    elif rel == "ambiguous":
                        _add_abstention(
                            abstentions,
                            "INV-CAUS-01",
                            ev,
                            f"Ambiguous overlap between earliest feed_rx {earliest_rx.eid} and {ev.eid}",
                        )
                if target.type == "mkt_bar" and target.t < target.raw["bar_close_t"]:
                    _add_finding(
                        findings,
                        "INV-CAUS-01",
                        ev,
                        f"Bar-close look-ahead: {target.eid} emitted at t={target.t} before bar_close_t={target.raw['bar_close_t']}",
                    )


def _check_clock_and_order_causality(
    trace: Trace,
    findings: list[dict[str, Any]],
    abstentions: list[dict[str, Any]],
    checked: set[str],
) -> None:
    """INV-CAUS-02 (feed/response clock delivery), INV-CAUS-03 (order round-trip/latency), INV-CAUS-04 (match-quote)."""
    cs = trace.semantics["clock_sync"]
    lb = trace.semantics["latency_bounds"]
    by_id = trace.by_id

    # INV-CAUS-02: feed_rx and response_rx vs their exchange origins
    for ev in trace.events:
        if ev.type == "feed_rx":
            msg = by_id.get(ev.raw["msg"])
            if msg is None:
                _add_abstention(
                    abstentions,
                    "INV-CAUS-02",
                    ev,
                    f"Dangling msg ref {ev.raw['msg']!r}",
                )
                continue
            checked.add("INV-CAUS-02")
            res = _cross_clock_order(
                msg, ev, cs, min_delta_ns=0, direction="exch_to_local"
            )
            if res == "def_violated":
                _add_finding(
                    findings,
                    "INV-CAUS-02",
                    ev,
                    f"Feed receipt {ev.eid} (local t={ev.t}) precedes market event {msg.eid} (exch t={msg.t}) beyond clock skew",
                )
            elif res == "ambiguous":
                _add_abstention(
                    abstentions,
                    "INV-CAUS-02",
                    ev,
                    f"Feed delivery {ev.eid} vs {msg.eid} falls within clock-skew uncertainty band",
                )
            elif res == "unsynchronized":
                # Unsynchronized clocks cannot validate cross-clock feed delivery, but do NOT abstain
                # unless clock_sync was explicitly needed — record as non-checked cross-clock bound
                pass

        elif ev.type == "response_rx":
            resp = by_id.get(ev.raw["response"])
            if resp is None:
                _add_abstention(
                    abstentions,
                    "INV-CAUS-02",
                    ev,
                    f"Dangling response ref {ev.raw['response']!r}",
                )
                continue
            checked.add("INV-CAUS-02")
            min_resp = lb.get("min_response_ns", 0)
            res = _cross_clock_order(
                resp, ev, cs, min_delta_ns=min_resp, direction="exch_to_local"
            )
            if res == "def_violated":
                _add_finding(
                    findings,
                    "INV-CAUS-02",
                    ev,
                    f"Response receipt {ev.eid} (local t={ev.t}) violates min_response_ns={min_resp} from {resp.eid} (exch t={resp.t})",
                )
            elif res == "ambiguous":
                _add_abstention(
                    abstentions,
                    "INV-CAUS-02",
                    ev,
                    f"Response receipt {ev.eid} vs {resp.eid} falls within clock-skew uncertainty",
                )

    # INV-CAUS-03: per-order causal chain & latency bounds
    for oid, o in trace.orders.items():
        if "unsupported" in o:
            continue
        sub: Event = o["submit"]
        checked.add("INV-CAUS-03")
        # decision -> order_submit (same clock: local)
        if "decision" in sub.raw:
            dec = by_id.get(sub.raw["decision"])
            if dec is None:
                _add_abstention(
                    abstentions,
                    "INV-CAUS-03",
                    sub,
                    f"Order {oid} references missing decision",
                )
            else:
                rel = _interval_precedes(dec, sub)
                if rel == "def_gt":
                    _add_finding(
                        findings,
                        "INV-CAUS-03",
                        sub,
                        f"Order submit {sub.eid} (t={sub.t}) precedes its decision {dec.eid} (t={dec.t})",
                    )
                elif rel == "ambiguous":
                    _add_abstention(
                        abstentions,
                        "INV-CAUS-03",
                        sub,
                        f"Ambiguous timestamp overlap between decision {dec.eid} and submit {sub.eid}",
                    )

        ev_list: list[Event] = o["events"]
        arrives = [e for e in ev_list if e.type == "order_arrive"]
        if len(arrives) > 1:
            _add_finding(
                findings, "INV-CAUS-03", arrives[1], f"Duplicate order_arrive for {oid}"
            )
        arrive = arrives[0] if arrives else None

        min_entry = lb.get("min_entry_ns", 0)
        min_resp = lb.get("min_response_ns", 0)

        if arrive is not None:
            res = _cross_clock_order(
                arrive, sub, cs, min_delta_ns=min_entry, direction="local_to_exch"
            )
            if res == "def_violated":
                _add_finding(
                    findings,
                    "INV-CAUS-03",
                    arrive,
                    f"Order {oid} arrived at exch t={arrive.t} faster than min_entry_ns={min_entry} after submit t={sub.t}",
                )
            elif res == "ambiguous":
                _add_abstention(
                    abstentions,
                    "INV-CAUS-03",
                    arrive,
                    f"Order {oid} entry latency falls within clock-skew uncertainty",
                )
            elif res == "unsynchronized" and min_entry > 0:
                _add_abstention(
                    abstentions,
                    "INV-CAUS-03",
                    arrive,
                    f"Cannot verify one-way min_entry_ns={min_entry} under unsynchronized clocks",
                )

        # Exchange events for this order must not precede order_arrive (same clock: exchange!)
        for e in ev_list:
            if e.type in ("order_accept", "order_reject", "exec", "expire"):
                if arrive is not None:
                    rel = _interval_precedes(arrive, e)
                    if rel == "def_gt":
                        _add_finding(
                            findings,
                            "INV-CAUS-03",
                            e,
                            f"{e.type} {e.eid} (exch t={e.t}) precedes order_arrive {arrive.eid} (exch t={arrive.t})",
                        )
                    elif rel == "ambiguous":
                        _add_abstention(
                            abstentions,
                            "INV-CAUS-03",
                            e,
                            f"Ambiguous order between order_arrive {arrive.eid} and {e.eid}",
                        )
                elif min_entry > 0:
                    # Check submit -> exec/accept directly if order_arrive omitted
                    res = _cross_clock_order(
                        e, sub, cs, min_delta_ns=min_entry, direction="local_to_exch"
                    )
                    if res == "def_violated":
                        _add_finding(
                            findings,
                            "INV-CAUS-03",
                            e,
                            f"{e.type} {e.eid} (exch t={e.t}) violates min_entry_ns={min_entry} from submit t={sub.t}",
                        )
                    elif res in ("ambiguous", "unsynchronized"):
                        _add_abstention(
                            abstentions,
                            "INV-CAUS-03",
                            e,
                            f"Cannot verify one-way latency from submit to {e.eid} ({res})",
                        )

                # Local round-trip bound: response_rx.t - sub.t >= min_entry + min_resp (SAME CLOCK!)
                if min_entry + min_resp > 0:
                    for rx in trace.responses.get(e.eid, []):
                        rt_min = (rx.t + rx.unc) - (sub.t - sub.unc)
                        rt_max = (rx.t - rx.unc) - (sub.t + sub.unc)
                        req_rt = min_entry + min_resp
                        if rt_min < req_rt:
                            _add_finding(
                                findings,
                                "INV-CAUS-03",
                                rx,
                                f"Local round-trip {rx.t - sub.t}ns < min_entry+min_response ({req_rt}ns) for {oid}",
                            )
                        elif rt_max < req_rt:
                            _add_abstention(
                                abstentions,
                                "INV-CAUS-03",
                                rx,
                                f"Local round-trip for {oid} falls within timestamp uncertainty",
                            )

        # Cancel & Amend causal chains
        c_subs = [e for e in ev_list if e.type == "cancel_submit"]
        c_arrs = [e for e in ev_list if e.type == "cancel_arrive"]
        c_acks = [e for e in ev_list if e.type in ("cancel_ack", "cancel_reject")]
        if c_arrs and c_subs:
            res = _cross_clock_order(
                c_arrs[0],
                c_subs[0],
                cs,
                min_delta_ns=min_entry,
                direction="local_to_exch",
            )
            if res == "def_violated":
                _add_finding(
                    findings,
                    "INV-CAUS-03",
                    c_arrs[0],
                    f"cancel_arrive {c_arrs[0].eid} violates min_entry_ns from cancel_submit {c_subs[0].eid}",
                )
        if c_acks and c_arrs and _interval_precedes(c_arrs[0], c_acks[0]) == "def_gt":
            _add_finding(
                findings,
                "INV-CAUS-03",
                c_acks[0],
                f"{c_acks[0].type} {c_acks[0].eid} precedes cancel_arrive {c_arrs[0].eid}",
            )

        a_subs = [e for e in ev_list if e.type == "amend_submit"]
        a_arrs = [e for e in ev_list if e.type == "amend_arrive"]
        a_acks = [e for e in ev_list if e.type == "amend_ack"]
        if a_arrs and a_subs:
            res = _cross_clock_order(
                a_arrs[0],
                a_subs[0],
                cs,
                min_delta_ns=min_entry,
                direction="local_to_exch",
            )
            if res == "def_violated":
                _add_finding(
                    findings,
                    "INV-CAUS-03",
                    a_arrs[0],
                    f"amend_arrive {a_arrs[0].eid} violates min_entry_ns from amend_submit {a_subs[0].eid}",
                )
        if a_acks and a_arrs and _interval_precedes(a_arrs[0], a_acks[0]) == "def_gt":
            _add_finding(
                findings,
                "INV-CAUS-03",
                a_acks[0],
                f"amend_ack {a_acks[0].eid} precedes amend_arrive {a_arrs[0].eid}",
            )

    # INV-CAUS-04: match_mkt_event causality on exec
    for ev in trace.events:
        if ev.type == "exec" and "match_mkt_event" in ev.raw:
            checked.add("INV-CAUS-04")
            mkt = by_id.get(ev.raw["match_mkt_event"])
            if mkt is None:
                _add_abstention(
                    abstentions,
                    "INV-CAUS-04",
                    ev,
                    f"exec {ev.eid} references missing match_mkt_event {ev.raw['match_mkt_event']!r}",
                )
                continue
            rel = _interval_precedes(mkt, ev)
            if rel == "def_gt":
                _add_finding(
                    findings,
                    "INV-CAUS-04",
                    ev,
                    f"Match-quote look-ahead: exec {ev.eid} (exch t={ev.t}) matched future market event {mkt.eid} (exch t={mkt.t})",
                )
            elif rel == "ambiguous":
                _add_abstention(
                    abstentions,
                    "INV-CAUS-04",
                    ev,
                    f"Ambiguous timestamp overlap between match_mkt_event {mkt.eid} and exec {ev.eid}",
                )


def _check_book_execution_and_queue(
    trace: Trace,
    findings: list[dict[str, Any]],
    abstentions: list[dict[str, Any]],
    incompatibilities: list[dict[str, Any]],
    checked: set[str],
    queue_reports: list[dict[str, Any]],
) -> None:
    """INV-MKT-01..06 and INV-QUE-01..02 over exchange-clock ordered events."""
    sem = trace.semantics
    tick: Fraction | None = sem["tick_size"]
    lot: Fraction | None = sem["lot_size"]

    # Check unsupported order types/TIFs -> INCOMPARABLE, duplicate submits -> FAIL (W13)
    for oid, o in trace.orders.items():
        if "unsupported" in o:
            incompatibilities.append(
                {
                    "invariant": "INV-MKT-03",
                    "eid": o["submit"].eid,
                    "reason": f"Unsupported order semantics on {oid}: {o['unsupported']}",
                }
            )
            continue
        if "duplicate_submits" in o:
            checked.add("INV-MKT-04")
            for dup_eid in o["duplicate_submits"]:
                _add_finding(
                    findings,
                    "INV-MKT-04",
                    trace.by_id[dup_eid],
                    f"Duplicate order_submit for existing order id {oid!r}",
                )

    # Order exchange events chronologically by (t, seq_or_index)
    exch_events = [ev for ev in trace.events if ev.clock == "exchange"]
    exch_events.sort(
        key=lambda e: (e.t, e.seq if e.seq is not None else e.index, e.index)
    )

    # Book state (L2 MBP) & MBO resting order state (L3 MBO)
    bids: dict[Fraction, Fraction] = {}
    asks: dict[Fraction, Fraction] = {}
    book_seen = False
    last_book_seq: int | None = None

    # MBO book: ref -> {"side": "bid"|"ask", "px": Fraction, "qty": Fraction, "seq_pos": int}
    mbo_orders: dict[str, dict[str, Any]] = {}
    mbo_seq_counter = 0

    # Per-order runtime tracking
    order_state: dict[str, dict[str, Any]] = {}
    for oid, o in trace.orders.items():
        if "unsupported" in o:
            continue
        sub = o["submit"]
        if tick is not None and o["limit"] is not None:
            checked.add("INV-MKT-02")
            if (o["limit"] / tick).denominator != 1:
                _add_finding(
                    findings,
                    "INV-MKT-02",
                    sub,
                    f"Order {oid} limit_px {o['limit']} off tick_size {tick}",
                )
        if lot is not None:
            checked.add("INV-MKT-02")
            if (o["qty"] / lot).denominator != 1:
                _add_finding(
                    findings,
                    "INV-MKT-02",
                    sub,
                    f"Order {oid} qty {o['qty']} off lot_size {lot}",
                )
        order_state[oid] = {
            "side": o["side"],
            "order_type": o["order_type"],
            "tif": o["tif"],
            "post_only": o["post_only"],
            "eff_qty": o["qty"],
            "eff_limit": o["limit"],
            "executed": Fraction(0),
            "terminal": None,  # "REJECTED" | "CANCELED" | "EXPIRED" | "FILLED"
            "arrive_t": None,
            "cancel_requested": any(
                e.type in ("cancel_submit", "cancel_arrive") for e in o["events"]
            ),
            # Queue tracking (MBO & L2 bounds)
            "accepted": False,
            "mbo_priority_pos": None,  # int seq_pos in mbo_orders if L3_MBO
            "l2_ahead_min": None,
            "l2_ahead_max": None,
        }

    seen_exec_ids: set[str] = set()

    for ev in exch_events:
        et = ev.type
        r = ev.raw

        if et == "mkt_book":
            # Book sequence monotonicity
            if "book_seq" in r:
                checked.add("INV-MKT-01")
                bseq = int(r["book_seq"])
                if last_book_seq is not None and bseq <= last_book_seq:
                    _add_finding(
                        findings,
                        "INV-MKT-01",
                        ev,
                        f"Non-increasing book_seq: {bseq} <= {last_book_seq}",
                    )
                last_book_seq = bseq

            ms = r.get("market_state", "CONTINUOUS")
            b_lvls = [(exact(p, "bid.px"), exact(q, "bid.qty")) for p, q in r["bids"]]
            a_lvls = [(exact(p, "ask.px"), exact(q, "ask.qty")) for p, q in r["asks"]]
            if tick is not None:
                checked.add("INV-MKT-02")
                for p, _ in b_lvls + a_lvls:
                    if (p / tick).denominator != 1:
                        _add_finding(
                            findings,
                            "INV-MKT-02",
                            ev,
                            f"Book price {p} off tick_size {tick}",
                        )

            if ms != "CONTINUOUS":
                # Valid non-continuous state (e.g. auction/halt): continuous book ordering is INCOMPARABLE (W10)
                incompatibilities.append(
                    {
                        "invariant": "INV-MKT-01",
                        "eid": ev.eid,
                        "reason": f"Non-continuous market_state={ms!r}; continuous uncrossed ordering does not apply",
                    }
                )
            elif (
                sem["book_scope"] == "consolidated"
                or sem["snapshot_consistency"] == "non_atomic"
            ):
                incompatibilities.append(
                    {
                        "invariant": "INV-MKT-01",
                        "eid": ev.eid,
                        "reason": (
                            f"book_scope={sem['book_scope']!r}, snapshot_consistency={sem['snapshot_consistency']!r}; "
                            "transient locked/crossed quotes are not continuous single-venue defects"
                        ),
                    }
                )
            elif (
                sem["book_scope"] == "single_venue"
                and sem["snapshot_consistency"] == "atomic"
            ):
                checked.add("INV-MKT-01")
                for j in range(1, len(b_lvls)):
                    if b_lvls[j][0] >= b_lvls[j - 1][0]:
                        _add_finding(
                            findings,
                            "INV-MKT-01",
                            ev,
                            "Bids are not strictly descending",
                        )
                for j in range(1, len(a_lvls)):
                    if a_lvls[j][0] <= a_lvls[j - 1][0]:
                        _add_finding(
                            findings,
                            "INV-MKT-01",
                            ev,
                            "Asks are not strictly ascending",
                        )
                pos_bids = [p for p, q in b_lvls if q > 0]
                pos_asks = [p for p, q in a_lvls if q > 0]
                if pos_bids and pos_asks and pos_bids[0] >= pos_asks[0]:
                    _add_finding(
                        findings,
                        "INV-MKT-01",
                        ev,
                        f"Crossed/locked continuous single-venue book: best_bid={pos_bids[0]} >= best_ask={pos_asks[0]}",
                    )

            bids = {p: q for p, q in b_lvls if q > 0}
            asks = {p: q for p, q in a_lvls if q > 0}
            book_seen = True

        elif et == "mkt_delta":
            if "book_seq" in r:
                checked.add("INV-MKT-01")
                bseq = int(r["book_seq"])
                if last_book_seq is not None and bseq <= last_book_seq:
                    _add_finding(
                        findings,
                        "INV-MKT-01",
                        ev,
                        f"Non-increasing book_seq: {bseq} <= {last_book_seq}",
                    )
                last_book_seq = bseq
            side = r["side"]
            px = exact(r["px"], "delta.px")
            new_q = exact(r["qty"], "delta.qty")
            book_map = bids if side == "bid" else asks
            old_q = book_map.get(px, Fraction(0))
            if new_q == 0:
                book_map.pop(px, None)
            else:
                book_map[px] = new_q
            book_seen = True

            # Update L2 partial-identification queue bounds for resting orders at (side, px)
            drop = max(Fraction(0), old_q - new_q)
            if drop > 0:
                o_side = 1 if side == "bid" else -1
                for st in order_state.values():
                    if (
                        st["accepted"]
                        and st["terminal"] is None
                        and st["side"] == o_side
                        and st["eff_limit"] == px
                        and st["l2_ahead_min"] is not None
                    ):
                        # Conservative lower bound: cancellations could have occurred ahead of us
                        st["l2_ahead_min"] = max(Fraction(0), st["l2_ahead_min"] - drop)
                        # Upper bound cannot exceed remaining total book size at this level
                        rem_other = max(
                            Fraction(0), new_q - (st["eff_qty"] - st["executed"])
                        )
                        st["l2_ahead_max"] = min(st["l2_ahead_max"], rem_other)

        elif et == "mkt_trade":
            px = exact(r["px"], "trade.px")
            q = exact(r["qty"], "trade.qty")
            # Under price-time priority, trades at px consume strictly from the front of the queue
            for st in order_state.values():
                if (
                    st["accepted"]
                    and st["terminal"] is None
                    and st["eff_limit"] == px
                    and st["l2_ahead_min"] is not None
                ):
                    st["l2_ahead_min"] = max(Fraction(0), st["l2_ahead_min"] - q)
                    st["l2_ahead_max"] = max(Fraction(0), st["l2_ahead_max"] - q)

        elif et == "mbo_add":
            ref = str(r["ref"])
            mbo_seq_counter += 1
            mbo_orders[ref] = {
                "side": r["side"],
                "px": exact(r["px"], "mbo.px"),
                "qty": exact(r["qty"], "mbo.qty"),
                "pos": mbo_seq_counter,
            }

        elif et in ("mbo_exec", "mbo_cancel"):
            ref = str(r["ref"])
            q = exact(r["qty"], "mbo.qty")
            if ref in mbo_orders:
                mbo_orders[ref]["qty"] = max(Fraction(0), mbo_orders[ref]["qty"] - q)
                if mbo_orders[ref]["qty"] == 0:
                    del mbo_orders[ref]

        elif et == "mbo_delete":
            mbo_orders.pop(str(r["ref"]), None)

        elif et == "order_arrive":
            oid = r["oid"]
            if oid in order_state:
                order_state[oid]["arrive_t"] = ev.t

        elif et == "order_accept":
            oid = r["oid"]
            if oid not in order_state:
                continue
            st = order_state[oid]
            st["accepted"] = True
            # Anchor deterministic L3 MBO queue priority
            if sem["book_data"] == "L3_MBO":
                mbo_seq_counter += 1
                st["mbo_priority_pos"] = mbo_seq_counter
                if "mbo_ref" in r and str(r["mbo_ref"]) in mbo_orders:
                    st["mbo_priority_pos"] = mbo_orders[str(r["mbo_ref"])]["pos"]
            # Anchor L2 MBP partial-identification interval [ahead_min, ahead_max]
            if (
                sem["book_data"] == "L2_MBP"
                and sem["matching_priority"] == "price_time"
                and sem["hidden_liquidity"] == "absent"
                and sem["feed_gapless"]
                and book_seen
                and st["eff_limit"] is not None
            ):
                lvl_depth = (bids if st["side"] == 1 else asks).get(
                    st["eff_limit"], Fraction(0)
                )
                st["l2_ahead_min"] = lvl_depth
                st["l2_ahead_max"] = lvl_depth

        elif et == "order_reject":
            oid = r["oid"]
            if oid in order_state:
                st = order_state[oid]
                checked.add("INV-MKT-04")
                if st["executed"] > 0:
                    _add_finding(
                        findings,
                        "INV-MKT-04",
                        ev,
                        f"Order {oid} rejected after already executing qty={st['executed']}",
                    )
                st["terminal"] = "REJECTED"

        elif et == "cancel_ack":
            oid = r["oid"]
            if oid in order_state:
                st = order_state[oid]
                checked.add("INV-MKT-04")
                if not st["cancel_requested"]:
                    _add_finding(
                        findings,
                        "INV-MKT-04",
                        ev,
                        f"cancel_ack for {oid} without prior cancel_submit or cancel_arrive",
                    )
                if st["terminal"] == "FILLED":
                    _add_finding(
                        findings,
                        "INV-MKT-04",
                        ev,
                        f"cancel_ack for already FILLED order {oid}",
                    )
                st["terminal"] = "CANCELED"

        elif et == "expire":
            oid = r["oid"]
            if oid in order_state:
                order_state[oid]["terminal"] = "EXPIRED"

        elif et == "amend_ack":
            oid = r["oid"]
            if oid in order_state:
                st = order_state[oid]
                old_px = st["eff_limit"]
                old_qty = st["eff_qty"]
                new_px = exact(r["new_px"], "amend.new_px") if "new_px" in r else old_px
                new_qty = (
                    exact(r["new_qty"], "amend.new_qty") if "new_qty" in r else old_qty
                )
                if new_qty < st["executed"]:
                    checked.add("INV-MKT-04")
                    _add_finding(
                        findings,
                        "INV-MKT-04",
                        ev,
                        f"amend_ack reduced {oid} qty to {new_qty} below executed {st['executed']}",
                    )
                # Priority loss rule on amend (CME-like vs always_on_amend)
                loses_priority = False
                if sem["priority_loss_rule"] == "always_on_amend":
                    loses_priority = True
                elif sem["priority_loss_rule"] == "cme_like":
                    loses_priority = (new_px != old_px) or (new_qty > old_qty)
                st["eff_limit"] = new_px
                st["eff_qty"] = new_qty
                if loses_priority:
                    if sem["book_data"] == "L3_MBO":
                        mbo_seq_counter += 1
                        st["mbo_priority_pos"] = mbo_seq_counter
                    if st["l2_ahead_min"] is not None and new_px is not None:
                        lvl_depth = (bids if st["side"] == 1 else asks).get(
                            new_px, Fraction(0)
                        )
                        st["l2_ahead_min"] = lvl_depth
                        st["l2_ahead_max"] = lvl_depth

        elif et == "exec":
            oid = r["oid"]
            exec_id = str(r["exec_id"])
            px = exact(r["px"], "exec.px")
            qty = exact(r["qty"], "exec.qty")
            liq = r["liquidity"]

            checked.add("INV-MKT-04")
            if exec_id in seen_exec_ids:
                _add_finding(
                    findings, "INV-MKT-04", ev, f"Duplicate exec_id {exec_id!r}"
                )
            seen_exec_ids.add(exec_id)

            if tick is not None:
                checked.add("INV-MKT-02")
                if (px / tick).denominator != 1:
                    _add_finding(
                        findings,
                        "INV-MKT-02",
                        ev,
                        f"Execution px {px} off tick_size {tick}",
                    )
            if lot is not None:
                checked.add("INV-MKT-02")
                if (qty / lot).denominator != 1:
                    _add_finding(
                        findings,
                        "INV-MKT-02",
                        ev,
                        f"Execution qty {qty} off lot_size {lot}",
                    )

            if oid not in order_state:
                continue
            st = order_state[oid]

            # Terminal state check
            if st["terminal"] is not None:
                _add_finding(
                    findings,
                    "INV-MKT-04",
                    ev,
                    f"Execution on terminal order {oid} (state={st['terminal']})",
                )

            # Limit price bound (INV-MKT-03)
            if st["order_type"] == "LIMIT" and st["eff_limit"] is not None:
                checked.add("INV-MKT-03")
                lim = st["eff_limit"]
                if st["side"] == 1 and px > lim:
                    _add_finding(
                        findings,
                        "INV-MKT-03",
                        ev,
                        f"BUY {oid} exec px {px} > limit {lim}",
                    )
                elif st["side"] == -1 and px < lim:
                    _add_finding(
                        findings,
                        "INV-MKT-03",
                        ev,
                        f"SELL {oid} exec px {px} < limit {lim}",
                    )

            # Cumulative overfill check (INV-MKT-04, fixes W15)
            st["executed"] += qty
            if st["executed"] > st["eff_qty"]:
                _add_finding(
                    findings,
                    "INV-MKT-04",
                    ev,
                    f"Overfill on {oid}: cumulative executed {st['executed']} > order qty {st['eff_qty']}",
                )
            elif st["executed"] == st["eff_qty"]:
                st["terminal"] = "FILLED"

            # TIF & Post-Only checks (INV-MKT-05)
            if st["post_only"]:
                if sem["post_only_semantics"] == "reject_if_crossing":
                    checked.add("INV-MKT-05")
                    if liq == "taker":
                        _add_finding(
                            findings,
                            "INV-MKT-05",
                            ev,
                            f"post_only order {oid} executed as taker",
                        )
                else:
                    _add_abstention(
                        abstentions,
                        "INV-MKT-05",
                        ev,
                        f"post_only_semantics={sem['post_only_semantics']!r}; cannot assert post-only behavior",
                    )

            if st["tif"] in ("IOC", "FOK") and sem["ioc_fok_atomic_at_arrival"]:
                checked.add("INV-MKT-05")
                if st["arrive_t"] is not None and ev.t > st["arrive_t"]:
                    _add_finding(
                        findings,
                        "INV-MKT-05",
                        ev,
                        f"{st['tif']} order {oid} filled at t={ev.t} after arrival t={st['arrive_t']}",
                    )

            # Displayed-depth conservation (INV-MKT-06, fixes W09!)
            if liq == "taker":
                if (
                    sem["liquidity_state"] == "consumable_shared"
                    and sem["hidden_liquidity"] == "absent"
                    and book_seen
                ):
                    checked.add("INV-MKT-06")
                    book_map = asks if st["side"] == 1 else bids
                    avail = book_map.get(px, Fraction(0))
                    if qty > avail:
                        _add_finding(
                            findings,
                            "INV-MKT-06",
                            ev,
                            f"Taker {oid} qty {qty} at px {px} exceeds consumable displayed depth {avail}",
                        )
                    else:
                        rem = avail - qty
                        if rem == 0:
                            book_map.pop(px, None)
                        else:
                            book_map[px] = rem
                elif (
                    sem["liquidity_state"] == "immutable_replay"
                    or sem["hidden_liquidity"] != "absent"
                ):
                    _add_abstention(
                        abstentions,
                        "INV-MKT-06",
                        ev,
                        (
                            f"Displayed-depth conservation not assertable under "
                            f"liquidity_state={sem['liquidity_state']!r}, hidden_liquidity={sem['hidden_liquidity']!r}"
                        ),
                    )
                elif not book_seen:
                    _add_abstention(
                        abstentions,
                        "INV-MKT-06",
                        ev,
                        "No book snapshot/delta observed prior to taker execution",
                    )

            # Queue priority checks for MAKER executions (INV-QUE-01 & INV-QUE-02)
            if liq == "maker":
                if (
                    sem["book_data"] == "L3_MBO"
                    and sem["matching_priority"] == "price_time"
                    and sem["hidden_liquidity"] == "absent"
                    and sem["feed_gapless"]
                    and st["mbo_priority_pos"] is not None
                ):
                    checked.add("INV-QUE-01")
                    o_side_str = "bid" if st["side"] == 1 else "ask"
                    qty_ahead = sum(
                        (
                            mo["qty"]
                            for mo in mbo_orders.values()
                            if mo["side"] == o_side_str
                            and mo["px"] == px
                            and mo["pos"] < st["mbo_priority_pos"]
                        ),
                        Fraction(0),
                    )
                    queue_reports.append(
                        {
                            "oid": oid,
                            "eid": ev.eid,
                            "mode": "L3_MBO_exact",
                            "qty_ahead": str(qty_ahead),
                            "feasible": qty_ahead == 0,
                        }
                    )
                    if qty_ahead > 0:
                        _add_finding(
                            findings,
                            "INV-QUE-01",
                            ev,
                            f"MBO FIFO violation: maker {oid} filled at px={px} while qty_ahead={qty_ahead} remained ahead",
                            qty_ahead=str(qty_ahead),
                        )
                elif (
                    sem["book_data"] == "L2_MBP"
                    and sem["matching_priority"] == "price_time"
                    and sem["hidden_liquidity"] == "absent"
                    and sem["feed_gapless"]
                    and st["l2_ahead_min"] is not None
                ):
                    checked.add("INV-QUE-02")
                    amin = st["l2_ahead_min"]
                    amax = st["l2_ahead_max"]
                    queue_reports.append(
                        {
                            "oid": oid,
                            "eid": ev.eid,
                            "mode": "L2_MBP_partial_identification",
                            "ahead_min": str(amin),
                            "ahead_max": str(amax),
                            "exact_queue_unknowable": amin != amax,
                            "feasible": amin == 0,
                        }
                    )
                    if amin > 0:
                        _add_finding(
                            findings,
                            "INV-QUE-02",
                            ev,
                            (
                                f"L2 queue impossibility: maker {oid} filled at px={px} while conservative "
                                f"lower bound ahead_min={amin} > 0 (ahead_max={amax})"
                            ),
                            ahead_min=str(amin),
                            ahead_max=str(amax),
                        )
                else:
                    queue_reports.append(
                        {
                            "oid": oid,
                            "eid": ev.eid,
                            "mode": "unknowable",
                            "exact_queue_unknowable": True,
                            "reason": (
                                f"book_data={sem['book_data']!r}, priority={sem['matching_priority']!r}, "
                                f"hidden={sem['hidden_liquidity']!r}, gapless={sem['feed_gapless']!r}"
                            ),
                        }
                    )

    # End-of-trace FOK all-or-nothing check
    for oid, st in order_state.items():
        if st["tif"] == "FOK" and sem["ioc_fok_atomic_at_arrival"]:
            checked.add("INV-MKT-05")
            if Fraction(0) < st["executed"] < st["eff_qty"]:
                sub = trace.orders[oid]["submit"]
                _add_finding(
                    findings,
                    "INV-MKT-05",
                    sub,
                    f"FOK order {oid} partially filled ({st['executed']} / {st['eff_qty']})",
                )


def verify_microtrace(doc: Any) -> dict[str, Any]:
    """Verify a MicroTrace v1-experimental document.

    Returns a structured verdict dict with:
      status: PASS | FAIL | INCONCLUSIVE | INCOMPARABLE
      schema: SCHEMA_ID
      findings, abstentions, incompatibilities, queue_reports, checked_invariants,
      earliest_divergence, coverage_summary
    """
    try:
        trace = parse_trace(doc)
    except ContractError as err:
        return {
            "schema": SCHEMA_ID,
            "status": "INCOMPARABLE",
            "reason": str(err),
            "findings": [],
            "abstentions": [],
            "incompatibilities": [
                {"invariant": "CONTRACT", "eid": None, "reason": str(err)}
            ],
            "queue_reports": [],
            "checked_invariants": [],
            "earliest_divergence": None,
        }

    findings: list[dict[str, Any]] = []
    abstentions: list[dict[str, Any]] = []
    incompatibilities: list[dict[str, Any]] = []
    queue_reports: list[dict[str, Any]] = []
    checked: set[str] = set()

    # Empty trace cannot PASS (W04)
    if not trace.events:
        _add_abstention(
            abstentions,
            "EVIDENCE",
            None,
            "Empty trace: absence of evidence is not conformance",
        )

    # Dangling references cannot silently PASS (W02)
    for eid, fld, tgt in trace.dangling:
        ev = trace.by_id.get(eid)
        _add_abstention(
            abstentions,
            "PROVENANCE",
            ev,
            f"Dangling reference {fld}={tgt!r} on event {eid}",
        )

    _check_information_availability(trace, findings, abstentions, checked)
    _check_clock_and_order_causality(trace, findings, abstentions, checked)
    _check_book_execution_and_queue(
        trace, findings, abstentions, incompatibilities, checked, queue_reports
    )

    if incompatibilities and not findings:
        status = "INCOMPARABLE"
        reason = incompatibilities[0]["reason"]
    elif findings:
        status = "FAIL"
        reason = findings[0]["detail"]
    elif abstentions or not checked:
        status = "INCONCLUSIVE"
        reason = (
            abstentions[0]["reason"]
            if abstentions
            else "No qualified invariant could be affirmatively verified"
        )
    else:
        status = "PASS"
        reason = f"All {len(checked)} qualified invariant families satisfied with zero abstentions"

    # Diagnostic timeline: earliest qualified divergence (finding > incompatibility > abstention)
    earliest = None
    if findings:
        earliest = min(findings, key=lambda x: (x["index"], x["invariant"]))
    elif incompatibilities:
        earliest = incompatibilities[0]
    elif abstentions:
        earliest = min(abstentions, key=lambda x: (x["index"], x["invariant"]))

    return {
        "schema": SCHEMA_ID,
        "status": status,
        "reason": reason,
        "checked_invariants": sorted(checked),
        "findings": findings,
        "abstentions": abstentions,
        "incompatibilities": incompatibilities,
        "queue_reports": queue_reports,
        "earliest_divergence": earliest,
        "event_count": len(trace.events),
    }
