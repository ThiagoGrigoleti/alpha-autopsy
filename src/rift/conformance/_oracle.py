"""Exact, isolated linear ledger for Capture v1 (hardened M4.6)."""

from dataclasses import dataclass
from fractions import Fraction

METRICS = ("position", "gross_flow", "fees", "realized_gross", "realized_net")
TOLERANCE = Fraction("0.00000001")
ACTIVE = {"OPEN", "PARTIAL"}

# Default rational numerator/denominator bit-length guard (~3,612 decimal digits),
# safely below CPython's 4,300-digit int-to-str cap while supporting any realistic
# exact financial calculation. Prevents AUD-02 CPU/memory DoS on hostile coprime traces.
DEFAULT_MAX_RATIONAL_BITS = 12_000


class Violation(ValueError):
    pass


class ResourceBudgetExceeded(RuntimeError):
    """Raised when exact rational arithmetic exceeds configured resource bounds."""

    def __init__(self, limit_name: str, limit_value: int, observed_value: int) -> None:
        self.limit_name = limit_name
        self.limit_value = limit_value
        self.observed_value = observed_value
        super().__init__(
            f"Exact rational arithmetic exceeded {limit_name} budget "
            f"({observed_value} > {limit_value} bits)"
        )


def _max_bit_length(*values: Fraction) -> int:
    peak = 0
    for val in values:
        peak = max(peak, val.numerator.bit_length(), val.denominator.bit_length())
    return peak


@dataclass
class Order:
    side: int
    quantity: Fraction
    executed: Fraction = Fraction(0)
    state: str = "SUBMITTED"
    pending_cancel: bool = False


class Ledger:
    def __init__(
        self, multiplier, *, max_rational_bits: int = DEFAULT_MAX_RATIONAL_BITS
    ):
        self.multiplier = Fraction(multiplier)
        self.max_rational_bits = max_rational_bits
        self.qty = self.basis = self.flow = self.fees = self.pnl = Fraction(0)
        self.orders: dict[str, Order] = {}
        self._order_states: dict[str, dict[str, str]] = {}
        self.fill_ids: set[str] = set()

    def _check_budget(self, *values: Fraction) -> None:
        if self.max_rational_bits <= 0:
            return
        peak = _max_bit_length(*values)
        if peak > self.max_rational_bits:
            raise ResourceBudgetExceeded(
                "rational_bit_length", self.max_rational_bits, peak
            )

    def _sync_order_state(self, key: str, order: Order) -> None:
        self._order_states[key] = {
            "state": order.state,
            "executed": str(order.executed),
        }

    def apply(self, event):
        kind, key = event["kind"], event["order"]
        if kind == "submit":
            qty = Fraction(event["qty"])
            if key in self.orders or qty <= 0 or event["side"] not in (1, -1):
                raise Violation("Invalid order submission")
            order = Order(event["side"], qty)
            self.orders[key] = order
            self._sync_order_state(key, order)
            return
        if key not in self.orders:
            raise Violation("Event for an unknown order")
        order = self.orders[key]
        if kind in {"accept", "reject"} and order.state == "SUBMITTED":
            order.state = "OPEN" if kind == "accept" else "REJECTED"
            self._sync_order_state(key, order)
        elif (
            kind == "cancel_request"
            and order.state in ACTIVE
            and not order.pending_cancel
        ):
            order.pending_cancel = True
        elif kind == "cancel_ack" and order.state in ACTIVE and order.pending_cancel:
            order.state = "CANCELED"
            order.pending_cancel = False
            self._sync_order_state(key, order)
        elif kind == "cancel_reject" and order.pending_cancel:
            order.pending_cancel = False
        elif kind == "fill" and order.state in ACTIVE | {"SUBMITTED"}:
            self._fill(order, event)
            self._sync_order_state(key, order)
        else:
            raise Violation(f"Invalid {kind} from {order.state}")

    def _fill(self, order, event):
        qty, price, fee = (Fraction(event[name]) for name in ("qty", "price", "fee"))
        if event["id"] in self.fill_ids:
            raise Violation("Duplicate fill ID")
        if qty <= 0 or price <= 0 or order.side != event["side"]:
            raise Violation("Inconsistent fill side, price, or size")
        if order.executed + qty > order.quantity:
            raise Violation("Order overfilled")
        self.fill_ids.add(event["id"])
        order.executed += qty
        order.state = "FILLED" if order.executed == order.quantity else "PARTIAL"
        signed = order.side * qty
        remaining = self.qty + signed
        if self.qty * signed >= 0:
            self.basis += qty * price
        else:
            average = self.basis / abs(self.qty)
            closed = min(abs(self.qty), qty)
            self.pnl += (
                (price - average)
                * closed
                * (1 if self.qty > 0 else -1)
                * self.multiplier
            )
            self.basis = abs(remaining) * (
                average if self.qty * remaining > 0 else price
            )
        self.qty = remaining
        self.flow -= signed * price * self.multiplier
        self.fees += fee
        self._check_budget(
            order.executed, self.qty, self.basis, self.flow, self.fees, self.pnl
        )

    def metrics(self):
        self._check_budget(
            self.qty, self.flow, self.fees, self.pnl, self.pnl - self.fees
        )
        return dict(
            zip(
                METRICS,
                (self.qty, self.flow, self.fees, self.pnl, self.pnl - self.fees),
                strict=True,
            )
        )

    def order_states(self):
        return dict(self._order_states)


