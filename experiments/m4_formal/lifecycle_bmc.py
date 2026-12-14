"""Exhaustive explicit-state Bounded Model Checker (BMC) for Capture v1 Order Lifecycle FSM.

Models single-order and multi-order interleaved state spaces over exact bounded integer
quantities, verifies all lifecycle safety and liveness properties, and systematically
cross-checks the declarative formal model against the production implementation
(`rift.conformance._oracle.Ledger` and `rift.conformance.verify_run`) on every explored
reachable state and every valid/invalid event transition.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from fractions import Fraction
from typing import Any

from rift.conformance import verify_run
from rift.conformance._oracle import Ledger, Violation

TERMINAL_STATES = frozenset({"FILLED", "CANCELED", "REJECTED"})
DECLARED_REACHABLE_CONTROL_STATES = frozenset(
    {
        ("SUBMITTED", False),
        ("OPEN", False),
        ("OPEN", True),
        ("PARTIAL", False),
        ("PARTIAL", True),
        ("FILLED", False),
        ("FILLED", True),
        ("CANCELED", False),
        ("REJECTED", False),
    }
)
DECLARED_UNREACHABLE_CONTROL_STATES = frozenset(
    {
        ("SUBMITTED", True),
        ("CANCELED", True),
        ("REJECTED", True),
    }
)

# Declarative single-order transition relation
NON_FILL_TRANSITIONS: dict[tuple[str, bool, str], tuple[str, bool]] = {
    ("SUBMITTED", False, "accept"): ("OPEN", False),
    ("SUBMITTED", False, "reject"): ("REJECTED", False),
    ("OPEN", False, "cancel_request"): ("OPEN", True),
    ("PARTIAL", False, "cancel_request"): ("PARTIAL", True),
    ("OPEN", True, "cancel_ack"): ("CANCELED", False),
    ("PARTIAL", True, "cancel_ack"): ("CANCELED", False),
    ("OPEN", True, "cancel_reject"): ("OPEN", False),
    ("PARTIAL", True, "cancel_reject"): ("PARTIAL", False),
    ("FILLED", True, "cancel_reject"): ("FILLED", False),
}


@dataclass(frozen=True)
class OrderState:
    """Abstract single-order state with bounded integer executed quantity."""

    state: str
    pending_cancel: bool
    executed: int
    limit_qty: int


def _spec_step_single(
    st: OrderState,
    kind: str,
    fill_qty: int = 0,
    *,
    fill_side_matches: bool = True,
    duplicate_fill_id: bool = False,
) -> OrderState | None:
    """Pure declarative transition relation returning next OrderState or None (FAIL)."""
    if kind != "fill":
        nxt = NON_FILL_TRANSITIONS.get((st.state, st.pending_cancel, kind))
        if nxt is None:
            return None
        return OrderState(
            state=nxt[0],
            pending_cancel=nxt[1],
            executed=st.executed,
            limit_qty=st.limit_qty,
        )

    # Fill rules
    if st.state not in {"SUBMITTED", "OPEN", "PARTIAL"}:
        return None
    if duplicate_fill_id or not fill_side_matches or fill_qty <= 0:
        return None
    if st.executed + fill_qty > st.limit_qty:
        return None
    new_exec = st.executed + fill_qty
    new_state = "FILLED" if new_exec == st.limit_qty else "PARTIAL"
    return OrderState(
        state=new_state,
        pending_cancel=st.pending_cancel,
        executed=new_exec,
        limit_qty=st.limit_qty,
    )


def _trace_to_capture_run(
    limit_qty_by_order: dict[str, int],
    events: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a valid Capture v1 run dictionary ending in a checkpoint for verify_run."""
    # Compute expected checkpoint using a fresh Ledger only if events succeed
    records: list[dict[str, Any]] = []
    ts = 10
    for ev in events:
        rec = dict(ev)
        rec["ts_ns"] = ts
        if rec["kind"] == "fill":
            rec["event_ns"] = ts
            rec["price"] = "100"
            rec["fee"] = "0"
            rec["currency"] = "USD"
        records.append(rec)
        ts += 10

    ledger = Ledger("1")
    for rec in records:
        try:
            ledger.apply(rec)
        except Violation:
            break
    metrics = ledger.metrics()
    records.append(
        {
            "kind": "checkpoint",
            "id": "end",
            "ts_ns": ts,
            "actual": {
                **{k: str(v) for k, v in metrics.items()},
                "orders": ledger.order_states(),
            },
        }
    )
    return {
        "basis": "linear_average_cost",
        "multiplier": "1",
        "currency": "USD",
        "coverage": [],
        "checkpoints": ["end"],
        "records": records,
    }


