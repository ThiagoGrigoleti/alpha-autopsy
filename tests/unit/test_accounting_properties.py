"""Qualified linear cases with exact cash and realized PnL expectations."""

from fractions import Fraction

from hypothesis import given, settings
from hypothesis import strategies as st

from rift.conformance import verify_run


def qualified_run(steps, multiplier, *, split_open):
    records, points, orders = [], [], {}
    fees = Fraction()

    def emit(kind, **fields):
        records.append({"kind": kind, "ts_ns": len(records), **fields})

    for index, (qty, price, fee, position, flow, realized) in enumerate(steps):
        order = str(index)
        side = 1 if qty > 0 else -1
        emit("submit", order=order, side=side, qty=abs(qty))
        pieces = 2 if index == 0 and split_open else 1
        for part in range(pieces):
            emit(
                "fill",
                order=order,
                side=side,
                id=f"{order}:{part}",
                qty=str(Fraction(abs(qty), pieces)),
                price=str(price),
                fee=str(fee / pieces),
                currency="USD",
                event_ns=len(records),
            )
        fees += fee
        orders[order] = {"state": "FILLED", "executed": str(abs(qty))}
        points.append(f"point-{index}")
        emit(
            "checkpoint",
            id=points[-1],
            actual={
                "position": position,
                "gross_flow": str(flow),
                "fees": str(fees),
                "realized_gross": str(realized),
                "realized_net": str(realized - fees),
                "orders": orders.copy(),
            },
        )
    return {
        "basis": "linear_average_cost",
        "multiplier": multiplier,
        "currency": "USD",
        "coverage": [],
        "checkpoints": points,
        "records": records,
    }


@settings(max_examples=96, derandomize=True, database=None, deadline=None)
@given(
    sign=st.sampled_from([-1, 1]),
    opening=st.integers(min_value=2, max_value=100),
    reverse=st.integers(min_value=1, max_value=100),
    multiplier=st.integers(min_value=1, max_value=100),
    price_ticks=st.lists(st.integers(1, 10_000), min_size=4, max_size=4),
    fee_ticks=st.lists(st.integers(-40, 40), min_size=4, max_size=4),
    data=st.data(),
)
def test_partial_close_reversal_and_cost_conserve(
    sign, opening, reverse, multiplier, price_ticks, fee_ticks, data
):
    closed = data.draw(st.integers(1, opening - 1), label="partial close quantity")
    left = opening - closed
    prices = [Fraction(ticks, 100) for ticks in price_ticks]
    fees = [Fraction(ticks, 100) for ticks in fee_ticks]
    enter, reduce, turn, flatten = prices
    positions = (sign * opening, sign * left, -sign * reverse, 0)
    qty = (sign * opening, -sign * closed, -sign * (left + reverse), sign * reverse)
    flow = [
        -multiplier * sum(amount * price for amount, price in zip(qty[:n], prices[:n]))
        for n in range(1, 5)
    ]
    reduction = sign * closed * (reduce - enter) * multiplier
    reversal = reduction + sign * left * (turn - enter) * multiplier
    final = reversal - sign * reverse * (flatten - turn) * multiplier
    assert final == flow[-1]
    steps = list(
        zip(
            qty,
            prices,
            fees,
            positions,
            flow,
            (0, reduction, reversal, final),
            strict=True,
        )
    )

    unsplit = verify_run(qualified_run(steps, multiplier, split_open=False))
    split = verify_run(qualified_run(steps, multiplier, split_open=True))
    assert unsplit["status"] == split["status"] == "PASS"
    assert unsplit["snapshots"] == split["snapshots"]