def _orders_match_fast(
    expected_orders: dict[str, dict[str, str]], actual_orders: dict
) -> bool:
    """Return True if observed orders match canonical expected orders without dict rebuild."""
    if len(expected_orders) != len(actual_orders):
        return False
    for key, exp in expected_orders.items():
        row = actual_orders.get(key)
        if row is None or row["state"] != exp["state"]:
            return False
        if row["executed"] != exp["executed"] and (
            str(Fraction(row["executed"])) != exp["executed"]
        ):
            return False
    return True


def result(status, reason, **details):
    return {"status": status, "reason": reason, **details}


def audit(run, *, max_rational_bits: int = DEFAULT_MAX_RATIONAL_BITS):
    try:
        return _audit(run, max_rational_bits=max_rational_bits)
    except ResourceBudgetExceeded as error:
        return result(
            "INCONCLUSIVE",
            str(error),
            resource_limit_exceeded=error.limit_name,
            max_rational_bits=error.limit_value,
        )
    except (KeyError, TypeError, ValueError, ZeroDivisionError) as error:
        return result(
            "INCONCLUSIVE", f"Missing or invalid trace values ({type(error).__name__})"
        )


def _audit(run, *, max_rational_bits: int = DEFAULT_MAX_RATIONAL_BITS):
    if run["coverage"]:
        return result(
            "INCONCLUSIVE",
            "Execution observation is incomplete",
            coverage=run["coverage"],
        )
    if run["basis"] != "linear_average_cost":
        return result(
            "INCOMPARABLE",
            f"Accounting basis {run['basis']!r} differs from linear_average_cost",
        )
    if Fraction(run["multiplier"]) <= 0:
        return result("INCOMPARABLE", "The instrument multiplier must be positive")
    records = run["records"]
    other_currencies = sorted(
        {
            record["currency"]
            for record in records
            if record["kind"] == "fill" and record["currency"] != run["currency"]
        }
    )
    if other_currencies:
        return result(
            "INCOMPARABLE",
            f"Fill fee currencies {other_currencies!r} differ from quote currency {run['currency']!r}",
        )
    if [row["id"] for row in records if row["kind"] == "checkpoint"] != run[
        "checkpoints"
    ] or not run["checkpoints"]:
        return result(
            "INCONCLUSIVE", "Required accounting checkpoints are missing or misaligned"
        )
    times = [row["ts_ns"] for row in records]
    if times != sorted(times) or any(
        (
            record["event_ns"]
            if record["kind"] == "fill"
            else record.get("event_ns", record["ts_ns"])
        )
        > record["ts_ns"]
        for record in records
    ):
        return result("INCONCLUSIVE", "Invalid observation clock")

    ledger = Ledger(run["multiplier"], max_rational_bits=max_rational_bits)
    findings, missing, snapshots = [], set(), []
    for record in records:
        kind = record["kind"]
        if kind != "checkpoint":
            try:
                ledger.apply(record)
            except Violation as error:
                if findings:
                    return result(
                        "FAIL",
                        str(error),
                        record=record,
                        findings=findings,
                        snapshots=snapshots,
                        unavailable=sorted(missing),
                    )
                return result("FAIL", str(error), record=record)
            continue
        expected = ledger.metrics()
        actual = record["actual"]
        orders = ledger.order_states()
        for field, value in expected.items():
            if field not in actual:
                missing.add(field)
            elif isinstance(actual[field], str) and actual[field] == str(value):
                continue
            elif abs(value - Fraction(actual[field])) > TOLERANCE:
                findings.append(
                    {
                        "checkpoint": record["id"],
                        "field": field,
                        "expected": str(value),
                        "actual": str(actual[field]),
                    }
                )
        if "orders" not in actual:
            missing.add("orders")
        else:
            reported = (
                orders
                if _orders_match_fast(orders, actual["orders"])
                else {
                    key: {
                        "state": row["state"],
                        "executed": str(Fraction(row["executed"])),
                    }
                    for key, row in actual["orders"].items()
                }
            )
            if orders != reported:
                findings.append(
                    {
                        "checkpoint": record["id"],
                        "field": "orders",
                        "expected": orders,
                        "actual": reported,
                    }
                )
        snapshots.append(
            {
                "checkpoint": record["id"],
                **{field: str(value) for field, value in expected.items()},
                "orders": orders,
            }
        )
    if findings:
        return result(
            "FAIL",
            "Observed accounting differs from the event-derived ledger",
            findings=findings,
            snapshots=snapshots,
            unavailable=sorted(missing),
        )
    if missing:
        return result(
            "INCONCLUSIVE",
            "Available fields reconcile; other fields are unobservable",
            snapshots=snapshots,
            unavailable=sorted(missing),
        )
    return result("PASS", "All checkpoints reconcile", snapshots=snapshots)
