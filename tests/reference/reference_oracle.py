"""Structurally independent functional reference oracle for Capture v1.

Design constraints for scientific independence:
- MUST NOT import any module from `rift` or `experiments`.
- Uses a pure-functional, immutable pro-rata lot-pool inventory model rather
  than the production oracle's imperative scalar-basis `Ledger`.
- Uses a declarative FSM transition table over `(state, pending_cancel, kind)`.
- Recomputes signed position and gross cash flow directly from immutable fill
  history on every checkpoint and cross-checks internal conservation identities.

Independence limitations are documented in `docs/architecture/INVARIANT_CATALOG.md`.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, replace
from fractions import Fraction
from typing import Any

METRIC_NAMES: tuple[str, ...] = (
    "position",
    "gross_flow",
    "fees",
    "realized_gross",
    "realized_net",
)
NUMERIC_TOLERANCE = Fraction(1, 100_000_000)
MAX_NUMBER_LEN = 256
VALID_KINDS = frozenset(
    {
        "submit",
        "accept",
        "reject",
        "cancel_request",
        "cancel_ack",
        "cancel_reject",
        "fill",
        "checkpoint",
    }
)
VALID_ORDER_STATES = frozenset(
    {"SUBMITTED", "OPEN", "REJECTED", "PARTIAL", "FILLED", "CANCELED"}
)
_NUM_PATTERN = re.compile(
    r"[+-]?(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE]([+-]?[0-9]+))?|[0-9]+/[0-9]+)"
)

# Declarative transition table for non-submit, non-fill lifecycle events:
# (current_state, pending_cancel, event_kind) -> (next_state, next_pending_cancel)
LIFECYCLE_TABLE: dict[tuple[str, bool, str], tuple[str, bool]] = {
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

FILL_ALLOWED_STATES = frozenset({"SUBMITTED", "OPEN", "PARTIAL"})


class RefViolation(Exception):
    """Raised when qualified evidence violates an order or execution invariant."""


@dataclass(frozen=True)
class OpenLot:
    """One remaining pro-rata lot inside the current zero-crossing position epoch."""

    qty: Fraction
    price: Fraction


@dataclass(frozen=True)
class FillEntry:
    """Immutable normalized execution record used for direct history sums."""

    fill_id: str
    order_id: str
    side: int
    qty: Fraction
    price: Fraction
    fee: Fraction


@dataclass(frozen=True)
class OrderSnapshot:
    """Immutable per-order lifecycle record."""

    side: int
    limit_qty: Fraction
    executed: Fraction = Fraction(0)
    state: str = "SUBMITTED"
    pending_cancel: bool = False


@dataclass(frozen=True)
class ReferenceState:
    """Immutable ledger state using an explicit open-lot pool per position epoch."""

    multiplier: Fraction
    epoch_sign: int = 0  # +1 long, -1 short, 0 flat
    open_lots: tuple[OpenLot, ...] = ()
    realized_gross: Fraction = Fraction(0)
    fills: tuple[FillEntry, ...] = ()
    fill_ids: frozenset[str] = frozenset()
    orders: tuple[tuple[str, OrderSnapshot], ...] = ()

    def order_map(self) -> dict[str, OrderSnapshot]:
        return dict(self.orders)

    def position_from_history(self) -> Fraction:
        return sum((entry.side * entry.qty for entry in self.fills), Fraction(0))

    def gross_flow_from_history(self) -> Fraction:
        return -self.multiplier * sum(
            (entry.side * entry.qty * entry.price for entry in self.fills),
            Fraction(0),
        )

    def fees_from_history(self) -> Fraction:
        return sum((entry.fee for entry in self.fills), Fraction(0))

    def carrying_cost_from_lots(self) -> Fraction:
        return sum((lot.qty * lot.price for lot in self.open_lots), Fraction(0))

    def lot_quantity(self) -> Fraction:
        return sum((lot.qty for lot in self.open_lots), Fraction(0))

    def check_internal_conservation(self) -> None:
        """Verify INV-ACC-07 and lot-quantity identity at every transition."""
        pos = self.position_from_history()
        lot_signed_pos = self.epoch_sign * self.lot_quantity()
        if pos != lot_signed_pos:
            raise AssertionError(
                f"Internal lot-position divergence: history={pos}, lots={lot_signed_pos}"
            )
        flow = self.gross_flow_from_history()
        carrying = self.epoch_sign * self.carrying_cost_from_lots() * self.multiplier
        if flow + carrying != self.realized_gross:
            raise AssertionError(
                f"INV-ACC-07 violated: flow({flow}) + carrying({carrying}) != realized_gross({self.realized_gross})"
            )

    def metrics(self) -> dict[str, Fraction]:
        self.check_internal_conservation()
        fees = self.fees_from_history()
        return {
            "position": self.position_from_history(),
            "gross_flow": self.gross_flow_from_history(),
            "fees": fees,
            "realized_gross": self.realized_gross,
            "realized_net": self.realized_gross - fees,
        }

    def public_orders(self) -> dict[str, dict[str, str]]:
        return {
            oid: {"state": snap.state, "executed": str(snap.executed)}
            for oid, snap in self.orders
        }


def _nonempty_str(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def _valid_exact(value: object) -> bool:
    if type(value) is int:
        return abs(value) < 10**MAX_NUMBER_LEN
    if not isinstance(value, str) or len(value) > MAX_NUMBER_LEN:
        return False
    m = _NUM_PATTERN.fullmatch(value)
    if m is None or abs(int(m.group(1) or 0)) > MAX_NUMBER_LEN:
        return False
    try:
        Fraction(value)
    except (ValueError, ZeroDivisionError):
        return False
    return True


def _update_order(
    orders: tuple[tuple[str, OrderSnapshot], ...],
    oid: str,
    updated: OrderSnapshot,
) -> tuple[tuple[str, OrderSnapshot], ...]:
    return tuple((k, updated if k == oid else v) for k, v in orders)


def apply_event(state: ReferenceState, event: dict[str, Any]) -> ReferenceState:
    """Pure state transition for one non-checkpoint Capture v1 record."""
    kind = event["kind"]
    oid = event["order"]
    omap = state.order_map()

    if kind == "submit":
        qty = Fraction(event["qty"])
        side = event["side"]
        if oid in omap or qty <= 0 or side not in (-1, 1):
            raise RefViolation("Invalid order submission")
        return replace(
            state,
            orders=(*state.orders, (oid, OrderSnapshot(side=side, limit_qty=qty))),
        )

    if oid not in omap:
        raise RefViolation("Event for an unknown order")
    current = omap[oid]

    if kind != "fill":
        transition = LIFECYCLE_TABLE.get((current.state, current.pending_cancel, kind))
        if transition is None:
            raise RefViolation(f"Invalid {kind} from {current.state}")
        next_state, next_pending = transition
        return replace(
            state,
            orders=_update_order(
                state.orders,
                oid,
                replace(current, state=next_state, pending_cancel=next_pending),
            ),
        )

    if current.state not in FILL_ALLOWED_STATES:
        raise RefViolation(f"Invalid fill from {current.state}")

    fill_id = event["id"]
    if fill_id in state.fill_ids:
        raise RefViolation("Duplicate fill ID")

    qty = Fraction(event["qty"])
    price = Fraction(event["price"])
    fee = Fraction(event["fee"])
    side = event["side"]
    if qty <= 0 or price <= 0 or side != current.side:
        raise RefViolation("Inconsistent fill side, price, or size")
    if current.executed + qty > current.limit_qty:
        raise RefViolation("Order overfilled")

    new_executed = current.executed + qty
    new_order_state = "FILLED" if new_executed == current.limit_qty else "PARTIAL"
    updated_order = replace(current, executed=new_executed, state=new_order_state)

    # Pure lot-pool accounting update (structurally distinct from scalar basis)
    if state.epoch_sign == 0 or state.epoch_sign == side:
        new_epoch_sign = side
        new_lots = (*state.open_lots, OpenLot(qty=qty, price=price))
        realized_delta = Fraction(0)
    else:
        open_qty = state.lot_quantity()
        if qty < open_qty:
            # Pro-rata closure across every open lot in the current epoch
            close_ratio = qty / open_qty
            keep_ratio = Fraction(1) - close_ratio
            realized_delta = sum(
                (
                    (lot.qty * close_ratio)
                    * (price - lot.price)
                    * state.epoch_sign
                    * state.multiplier
                    for lot in state.open_lots
                ),
                Fraction(0),
            )
            new_lots = tuple(
                OpenLot(qty=lot.qty * keep_ratio, price=lot.price)
                for lot in state.open_lots
            )
            new_epoch_sign = state.epoch_sign
        elif qty == open_qty:
            # Exact liquidation of every open lot in the epoch
            realized_delta = sum(
                (
                    lot.qty * (price - lot.price) * state.epoch_sign * state.multiplier
                    for lot in state.open_lots
                ),
                Fraction(0),
            )
            new_lots = ()
            new_epoch_sign = 0
        else:
            # Reversal: liquidate entire prior epoch, start opposite epoch with residual
            realized_delta = sum(
                (
                    lot.qty * (price - lot.price) * state.epoch_sign * state.multiplier
                    for lot in state.open_lots
                ),
                Fraction(0),
            )
            residual_qty = qty - open_qty
            new_lots = (OpenLot(qty=residual_qty, price=price),)
            new_epoch_sign = side

    new_state = ReferenceState(
        multiplier=state.multiplier,
        epoch_sign=new_epoch_sign,
        open_lots=new_lots,
        realized_gross=state.realized_gross + realized_delta,
        fills=(
            *state.fills,
            FillEntry(
                fill_id=fill_id,
                order_id=oid,
                side=side,
                qty=qty,
                price=price,
                fee=fee,
            ),
        ),
        fill_ids=state.fill_ids | {fill_id},
        orders=_update_order(state.orders, oid, updated_order),
    )
    new_state.check_internal_conservation()
    return new_state


def _validate_structure(run: dict[str, Any]) -> str | None:
    if not _nonempty_str(run.get("basis")) or not _nonempty_str(run.get("currency")):
        return "Missing accounting basis or currency"
    if not _valid_exact(run.get("multiplier")) or not _valid_exact(
        run.get("initial_position", 0)
    ):
        return "Invalid multiplier or initial_position"
    if "instrument" in run and not _nonempty_str(run["instrument"]):
        return "Invalid instrument"
    checkpoints = run.get("checkpoints")
    if (
        not isinstance(checkpoints, list)
        or not checkpoints
        or not all(_nonempty_str(cid) for cid in checkpoints)
        or len(set(checkpoints)) != len(checkpoints)
    ):
        return "Invalid checkpoint list"
    records = run.get("records")
    if not isinstance(records, list) or not records:
        return "Missing records"

    submit_times: dict[str, int] = {}
    prev_fill_event_ns: int | None = None
    for idx, rec in enumerate(records):
        if not isinstance(rec, dict):
            return f"Record {idx} is not an object"
        if "instrument" in rec and not _nonempty_str(rec["instrument"]):
            return f"Record {idx} invalid instrument"
        kind = rec.get("kind")
        if not _nonempty_str(kind) or kind not in VALID_KINDS:
            return f"Record {idx} invalid kind"
        ts = rec.get("ts_ns")
        ev = rec.get("event_ns", ts)
        if type(ts) is not int or type(ev) is not int or ev > ts:
            return f"Record {idx} invalid timestamps"
        if kind == "checkpoint":
            if not _nonempty_str(rec.get("id")):
                return f"Record {idx} invalid checkpoint id"
            actual = rec.get("actual")
            if not isinstance(actual, dict):
                return f"Record {idx} invalid actual"
            for field in METRIC_NAMES:
                if field in actual and not _valid_exact(actual[field]):
                    return f"Record {idx} invalid checkpoint {field}"
            if "orders" in actual:
                orders_obs = actual["orders"]
                if not isinstance(orders_obs, dict):
                    return f"Record {idx} invalid orders map"
                for oname, oinfo in orders_obs.items():
                    if (
                        not _nonempty_str(oname)
                        or not isinstance(oinfo, dict)
                        or not _nonempty_str(oinfo.get("state"))
                        or oinfo["state"] not in VALID_ORDER_STATES
                        or not _valid_exact(oinfo.get("executed"))
                    ):
                        return f"Record {idx} invalid order observation"
        else:
            if not _nonempty_str(rec.get("order")):
                return f"Record {idx} invalid order id"
            if kind in {"submit", "fill"} and (
                type(rec.get("side")) is not int
                or rec["side"] not in (-1, 1)
                or not _valid_exact(rec.get("qty"))
            ):
                return f"Record {idx} invalid side or qty"
            if kind == "submit":
                submit_times.setdefault(rec["order"], rec.get("event_ns", ts))
            elif kind == "fill":
                if (
                    "event_ns" not in rec
                    or not _nonempty_str(rec.get("id"))
                    or not _nonempty_str(rec.get("currency"))
                    or not _valid_exact(rec.get("price"))
                    or not _valid_exact(rec.get("fee"))
                ):
                    return f"Record {idx} incomplete fill"
                if ev < submit_times.get(rec["order"], ev):
                    return f"Record {idx} fill precedes submission"
                if prev_fill_event_ns is not None and ev < prev_fill_event_ns:
                    return f"Record {idx} fill event_ns out of order"
                prev_fill_event_ns = ev

    if records[-1]["kind"] != "checkpoint":
        return "Horizon must end at a checkpoint"
    return None


def evaluate_run(run: object) -> dict[str, Any]:
    """Independently qualify and evaluate a Capture v1 run dictionary."""
    if not isinstance(run, dict):
        return {"status": "INCONCLUSIVE", "reason": "Run must be a mapping"}
    coverage = run.get("coverage")
    if not isinstance(coverage, list) or not all(_nonempty_str(c) for c in coverage):
        return {"status": "INCONCLUSIVE", "reason": "Invalid coverage declaration"}
    if coverage:
        return {
            "status": "INCONCLUSIVE",
            "reason": "Declared coverage gaps",
            "coverage": list(coverage),
        }

    struct_err = _validate_structure(run)
    if struct_err is not None:
        return {"status": "INCONCLUSIVE", "reason": struct_err}

    if Fraction(run.get("initial_position", 0)) != 0:
        return {"status": "INCOMPARABLE", "reason": "Nonflat initial position"}

    instruments = {r["instrument"] for r in run["records"] if "instrument" in r}
    if "instrument" in run:
        instruments.add(run["instrument"])
    if len(instruments) > 1:
        return {"status": "INCOMPARABLE", "reason": "Multiple instruments"}

    if run["basis"] != "linear_average_cost":
        return {"status": "INCOMPARABLE", "reason": "Unsupported basis"}

    multiplier = Fraction(run["multiplier"])
    if multiplier <= 0:
        return {"status": "INCOMPARABLE", "reason": "Nonpositive multiplier"}

    records = run["records"]
    if any(r["kind"] == "fill" and r["currency"] != run["currency"] for r in records):
        return {"status": "INCOMPARABLE", "reason": "Mixed fee currency"}

    seen_checkpoints = [r["id"] for r in records if r["kind"] == "checkpoint"]
    if seen_checkpoints != run["checkpoints"]:
        return {"status": "INCONCLUSIVE", "reason": "Misaligned checkpoints"}

    obs_times = [r["ts_ns"] for r in records]
    if obs_times != sorted(obs_times):
        return {"status": "INCONCLUSIVE", "reason": "Nondecreasing ts_ns violated"}

    state = ReferenceState(multiplier=multiplier)
    findings: list[dict[str, Any]] = []
    unavailable: set[str] = set()
    snapshots: list[dict[str, Any]] = []

    for rec in records:
        if rec["kind"] != "checkpoint":
            try:
                state = apply_event(state, rec)
            except RefViolation as exc:
                out: dict[str, Any] = {
                    "status": "FAIL",
                    "reason": str(exc),
                    "record": rec,
                }
                if findings:
                    out["findings"] = findings
                    out["snapshots"] = snapshots
                    out["unavailable"] = sorted(unavailable)
                return out
            continue

        expected_metrics = state.metrics()
        expected_orders = state.public_orders()
        actual = rec["actual"]

        for field in METRIC_NAMES:
            if field not in actual:
                unavailable.add(field)
            elif (
                abs(expected_metrics[field] - Fraction(actual[field]))
                > NUMERIC_TOLERANCE
            ):
                findings.append(
                    {
                        "checkpoint": rec["id"],
                        "field": field,
                        "expected": str(expected_metrics[field]),
                        "actual": str(actual[field]),
                    }
                )

        if "orders" not in actual:
            unavailable.add("orders")
        else:
            observed_orders = {
                oid: {
                    "state": info["state"],
                    "executed": str(Fraction(info["executed"])),
                }
                for oid, info in actual["orders"].items()
            }
            if observed_orders != expected_orders:
                findings.append(
                    {
                        "checkpoint": rec["id"],
                        "field": "orders",
                        "expected": expected_orders,
                        "actual": observed_orders,
                    }
                )

        snapshots.append(
            {
                "checkpoint": rec["id"],
                **{k: str(v) for k, v in expected_metrics.items()},
                "orders": expected_orders,
            }
        )

    if findings:
        return {
            "status": "FAIL",
            "reason": "Observed accounting contradicts reference ledger",
            "findings": findings,
            "snapshots": snapshots,
            "unavailable": sorted(unavailable),
        }
    if unavailable:
        return {
            "status": "INCONCLUSIVE",
            "reason": "Unavailable checkpoint fields",
            "snapshots": snapshots,
            "unavailable": sorted(unavailable),
        }
    return {
        "status": "PASS",
        "reason": "All checkpoints reconcile",
        "snapshots": snapshots,
    }
