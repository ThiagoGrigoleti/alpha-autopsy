"""Third independent mathematical accounting oracle: Epoch-Conservation formulation.

Design constraints for mathematical and structural independence:
- MUST NOT import any module from `rift` or `tests`.
- Does NOT maintain a mutable scalar `basis` (unlike Oracle 1: `rift.conformance._oracle.Ledger`).
- Does NOT maintain an `OpenLot` pool (unlike Oracle 2: `tests.reference.reference_oracle`).
- Does NOT incrementally accumulate `realized_gross += ...`.
- Instead, computes `position`, `gross_flow`, and `fees` directly as raw fill sums,
  decomposes fills into zero-crossing position epochs, computes carrying cost strictly
  via multiplicative retention weights over epoch-opening/adding fills, and derives
  `realized_gross` algebraically from the fundamental conservation law (INV-ACC-07):

      realized_gross := gross_flow + sgn(position) * carrying_cost * multiplier
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from fractions import Fraction


@dataclass(frozen=True)
class Fill:
    """Minimal exact rational fill tuple."""

    side: int  # +1 buy, -1 sell
    qty: Fraction
    price: Fraction
    fee: Fraction


@dataclass(frozen=True)
class AccountingSnapshot:
    """Exact rational accounting metrics derived by epoch-conservation."""

    position: Fraction
    gross_flow: Fraction
    fees: Fraction
    carrying_cost: Fraction
    realized_gross: Fraction
    realized_net: Fraction
    epoch_count: int


def _sgn(x: Fraction) -> int:
    if x > 0:
        return 1
    if x < 0:
        return -1
    return 0


def evaluate_fills_epoch_conservation(
    fills: Sequence[Fill],
    multiplier: Fraction,
) -> AccountingSnapshot:
    """Derive all five accounting metrics via position epochs and INV-ACC-07 conservation.

    Algorithm:
    1. Compute raw history sums:
         q_n = sum(s_j * v_j)
         F_n = -M * sum(s_j * v_j * p_j)
         Phi_n = sum(phi_j)
    2. Segment the fill stream into position epochs bounded by zero-touching or
       zero-crossing transitions. Only the final active (non-flat) epoch carries
       inventory at step n; closed epochs carry zero basis.
    3. Inside the active epoch, track each opening/adding contribution `(qty_add, price_add)`
       and each subsequent reduction retention factor `rho_r = |q_r| / |q_{r-1}|`.
       The surviving carrying cost of an add at index `a` is:
           qty_add * price_add * prod_{r > a, reduction} rho_r
       Summing over all adds in the active epoch yields carrying cost `B_n >= 0`.
    4. Derive realized gross PnL purely from conservation (no incremental PnL accumulator):
           P_n^gross = F_n + sgn(q_n) * B_n * M
           P_n^net   = P_n^gross - Phi_n
    """
    if multiplier <= 0:
        raise ValueError("multiplier must be strictly positive")

    # 1. Direct raw history sums
    total_position = sum((f.side * f.qty for f in fills), Fraction(0))
    total_gross_flow = -multiplier * sum(
        (f.side * f.qty * f.price for f in fills), Fraction(0)
    )
    total_fees = sum((f.fee for f in fills), Fraction(0))

    # 2. Identify position epochs by walking signed running position
    # Each element in active_epoch_events is ("add", qty, price) or ("reduce", retention_factor)
    running_pos = Fraction(0)
    active_events: list[tuple[str, Fraction, Fraction]] = []
    epoch_count = 0

    for f in fills:
        if f.side not in (-1, 1) or f.qty <= 0 or f.price <= 0:
            raise ValueError("Fill must have side in {-1, 1}, qty > 0, price > 0")
        delta = f.side * f.qty
        next_pos = running_pos + delta

        if running_pos == 0:
            # Start a brand-new epoch from flat
            epoch_count += 1
            active_events = [("add", f.qty, f.price)]
        elif running_pos * delta > 0:
            # Same-sign addition within current epoch
            active_events.append(("add", f.qty, f.price))
        else:
            # Opposite-sign fill: partial close, exact flatten, or reversal
            if next_pos == 0:
                # Exact flatten: active epoch terminates completely
                active_events = []
            elif running_pos * next_pos > 0:
                # Partial close: multiplicative retention factor rho = |next_pos| / |running_pos|
                rho = abs(next_pos) / abs(running_pos)
                active_events.append(("reduce", rho, Fraction(0)))
            else:
                # Reversal across zero: prior epoch closes, new opposite-sign epoch opens
                # with residual quantity |next_pos| at crossing fill price
                epoch_count += 1
                active_events = [("add", abs(next_pos), f.price)]

        running_pos = next_pos

    assert running_pos == total_position

    # 3. Compute carrying cost B_n via backward suffix product of retention factors
    carrying_cost = Fraction(0)
    suffix_retention = Fraction(1)
    surviving_qty = Fraction(0)
    for kind, a, b in reversed(active_events):
        if kind == "reduce":
            suffix_retention *= a
        else:
            # kind == "add": a = qty_add, b = price_add
            carrying_cost += a * b * suffix_retention
            surviving_qty += a * suffix_retention

    if surviving_qty != abs(total_position):
        raise AssertionError(
            f"Epoch quantity conservation violated: surviving={surviving_qty}, |pos|={abs(total_position)}"
        )

    # 4. Derive realized_gross purely via INV-ACC-07 conservation identity
    realized_gross = (
        total_gross_flow + _sgn(total_position) * carrying_cost * multiplier
    )
    realized_net = realized_gross - total_fees

    return AccountingSnapshot(
        position=total_position,
        gross_flow=total_gross_flow,
        fees=total_fees,
        carrying_cost=carrying_cost,
        realized_gross=realized_gross,
        realized_net=realized_net,
        epoch_count=epoch_count,
    )
