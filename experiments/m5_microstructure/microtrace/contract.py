"""MicroTrace v1-experimental contract parsing and strict evidence validation.

Design rules (from the M5.0 audit):
- Timestamps are strict Python ints (bool/float/str rejected) -> W06/W07.
- Prices and quantities are exact decimal/rational strings or ints; bool/float rejected.
- Quantities must be > 0 (orders/executions) -> W08/W18; book level qty must be >= 0.
- Every event carries an explicit clock domain; no timestamp is ever defaulted -> W16.
- Unknown event types are contract violations, never ignored -> W05.
- Event ids are unique; order ids are unique per submit -> W13.
- Dangling references are recorded (not fatal): they make dependent checks INCONCLUSIVE.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from fractions import Fraction
from typing import Any

SCHEMA_ID = "rift.microtrace/1-experimental"

CLOCK_DOMAINS = ("exchange", "local")

# event type -> (required clock domain, required fields)
EVENT_SPECS: dict[str, tuple[str, tuple[str, ...]]] = {
    "mkt_book": ("exchange", ("bids", "asks")),
    "mkt_delta": ("exchange", ("side", "px", "qty")),
    "mkt_trade": ("exchange", ("px", "qty")),
    "mkt_bar": ("exchange", ("bar_open_t", "bar_close_t")),
    "mbo_add": ("exchange", ("ref", "side", "px", "qty")),
    "mbo_exec": ("exchange", ("ref", "qty")),
    "mbo_cancel": ("exchange", ("ref", "qty")),
    "mbo_delete": ("exchange", ("ref",)),
    "feed_rx": ("local", ("msg",)),
    "feature": ("local", ("inputs",)),
    "decision": ("local", ()),
    "order_submit": ("local", ("oid", "side", "order_type", "qty")),
    "order_arrive": ("exchange", ("oid",)),
    "order_accept": ("exchange", ("oid",)),
    "order_reject": ("exchange", ("oid",)),
    "exec": ("exchange", ("oid", "exec_id", "px", "qty", "liquidity")),
    "expire": ("exchange", ("oid",)),
    "cancel_submit": ("local", ("oid",)),
    "cancel_arrive": ("exchange", ("oid",)),
    "cancel_ack": ("exchange", ("oid",)),
    "cancel_reject": ("exchange", ("oid",)),
    "amend_submit": ("local", ("oid",)),
    "amend_arrive": ("exchange", ("oid",)),
    "amend_ack": ("exchange", ("oid",)),
    "response_rx": ("local", ("response",)),
}

MARKET_EVENT_TYPES = frozenset(
    {
        "mkt_book",
        "mkt_delta",
        "mkt_trade",
        "mkt_bar",
        "mbo_add",
        "mbo_exec",
        "mbo_cancel",
        "mbo_delete",
    }
)
ORDER_TYPES = frozenset({"LIMIT", "MARKET"})
TIFS = frozenset({"GTC", "IOC", "FOK"})

_EXACT_RE = re.compile(r"^[+-]?(\d+(\.\d+)?|\d+/\d+)$")

SEMANTIC_DEFAULTS: dict[str, Any] = {
    # How simulated orders relate to market liquidity.
    "market_model": "unknown",  # historical_replay | interactive_exchange | unknown
    "liquidity_state": "unknown",  # immutable_replay | consumable_shared | unknown
    "book_data": "unknown",  # L1 | L2_MBP | L3_MBO | unknown
    "book_depth": "unknown",  # full | top_n | unknown
    "book_scope": "unknown",  # single_venue | consolidated | unknown
    "snapshot_consistency": "unknown",  # atomic | non_atomic | unknown
    "hidden_liquidity": "unknown",  # absent | possible | unknown
    "matching_priority": "unknown",  # price_time | pro_rata | unknown
    "priority_loss_rule": "unknown",  # cme_like | always_on_amend | unknown
    "ioc_fok_atomic_at_arrival": False,
    "post_only_semantics": "unknown",  # reject_if_crossing | unknown
    "feed_gapless": False,
    "decision_provenance": "absent",  # complete | partial | absent
    "tick_size": None,
    "lot_size": None,
    "clock_sync": {
        "model": "unsynchronized"
    },  # or bounded_skew{max_skew_ns, offset_ns}
    "latency_bounds": {},  # min_entry_ns, min_response_ns (local round-trip bound)
}

ENUM_SEMANTICS: dict[str, frozenset[str]] = {
    "market_model": frozenset({"historical_replay", "interactive_exchange", "unknown"}),
    "liquidity_state": frozenset({"immutable_replay", "consumable_shared", "unknown"}),
    "book_data": frozenset({"L1", "L2_MBP", "L3_MBO", "unknown"}),
    "book_depth": frozenset({"full", "top_n", "unknown"}),
    "book_scope": frozenset({"single_venue", "consolidated", "unknown"}),
    "snapshot_consistency": frozenset({"atomic", "non_atomic", "unknown"}),
    "hidden_liquidity": frozenset({"absent", "possible", "unknown"}),
    "matching_priority": frozenset({"price_time", "pro_rata", "unknown"}),
    "priority_loss_rule": frozenset({"cme_like", "always_on_amend", "unknown"}),
    "post_only_semantics": frozenset({"reject_if_crossing", "unknown"}),
    "decision_provenance": frozenset({"complete", "partial", "absent"}),
}


class ContractError(ValueError):
    """Raised for malformed MicroTrace evidence (maps to INCOMPARABLE)."""


def exact(val: Any, what: str) -> Fraction:
    """Parse an exact number; reject bool/float/non-canonical strings."""
    if isinstance(val, bool | float):
        raise ContractError(f"{what}: non-exact numeric literal {val!r}")
    if isinstance(val, int):
        return Fraction(val)
    if isinstance(val, str) and _EXACT_RE.match(val):
        out = Fraction(val)
        if "/" in val and Fraction(val.split("/")[1]) == 0:
            raise ContractError(f"{what}: zero denominator")
        return out
    raise ContractError(f"{what}: invalid exact number {val!r}")


def strict_int(val: Any, what: str, *, minimum: int | None = None) -> int:
    if isinstance(val, bool) or not isinstance(val, int):
        raise ContractError(
            f"{what}: timestamp/sequence must be a strict int, got {val!r}"
        )
    if minimum is not None and val < minimum:
        raise ContractError(f"{what}: must be >= {minimum}, got {val}")
    return val


@dataclass
class Event:
    index: int
    eid: str
    type: str
    clock: str
    t: int
    unc: int
    seq: int | None
    raw: dict[str, Any]

    def get(self, key: str, default: Any = None) -> Any:
        return self.raw.get(key, default)


@dataclass
class Trace:
    semantics: dict[str, Any]
    events: list[Event]
    by_id: dict[str, Event]
    dangling: list[tuple[str, str, str]] = field(
        default_factory=list
    )  # (eid, field, target)
    feed_receipts: dict[str, list[Event]] = field(
        default_factory=dict
    )  # msg eid -> receipts
    responses: dict[str, list[Event]] = field(
        default_factory=dict
    )  # response eid -> rx
    orders: dict[str, dict[str, Any]] = field(default_factory=dict)


def _parse_semantics(raw: Any) -> dict[str, Any]:
    if raw is None:
        raw = {}
    if not isinstance(raw, dict):
        raise ContractError("semantics must be an object")
    unknown = set(raw) - set(SEMANTIC_DEFAULTS)
    if unknown:
        raise ContractError(f"unknown semantics keys: {sorted(unknown)}")
    sem = dict(SEMANTIC_DEFAULTS)
    sem.update(raw)
    for key, allowed in ENUM_SEMANTICS.items():
        if sem[key] not in allowed:
            raise ContractError(
                f"semantics.{key}={sem[key]!r} not in {sorted(allowed)}"
            )
    if not isinstance(sem["ioc_fok_atomic_at_arrival"], bool):
        raise ContractError("semantics.ioc_fok_atomic_at_arrival must be bool")
    if not isinstance(sem["feed_gapless"], bool):
        raise ContractError("semantics.feed_gapless must be bool")
    for key in ("tick_size", "lot_size"):
        if sem[key] is not None:
            v = exact(sem[key], f"semantics.{key}")
            if v <= 0:
                raise ContractError(f"semantics.{key} must be > 0")
            sem[key] = v
    cs = sem["clock_sync"]
    if not isinstance(cs, dict) or cs.get("model") not in (
        "unsynchronized",
        "bounded_skew",
    ):
        raise ContractError(
            "semantics.clock_sync.model must be unsynchronized|bounded_skew"
        )
    if cs["model"] == "bounded_skew":
        cs = {
            "model": "bounded_skew",
            "max_skew_ns": strict_int(
                cs.get("max_skew_ns"), "clock_sync.max_skew_ns", minimum=0
            ),
            "offset_ns": strict_int(cs.get("offset_ns", 0), "clock_sync.offset_ns"),
        }
    sem["clock_sync"] = cs
    lb = sem["latency_bounds"]
    if not isinstance(lb, dict) or set(lb) - {"min_entry_ns", "min_response_ns"}:
        raise ContractError(
            "semantics.latency_bounds keys: min_entry_ns, min_response_ns"
        )
    sem["latency_bounds"] = {
        k: strict_int(v, f"latency_bounds.{k}", minimum=0) for k, v in lb.items()
    }
    return sem


def _check_px(trace_sem: dict[str, Any], px: Fraction, what: str) -> None:
    tick = trace_sem["tick_size"]
    if px <= 0:
        raise ContractError(f"{what}: price must be > 0")
    if tick is not None and (px / tick).denominator != 1:
        # Off-grid prices are evidence of a defect, not malformed input: flagged later.
        pass


def parse_trace(doc: Any) -> Trace:
    """Validate and index a MicroTrace document. Raises ContractError if malformed."""
    if not isinstance(doc, dict):
        raise ContractError("MicroTrace document must be an object")
    if doc.get("schema") != SCHEMA_ID:
        raise ContractError(f"schema must be {SCHEMA_ID!r}")
    sem = _parse_semantics(doc.get("semantics"))
    raw_events = doc.get("events")
    if not isinstance(raw_events, list):
        raise ContractError("events must be a list")

    events: list[Event] = []
    by_id: dict[str, Event] = {}
    for i, rec in enumerate(raw_events):
        if not isinstance(rec, dict):
            raise ContractError(f"event[{i}] must be an object")
        etype = rec.get("type")
        if etype not in EVENT_SPECS:
            raise ContractError(f"event[{i}]: unknown event type {etype!r}")
        want_clock, required = EVENT_SPECS[etype]
        eid = rec.get("eid")
        if not isinstance(eid, str) or not eid:
            raise ContractError(f"event[{i}]: eid must be a non-empty string")
        if eid in by_id:
            raise ContractError(f"event[{i}]: duplicate eid {eid!r}")
        clock = rec.get("clock")
        if clock not in CLOCK_DOMAINS:
            raise ContractError(f"event {eid}: clock must be one of {CLOCK_DOMAINS}")
        if clock != want_clock:
            raise ContractError(f"event {eid}: {etype} must use clock {want_clock!r}")
        if "t" not in rec:
            raise ContractError(f"event {eid}: missing timestamp 't'")
        t = strict_int(rec["t"], f"event {eid}.t", minimum=0)
        unc = strict_int(rec.get("t_unc", 0), f"event {eid}.t_unc", minimum=0)
        seq = rec.get("seq")
        if seq is not None:
            seq = strict_int(seq, f"event {eid}.seq", minimum=0)
        for fld in required:
            if fld not in rec:
                raise ContractError(f"event {eid}: {etype} missing field {fld!r}")
        ev = Event(i, eid, etype, clock, t, unc, seq, rec)
        events.append(ev)
        by_id[eid] = ev

    # Per-domain sequence numbers must be unique when present.
    seen_seq: dict[tuple[str, int], str] = {}
    for ev in events:
        if ev.seq is not None:
            key = (ev.clock, ev.seq)
            if key in seen_seq:
                raise ContractError(
                    f"event {ev.eid}: duplicate seq {ev.seq} in clock {ev.clock}"
                )
            seen_seq[key] = ev.eid

    trace = Trace(semantics=sem, events=events, by_id=by_id)

    def _ref(
        ev: Event, fld: str, target: Any, want_types: frozenset[str] | None
    ) -> None:
        if not isinstance(target, str):
            raise ContractError(f"event {ev.eid}: {fld} must be an eid string")
        tgt = by_id.get(target)
        if tgt is None:
            trace.dangling.append((ev.eid, fld, target))
            return
        if want_types is not None and tgt.type not in want_types:
            raise ContractError(
                f"event {ev.eid}: {fld} -> {target} has type {tgt.type}, expected {sorted(want_types)}"
            )

    for ev in events:
        r = ev.raw
        et = ev.type
        if et in ("mkt_delta", "mkt_trade", "mbo_add", "exec"):
            px = exact(r["px"], f"{ev.eid}.px")
            _check_px(sem, px, ev.eid)
        if et == "mkt_book":
            for side in ("bids", "asks"):
                lv = r[side]
                if not isinstance(lv, list):
                    raise ContractError(f"{ev.eid}.{side} must be a list of [px, qty]")
                for j, lvl in enumerate(lv):
                    if not (isinstance(lvl, list) and len(lvl) == 2):
                        raise ContractError(f"{ev.eid}.{side}[{j}] must be [px, qty]")
                    px = exact(lvl[0], f"{ev.eid}.{side}[{j}].px")
                    q = exact(lvl[1], f"{ev.eid}.{side}[{j}].qty")
                    _check_px(sem, px, ev.eid)
                    if q < 0:
                        raise ContractError(f"{ev.eid}.{side}[{j}]: negative level qty")
            ms = r.get("market_state", "CONTINUOUS")
            if ms not in ("CONTINUOUS", "AUCTION", "HALT"):
                raise ContractError(f"{ev.eid}: invalid market_state {ms!r}")
            if "book_seq" in r:
                strict_int(r["book_seq"], f"{ev.eid}.book_seq", minimum=0)
        if et == "mkt_bar":
            bo = strict_int(r["bar_open_t"], f"{ev.eid}.bar_open_t", minimum=0)
            bc = strict_int(r["bar_close_t"], f"{ev.eid}.bar_close_t", minimum=0)
            if bc < bo:
                raise ContractError(f"{ev.eid}: bar_close_t ({bc}) < bar_open_t ({bo})")
        if et == "mkt_delta":
            if r["side"] not in ("bid", "ask"):
                raise ContractError(f"{ev.eid}: side must be bid|ask")
            if exact(r["qty"], f"{ev.eid}.qty") < 0:
                raise ContractError(f"{ev.eid}: negative level qty")
            if "book_seq" in r:
                strict_int(r["book_seq"], f"{ev.eid}.book_seq", minimum=0)
        if (
            et in ("mkt_trade", "mbo_exec", "mbo_cancel")
            and exact(r["qty"], f"{ev.eid}.qty") <= 0
        ):
            raise ContractError(f"{ev.eid}: qty must be > 0")
        if et == "mbo_add":
            if r["side"] not in ("bid", "ask"):
                raise ContractError(f"{ev.eid}: side must be bid|ask")
            if exact(r["qty"], f"{ev.eid}.qty") <= 0:
                raise ContractError(f"{ev.eid}: qty must be > 0")
        if et == "feed_rx":
            _ref(ev, "msg", r["msg"], MARKET_EVENT_TYPES)
            if r["msg"] in by_id:
                trace.feed_receipts.setdefault(r["msg"], []).append(ev)
        if et in ("feature", "decision"):
            inputs = r.get("inputs", [])
            if not isinstance(inputs, list):
                raise ContractError(f"{ev.eid}: inputs must be a list")
            for inp in inputs:
                _ref(
                    ev,
                    "inputs",
                    inp,
                    frozenset({"feed_rx", "feature", *MARKET_EVENT_TYPES}),
                )
            if et == "feature" and not inputs:
                raise ContractError(f"{ev.eid}: feature requires at least one input")
        if et == "order_submit":
            oid = r["oid"]
            if not isinstance(oid, str) or not oid:
                raise ContractError(f"{ev.eid}: oid must be a non-empty string")
            if oid in trace.orders:
                trace.orders[oid].setdefault("duplicate_submits", []).append(ev.eid)
                continue
            if r["side"] not in (1, -1) or isinstance(r["side"], bool):
                raise ContractError(f"{ev.eid}: side must be 1 or -1")
            otype = r["order_type"]
            if otype not in ORDER_TYPES:
                trace.orders[oid] = {
                    "submit": ev,
                    "unsupported": f"order_type={otype!r}",
                }
                continue
            tif = r.get("tif", "GTC")
            if tif not in TIFS:
                trace.orders[oid] = {"submit": ev, "unsupported": f"tif={tif!r}"}
                continue
            qty = exact(r["qty"], f"{ev.eid}.qty")
            if qty <= 0:
                raise ContractError(f"{ev.eid}: order qty must be > 0")
            limit = None
            if otype == "LIMIT":
                if r.get("limit_px") is None:
                    raise ContractError(f"{ev.eid}: LIMIT order requires limit_px")
                limit = exact(r["limit_px"], f"{ev.eid}.limit_px")
                _check_px(sem, limit, ev.eid)
            post_only = r.get("post_only", False)
            if not isinstance(post_only, bool):
                raise ContractError(f"{ev.eid}: post_only must be bool")
            if "decision" in r:
                _ref(ev, "decision", r["decision"], frozenset({"decision"}))
            trace.orders[oid] = {
                "submit": ev,
                "side": r["side"],
                "order_type": otype,
                "tif": tif,
                "qty": qty,
                "limit": limit,
                "post_only": post_only,
                "events": [],
            }
        if et == "response_rx":
            _ref(ev, "response", r["response"], None)
            if r["response"] in by_id:
                trace.responses.setdefault(r["response"], []).append(ev)
        if et == "exec":
            q = exact(r["qty"], f"{ev.eid}.qty")
            if q <= 0:
                raise ContractError(f"{ev.eid}: exec qty must be > 0")
            if r["liquidity"] not in ("maker", "taker"):
                raise ContractError(f"{ev.eid}: liquidity must be maker|taker")
            if "match_mkt_event" in r:
                _ref(ev, "match_mkt_event", r["match_mkt_event"], MARKET_EVENT_TYPES)
        if et in ("amend_submit", "amend_ack", "amend_arrive"):
            if "new_px" in r:
                exact(r["new_px"], f"{ev.eid}.new_px")
            if "new_qty" in r and exact(r["new_qty"], f"{ev.eid}.new_qty") <= 0:
                raise ContractError(f"{ev.eid}: new_qty must be > 0")
        if et in ("order_arrive", "cancel_arrive", "amend_arrive") and "submit" in r:
            _ref(
                ev,
                "submit",
                r["submit"],
                frozenset({"order_submit", "cancel_submit", "amend_submit"}),
            )

    # Attach order lifecycle events (any type carrying an oid other than submit).
    for ev in events:
        if ev.type != "order_submit" and "oid" in ev.raw:
            o = trace.orders.get(ev.raw["oid"])
            if o is None:
                trace.dangling.append((ev.eid, "oid", str(ev.raw["oid"])))
            elif "events" in o:
                o["events"].append(ev)
    return trace