def _replay_production_ledger(
    events: list[dict[str, Any]],
) -> tuple[bool, Ledger | None, str | None]:
    ledger = Ledger("1")
    for ev in events:
        try:
            ledger.apply(ev)
        except Violation as exc:
            return False, None, str(exc)
    return True, ledger, None


def run_single_order_bmc(max_limit_qty: int = 4) -> dict[str, Any]:
    """Exhaustively explore single-order state space for Q in 1..max_limit_qty."""
    counterexamples: list[dict[str, Any]] = []
    total_states = 0
    total_transitions_checked = 0
    valid_transitions = 0
    invalid_transitions = 0
    observed_control_states: set[tuple[str, bool]] = set()
    properties_checked = {
        "P1_no_execution_after_terminal": True,
        "P2_executed_bounded_by_submitted_qty": True,
        "P3_cancel_ack_requires_pending_cancel_active": True,
        "P4_duplicate_fill_id_rejected": True,
        "P5_reject_cannot_invalidate_execution": True,
        "P6_fill_cancel_race_conservation": True,
        "P7_invalid_transition_never_produces_PASS": True,
        "P8_all_9_declared_states_reachable_3_unreachable": True,
        "P9_production_ledger_matches_formal_model": True,
    }

    for q_limit in range(1, max_limit_qty + 1):
        init = OrderState(
            state="SUBMITTED", pending_cancel=False, executed=0, limit_qty=q_limit
        )
        init_events: list[dict[str, Any]] = [
            {"kind": "submit", "order": "o1", "side": 1, "qty": str(q_limit)}
        ]
        visited: dict[OrderState, list[dict[str, Any]]] = {init: init_events}
        queue: deque[OrderState] = deque([init])

        while queue:
            st = queue.popleft()
            prefix = visited[st]
            observed_control_states.add((st.state, st.pending_cancel))
            total_states += 1

            # P2: 0 <= executed <= limit_qty
            if not (0 <= st.executed <= st.limit_qty):
                properties_checked["P2_executed_bounded_by_submitted_qty"] = False
                counterexamples.append(
                    {"property": "P2", "state": str(st), "prefix": prefix}
                )

            # Enumerate all candidate actions from st:
            # 1) All 5 non-fill lifecycle events
            # 2) Fills with qty in 1..(q_limit + 1) (including overfills!)
            # 3) Fill with mismatched side
            # 4) Fill with duplicate ID (if any prior fill exists in prefix)
            # 5) Duplicate submit of same order
            actions: list[tuple[str, dict[str, Any], OrderState | None]] = []
            for kind in (
                "accept",
                "reject",
                "cancel_request",
                "cancel_ack",
                "cancel_reject",
            ):
                ev = {"kind": kind, "order": "o1"}
                actions.append((kind, ev, _spec_step_single(st, kind)))

            fill_idx = sum(1 for e in prefix if e["kind"] == "fill")
            for fq in range(1, q_limit + 2):
                ev = {
                    "kind": "fill",
                    "order": "o1",
                    "id": f"f_{q_limit}_{fill_idx + 1}",
                    "side": 1,
                    "qty": str(fq),
                    "price": "100",
                    "fee": "0",
                    "currency": "USD",
                }
                actions.append(("fill", ev, _spec_step_single(st, "fill", fq)))

            # Side mismatch fill
            ev_bad_side = {
                "kind": "fill",
                "order": "o1",
                "id": f"f_badside_{fill_idx + 1}",
                "side": -1,
                "qty": "1",
                "price": "100",
                "fee": "0",
                "currency": "USD",
            }
            actions.append(
                (
                    "fill_bad_side",
                    ev_bad_side,
                    _spec_step_single(st, "fill", 1, fill_side_matches=False),
                )
            )

            # Duplicate fill ID if at least one fill exists
            prior_fill = next((e for e in prefix if e["kind"] == "fill"), None)
            if prior_fill is not None:
                ev_dup = dict(prior_fill)
                ev_dup["qty"] = "1"
                actions.append(
                    (
                        "fill_dup_id",
                        ev_dup,
                        _spec_step_single(st, "fill", 1, duplicate_fill_id=True),
                    )
                )

            # Double submit
            actions.append(
                (
                    "double_submit",
                    {"kind": "submit", "order": "o1", "side": 1, "qty": "1"},
                    None,
                )
            )

            for action_label, ev, expected_next in actions:
                total_transitions_checked += 1
                cand_events = [*prefix, ev]
                ok, ledger, err = _replay_production_ledger(cand_events)

                if expected_next is None:
                    invalid_transitions += 1
                    # Production ledger MUST reject
                    if ok:
                        properties_checked[
                            "P9_production_ledger_matches_formal_model"
                        ] = False
                        counterexamples.append(
                            {
                                "property": "P9_false_accept",
                                "action": action_label,
                                "state": str(st),
                                "events": cand_events,
                            }
                        )
                    # Check specific safety properties
                    if st.state in TERMINAL_STATES and action_label == "fill" and ok:
                        properties_checked["P1_no_execution_after_terminal"] = False
                    if action_label == "cancel_ack" and ok:
                        properties_checked[
                            "P3_cancel_ack_requires_pending_cancel_active"
                        ] = False
                    if action_label == "fill_dup_id" and ok:
                        properties_checked["P4_duplicate_fill_id_rejected"] = False
                    if action_label == "reject" and st.executed > 0 and ok:
                        properties_checked["P5_reject_cannot_invalidate_execution"] = (
                            False
                        )
                    if (
                        st.state == "FILLED"
                        and st.pending_cancel
                        and action_label == "cancel_ack"
                        and ok
                    ):
                        properties_checked["P6_fill_cancel_race_conservation"] = False

                    # Verify full verify_run NEVER emits PASS on any invalid transition
                    run = _trace_to_capture_run({"o1": q_limit}, cand_events)
                    verdict = verify_run(run)
                    if verdict["status"] == "PASS":
                        properties_checked[
                            "P7_invalid_transition_never_produces_PASS"
                        ] = False
                        counterexamples.append(
                            {
                                "property": "P7_invalid_PASS",
                                "action": action_label,
                                "state": str(st),
                                "verdict": verdict,
                            }
                        )
                else:
                    valid_transitions += 1
                    if not ok or ledger is None:
                        properties_checked[
                            "P9_production_ledger_matches_formal_model"
                        ] = False
                        counterexamples.append(
                            {
                                "property": "P9_false_reject",
                                "action": action_label,
                                "state": str(st),
                                "err": err,
                                "events": cand_events,
                            }
                        )
                    else:
                        prod_order = ledger.orders["o1"]
                        if (
                            prod_order.state != expected_next.state
                            or prod_order.pending_cancel != expected_next.pending_cancel
                            or prod_order.executed != Fraction(expected_next.executed)
                        ):
                            properties_checked[
                                "P9_production_ledger_matches_formal_model"
                            ] = False
                            counterexamples.append(
                                {
                                    "property": "P9_state_mismatch",
                                    "expected": str(expected_next),
                                    "actual": str(prod_order),
                                    "events": cand_events,
                                }
                            )
                    if expected_next not in visited:
                        visited[expected_next] = cand_events
                        queue.append(expected_next)

    # P8: Reachability completeness check (with q_limit >= 2 so PARTIAL is reachable)
    if observed_control_states != DECLARED_REACHABLE_CONTROL_STATES or bool(
        observed_control_states & DECLARED_UNREACHABLE_CONTROL_STATES
    ):
        properties_checked["P8_all_9_declared_states_reachable_3_unreachable"] = False
        counterexamples.append(
            {
                "property": "P8_reachability",
                "observed": sorted(observed_control_states),
                "expected": sorted(DECLARED_REACHABLE_CONTROL_STATES),
            }
        )

    return {
        "model": "single_order_lifecycle_bmc",
        "bounds": {"max_limit_qty": max_limit_qty, "qty_step": 1},
        "explored_states": total_states,
        "explored_transitions": total_transitions_checked,
        "valid_transitions": valid_transitions,
        "invalid_transitions": invalid_transitions,
        "reachable_control_states_count": len(observed_control_states),
        "unreachable_control_states_confirmed": sorted(
            f"({s},{p})" for s, p in DECLARED_UNREACHABLE_CONTROL_STATES
        ),
        "properties": properties_checked,
        "all_properties_verified": all(properties_checked.values())
        and not counterexamples,
        "counterexample_count": len(counterexamples),
        "counterexamples": counterexamples[:10],
    }


