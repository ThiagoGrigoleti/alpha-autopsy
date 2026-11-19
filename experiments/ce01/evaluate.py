"""Reconcile one linear, single-order, single-currency ledger without an engine."""

from decimal import Decimal, InvalidOperation


def verdict(status, reason, **details):
    return {"status": status, "reason": reason, **details}


def reconcile(config, run):
    try:
        return _reconcile(config, run)
    except (KeyError, TypeError, ValueError, InvalidOperation, OverflowError) as error:
        return verdict(
            "INCONCLUSIVE", f"Invalid or missing trace fields ({type(error).__name__})."
        )


def _reconcile(config, run):
    if config["balance_basis"] not in {"gross", "net"} or run["order"]["side"] not in {
        "BUY",
        "SELL",
    }:
        return verdict(
            "INCOMPARABLE",
            "The balance basis or order side is outside this ledger contract.",
        )
    if run["coverage_issues"] or not run["checkpoints"]:
        return verdict(
            "INCONCLUSIVE",
            "Fill or checkpoint coverage was not established.",
            coverage_issues=run["coverage_issues"],
        )

    order = run["order"]
    submitted = order["submitted_ns"]
    snapshots = run["checkpoints"]
    cuts = [row["ts_ns"] for row in snapshots]
    if cuts != sorted(set(cuts)) or cuts[0] < submitted:
        return verdict("INCONCLUSIVE", "Accounting checkpoint timestamps are invalid.")

    fills = run["fills"]
    if any(event["fee_currency"] != config["fee_currency"] for event in fills):
        return verdict(
            "INCOMPARABLE", "A fill fee is outside the configured ledger currency."
        )
    observations = [event["observed_ns"] for event in fills]
    if observations != sorted(observations) or any(
        event["order_id"] != order["id"]
        or not submitted <= event["event_ns"] <= event["observed_ns"] <= cuts[-1]
        for event in fills
    ):
        return verdict(
            "INCONCLUSIVE",
            "Fill identity, causality, or observation coverage is invalid.",
        )

    starting = Decimal(config["starting_balance"])
    sign = 1 if order["side"] == "BUY" else -1
    order_qty = Decimal(order["quantity"])
    if not starting.is_finite() or not order_qty.is_finite() or order_qty <= 0:
        return verdict("INCONCLUSIVE", "Invalid starting balance or order quantity.")

    findings = []
    expected = []
    qty = notional = fees = Decimal(0)
    cursor = 0
    for state in snapshots:
        cut = state["ts_ns"]
        while cursor < len(fills) and fills[cursor]["observed_ns"] <= cut:
            event = fills[cursor]
            size, px, fee = (
                Decimal(event[key]) for key in ("quantity", "price", "fee")
            )
            if (
                not all(value.is_finite() for value in (size, px, fee))
                or size <= 0
                or px <= 0
            ):
                return verdict(
                    "INCONCLUSIVE", "A fill has an invalid quantity, price, or charge."
                )
            qty += size
            notional += size * px
            fees += fee
            cursor += 1
        if qty > order_qty:
            findings.append(
                {
                    "ts_ns": cut,
                    "field": "overfill",
                    "expected": str(order_qty),
                    "actual": str(qty),
                }
            )
        balance = starting - sign * notional
        if config["balance_basis"] == "net":
            balance -= fees
        metrics = {
            "order_filled": qty,
            "position": sign * qty,
            "balance": balance,
            "fees": fees,
        }
        status = "FILLED" if qty >= order_qty else "PARTIAL" if qty else "OPEN"
        expected.append(
            {
                "ts_ns": cut,
                "order_status": status,
                **{k: str(v) for k, v in metrics.items()},
            }
        )
        for field, value in metrics.items():
            actual = Decimal(state[field])
            if not actual.is_finite():
                return verdict("INCONCLUSIVE", f"Non-finite native {field}.")
            if abs(value - actual) > Decimal("0.00000001"):
                findings.append(
                    {
                        "ts_ns": cut,
                        "field": field,
                        "expected": str(value),
                        "actual": str(actual),
                    }
                )
        if status != state["order_status"]:
            findings.append(
                {
                    "ts_ns": cut,
                    "field": "order_status",
                    "expected": status,
                    "actual": state["order_status"],
                }
            )

    return verdict(
        "FAIL" if findings else "PASS",
        "Event-derived values disagree with reported state."
        if findings
        else "Event-derived values reconcile at every checkpoint.",
        expected=expected,
        findings=findings,
    )
