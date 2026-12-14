"""Structure and semantics for a normalized, ordered simulator capture."""

import re
from fractions import Fraction
from typing import Any, Literal, NotRequired, TypedDict, get_args

from ._oracle import METRICS

Status = Literal["PASS", "FAIL", "INCONCLUSIVE", "INCOMPARABLE"]
EventKind = Literal[
    "submit",
    "accept",
    "reject",
    "cancel_request",
    "cancel_ack",
    "cancel_reject",
    "fill",
    "checkpoint",
]
EVENTS = set(get_args(EventKind))
ORDER_STATES = {"SUBMITTED", "OPEN", "REJECTED", "PARTIAL", "FILLED", "CANCELED"}
ExactNumber = str | int
NUMBER_LIMIT = 256
EXACT_NUMBER = re.compile(
    r"[+-]?(?:(?:[0-9]+(?:\.[0-9]*)?|\.[0-9]+)(?:[eE]([+-]?[0-9]+))?|[0-9]+/[0-9]+)"
)
_PLAIN_INT_OR_DEC = re.compile(r"[+-]?[0-9]+(?:\.[0-9]+)?")


class Record(TypedDict):
    kind: EventKind
    ts_ns: int
    event_ns: NotRequired[int]
    order: NotRequired[str]
    id: NotRequired[str]
    instrument: NotRequired[str]
    side: NotRequired[Literal[1, -1]]
    qty: NotRequired[ExactNumber]
    price: NotRequired[ExactNumber]
    fee: NotRequired[ExactNumber]
    currency: NotRequired[str]
    actual: NotRequired[dict[str, Any]]


class Run(TypedDict):
    basis: str
    multiplier: ExactNumber
    currency: str
    coverage: list[str]
    checkpoints: list[str]
    records: list[Record]
    instrument: NotRequired[str]
    initial_position: NotRequired[ExactNumber]


class Verdict(TypedDict):
    status: Status
    reason: str
    snapshots: NotRequired[list[dict[str, Any]]]
    findings: NotRequired[list[dict[str, Any]]]
    coverage: NotRequired[list[str]]
    unavailable: NotRequired[list[str]]
    record: NotRequired[Record]


def is_name(value: object) -> bool:
    return isinstance(value, str) and bool(value.strip())


def is_exact(value: object) -> bool:
    if type(value) is int:
        return abs(value) < 10**NUMBER_LIMIT
    if not isinstance(value, str) or len(value) > NUMBER_LIMIT:
        return False
    if _PLAIN_INT_OR_DEC.fullmatch(value) is not None:
        return True
    match = EXACT_NUMBER.fullmatch(value)
    if match is None or abs(int(match[1] or 0)) > NUMBER_LIMIT:
        return False
    try:
        Fraction(value)
    except (ValueError, ZeroDivisionError):
        return False
    return True


def checkpoint_error(record: dict) -> str | None:
    if not is_name(record.get("id")):
        return "Checkpoint ID is missing or invalid"
    actual = record.get("actual")
    if not isinstance(actual, dict):
        return "Checkpoint observations are missing or invalid"
    for field in METRICS:
        if field in actual and not is_exact(actual[field]):
            return f"Checkpoint {field} must be an exact number"
    if "orders" in actual:
        orders = actual["orders"]
        if not isinstance(orders, dict):
            return "Checkpoint order observations must be an object"
        for name, order in orders.items():
            if (
                not is_name(name)
                or not isinstance(order, dict)
                or not is_name(order.get("state"))
                or order["state"] not in ORDER_STATES
                or not is_exact(order.get("executed"))
            ):
                return "Checkpoint order observation is incomplete or invalid"
    return None


def record_error(record: object) -> str | None:
    if not isinstance(record, dict):
        return "Record must be an object"
    if "instrument" in record and not is_name(record["instrument"]):
        return "Record instrument ID must be a nonempty string"
    kind = record.get("kind")
    if not is_name(kind) or kind not in EVENTS:
        return "Unknown or missing record kind"
    ts = record.get("ts_ns")
    event_ns = record.get("event_ns", ts)
    if type(ts) is not int or type(event_ns) is not int or event_ns > ts:
        return "Timestamps must be integer nanoseconds with event_ns <= ts_ns"
    if kind == "checkpoint":
        return checkpoint_error(record)
    if not is_name(record.get("order")):
        return "Order ID is missing or invalid"
    if kind in {"submit", "fill"}:
        side = record.get("side")
        if (
            type(side) is not int
            or side not in (-1, 1)
            or not is_exact(record.get("qty"))
        ):
            return "Execution side or quantity is missing or invalid"
    if kind == "fill" and (
        "event_ns" not in record
        or not is_name(record.get("currency"))
        or not is_name(record.get("id"))
        or not is_exact(record.get("price"))
        or not is_exact(record.get("fee"))
    ):
        return "Fill must specify its ID, execution timestamp, price, fee and currency"
    return None


def run_error(run: dict) -> str | None:
    if not is_name(run.get("basis")) or not is_name(run.get("currency")):
        return "Accounting basis or quote currency is missing"
    if not is_exact(run.get("multiplier")) or not is_exact(
        run.get("initial_position", 0)
    ):
        return "Multiplier or starting position is missing or invalid"
    if "instrument" in run and not is_name(run["instrument"]):
        return "Instrument ID must be a nonempty string"
    checkpoints = run.get("checkpoints")
    if (
        not isinstance(checkpoints, list)
        or not checkpoints
        or not all(is_name(name) for name in checkpoints)
        or len(set(checkpoints)) != len(checkpoints)
    ):
        return "Required checkpoint IDs must be nonempty and unique"
    records = run.get("records")
    if not isinstance(records, list) or not records:
        return "Ordered evidence records are missing"
    submissions = {}
    last_fill_time = None
    for index, record in enumerate(records):
        error = record_error(record)
        if error is not None:
            return f"Record {index}: {error}"
        if record["kind"] == "submit":
            submissions.setdefault(
                record["order"], record.get("event_ns", record["ts_ns"])
            )
        elif record["kind"] == "fill":
            event_time = record["event_ns"]
            if event_time < submissions.get(record["order"], event_time):
                return f"Record {index}: Fill event time precedes its submission"
            if last_fill_time is not None and event_time < last_fill_time:
                return f"Record {index}: Fill event times are out of order"
            last_fill_time = event_time
    if records[-1]["kind"] != "checkpoint":
        return "The evidence horizon must end at a required checkpoint"
    return None