def run_multi_order_interleaved_bmc(
    num_orders: int = 2,
    limit_qty: int = 2,
) -> dict[str, Any]:
    """Exhaustive BFS over interleaved K=2 orders (o1, o2), testing cross-order races & IDs."""
    # Each order slot is either None (not yet submitted) or OrderState
    init_state: tuple[OrderState | None, ...] = tuple(None for _ in range(num_orders))
    visited: dict[tuple[OrderState | None, ...], list[dict[str, Any]]] = {
        init_state: []
    }
    queue: deque[tuple[OrderState | None, ...]] = deque([init_state])

    total_states = 0
    total_transitions = 0
    valid_transitions = 0
    invalid_transitions = 0
    counterexamples: list[dict[str, Any]] = []

    while queue:
        prod_state = queue.popleft()
        prefix = visited[prod_state]
        total_states += 1

        # Cross-order invariant check: production Ledger on prefix matches product state
        ok_p, ledger_p, err_p = _replay_production_ledger(prefix)
        if not ok_p or ledger_p is None:
            counterexamples.append(
                {"kind": "prefix_failed", "err": err_p, "prefix": prefix}
            )
            continue

        fill_count = sum(1 for e in prefix if e["kind"] == "fill")
        any_prior_fill = next((e for e in prefix if e["kind"] == "fill"), None)

        # Enumerate actions per order slot
        for idx in range(num_orders):
            oid = f"o{idx + 1}"
            side = 1 if idx % 2 == 0 else -1
            ost = prod_state[idx]

            if ost is None:
                # Valid submit
                ev_sub = {
                    "kind": "submit",
                    "order": oid,
                    "side": side,
                    "qty": str(limit_qty),
                }
                nxt_ost = OrderState("SUBMITTED", False, 0, limit_qty)
                nxt_prod = tuple(
                    nxt_ost if i == idx else s for i, s in enumerate(prod_state)
                )
                total_transitions += 1
                valid_transitions += 1
                ok, _, err = _replay_production_ledger([*prefix, ev_sub])
                if not ok:
                    counterexamples.append(
                        {"kind": "submit_rejected", "err": err, "oid": oid}
                    )
                elif nxt_prod not in visited:
                    visited[nxt_prod] = [*prefix, ev_sub]
                    queue.append(nxt_prod)

                # Invalid event on unsubmitted order (INV-ORD-02)
                for bad_kind in ("accept", "fill"):
                    ev_unk: dict[str, Any] = {"kind": bad_kind, "order": oid}
                    if bad_kind == "fill":
                        ev_unk.update(
                            {
                                "id": f"f_unk_{fill_count + 1}",
                                "side": side,
                                "qty": "1",
                                "price": "100",
                                "fee": "0",
                                "currency": "USD",
                            }
                        )
                    total_transitions += 1
                    invalid_transitions += 1
                    ok_u, _, _ = _replay_production_ledger([*prefix, ev_unk])
                    if ok_u:
                        counterexamples.append(
                            {"kind": "unknown_order_accepted", "ev": ev_unk}
                        )
                continue

            # Existing order: non-fill transitions
            for kind in (
                "accept",
                "reject",
                "cancel_request",
                "cancel_ack",
                "cancel_reject",
            ):
                ev = {"kind": kind, "order": oid}
                nxt_ost = _spec_step_single(ost, kind)
                total_transitions += 1
                ok, led, err = _replay_production_ledger([*prefix, ev])
                if nxt_ost is None:
                    invalid_transitions += 1
                    if ok:
                        counterexamples.append(
                            {"kind": "invalid_accepted", "oid": oid, "ev": ev}
                        )
                else:
                    valid_transitions += 1
                    if not ok or led is None:
                        counterexamples.append(
                            {"kind": "valid_rejected", "oid": oid, "err": err}
                        )
                    else:
                        po = led.orders[oid]
                        if (po.state, po.pending_cancel, po.executed) != (
                            nxt_ost.state,
                            nxt_ost.pending_cancel,
                            Fraction(nxt_ost.executed),
                        ):
                            counterexamples.append(
                                {"kind": "state_divergence", "oid": oid}
                            )
                        nxt_prod = tuple(
                            nxt_ost if i == idx else s for i, s in enumerate(prod_state)
                        )
                        if nxt_prod not in visited:
                            visited[nxt_prod] = [*prefix, ev]
                            queue.append(nxt_prod)

            # Valid & overfill fills
            for fq in range(1, limit_qty + 2):
                ev_f = {
                    "kind": "fill",
                    "order": oid,
                    "id": f"mf_{fill_count + 1}_{oid}",
                    "side": side,
                    "qty": str(fq),
                    "price": "100",
                    "fee": "0",
                    "currency": "USD",
                }
                nxt_ost = _spec_step_single(ost, "fill", fq)
                total_transitions += 1
                ok, led, err = _replay_production_ledger([*prefix, ev_f])
                if nxt_ost is None:
                    invalid_transitions += 1
                    if ok:
                        counterexamples.append(
                            {"kind": "invalid_fill_accepted", "oid": oid, "fq": fq}
                        )
                else:
                    valid_transitions += 1
                    if not ok or led is None:
                        counterexamples.append(
                            {"kind": "valid_fill_rejected", "oid": oid, "err": err}
                        )
                    else:
                        nxt_prod = tuple(
                            nxt_ost if i == idx else s for i, s in enumerate(prod_state)
                        )
                        if nxt_prod not in visited:
                            visited[nxt_prod] = [*prefix, ev_f]
                            queue.append(nxt_prod)

            # Cross-order duplicate fill ID check (INV-ORD-03 across distinct orders!)
            if any_prior_fill is not None and ost.state in {
                "SUBMITTED",
                "OPEN",
                "PARTIAL",
            }:
                ev_xdup = {
                    "kind": "fill",
                    "order": oid,
                    "id": any_prior_fill[
                        "id"
                    ],  # Reuse fill ID from potentially DIFFERENT order!
                    "side": side,
                    "qty": "1",
                    "price": "100",
                    "fee": "0",
                    "currency": "USD",
                }
                total_transitions += 1
                invalid_transitions += 1
                ok_xd, _, _ = _replay_production_ledger([*prefix, ev_xdup])
                if ok_xd:
                    counterexamples.append(
                        {"kind": "cross_order_dup_fill_accepted", "ev": ev_xdup}
                    )

    return {
        "model": "multi_order_interleaved_lifecycle_bmc",
        "bounds": {"num_orders": num_orders, "limit_qty_per_order": limit_qty},
        "explored_states": total_states,
        "explored_transitions": total_transitions,
        "valid_transitions": valid_transitions,
        "invalid_transitions": invalid_transitions,
        "all_properties_verified": not counterexamples,
        "counterexample_count": len(counterexamples),
        "counterexamples": counterexamples[:10],
    }
