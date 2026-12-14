"""Optional Z3 SMT queue-feasibility checker for L2 MBP partial identification (M5.5).

Runs only with an ephemeral `uv run --with z3-solver` environment so the core
`rift-bench` wheel remains strictly zero-dependency.

Given an initial resting depth `D0` ahead of our order at price P, a sequence of
observed L2 events at P:
  - `("trade", q)`: public trade volume `q` executed at P (strictly consumes from front of queue)
  - `("cancel", d)`: net non-trade depth drop `d` at P (unknown split between cancellations
    ahead of our order `c_ahead` and behind our order `c_behind`, `c_ahead + c_behind = d`,
    subject to `0 <= c_ahead <= q_ahead`, `0 <= c_behind <= q_behind`)
  - `("add", a)`: new resting liquidity `a` added behind our order (`q_behind += a`)

Determines whether there EXISTS a valid hidden cancellation assignment `(c_ahead_k, c_behind_k)`
such that `q_ahead == 0` at the moment of our maker fill (`SAT` = feasible, NOT proof that it
was the actual history!) versus `UNSAT` (proven impossible under price-time priority!).
"""

from __future__ import annotations

from fractions import Fraction
from typing import Any


def check_l2_queue_feasibility_z3(
    initial_ahead: Fraction | int,
    initial_behind: Fraction | int,
    events: list[tuple[str, Fraction | int]],
) -> dict[str, Any]:
    """Solve exact L2 queue-clearing feasibility via Z3 `QF_LRA`."""
    import z3  # optional research dependency

    s = z3.Solver()
    q_ahead = z3.RealVal(str(Fraction(initial_ahead)))
    q_behind = z3.RealVal(str(Fraction(initial_behind)))
    vars_info: list[tuple[str, Any, Any]] = []

    for step, (kind, raw_amt) in enumerate(events):
        amt = z3.RealVal(str(Fraction(raw_amt)))
        if kind == "trade":
            # Trades consume strictly from front of queue (ahead first, then our order/behind)
            next_ahead = z3.Real(f"ahead_{step}")
            s.add(next_ahead == z3.If(q_ahead >= amt, q_ahead - amt, z3.RealVal(0)))
            q_ahead = next_ahead
        elif kind == "cancel":
            c_a = z3.Real(f"c_ahead_{step}")
            c_b = z3.Real(f"c_behind_{step}")
            s.add(c_a >= 0, c_b >= 0, c_a + c_b == amt)
            s.add(c_a <= q_ahead, c_b <= q_behind)
            q_ahead = q_ahead - c_a
            q_behind = q_behind - c_b
            vars_info.append((f"step_{step}", c_a, c_b))
        elif kind == "add":
            q_behind = q_behind + amt
        else:
            raise ValueError(f"Unknown L2 queue event kind: {kind!r}")

    # Feasibility condition: can q_ahead reach 0?
    s.add(q_ahead == 0)
    outcome = s.check()
    if outcome == z3.sat:
        m = s.model()
        witness = {
            name: {"c_ahead": str(m.eval(ca)), "c_behind": str(m.eval(cb))}
            for name, ca, cb in vars_info
        }
        return {
            "solver": "z3-QF_LRA",
            "status": "SAT_FEASIBLE",
            "note": "At least one cancellation split makes q_ahead=0 feasible; does NOT prove actual execution history.",
            "witness": witness,
        }
    return {
        "solver": "z3-QF_LRA",
        "status": "UNSAT_IMPOSSIBLE",
        "note": "No valid cancellation split can clear queue ahead under price-time priority.",
        "witness": None,
    }


def run_z3_queue_validation() -> dict[str, Any]:
    """Run controlled SAT (feasible) and UNSAT (impossible) L2 queue-feasibility checks."""
    # Case 1 (UNSAT): 10 ahead, 0 behind, trade 4, cancel 3 -> max reduction is 7 < 10 -> IMPOSSIBLE
    c1 = check_l2_queue_feasibility_z3(10, 0, [("trade", 4), ("cancel", 3)])
    # Case 2 (SAT): 10 ahead, 5 behind, trade 4, cancel 6 -> feasible if all 6 cancels were ahead!
    c2 = check_l2_queue_feasibility_z3(10, 5, [("trade", 4), ("cancel", 6)])
    # Case 3 (UNSAT): 10 ahead, 2 behind, add 8 behind, cancel 5, trade 4 -> max ahead drop = 9 < 10 -> IMPOSSIBLE
    c3 = check_l2_queue_feasibility_z3(10, 2, [("add", 8), ("cancel", 5), ("trade", 4)])
    # Case 4 (SAT): 10 ahead, 2 behind, add 8 behind, cancel 6, trade 4 -> feasible (6 ahead + 4 trade = 10)
    c4 = check_l2_queue_feasibility_z3(10, 2, [("add", 8), ("cancel", 6), ("trade", 4)])
    ok = (
        c1["status"] == "UNSAT_IMPOSSIBLE"
        and c2["status"] == "SAT_FEASIBLE"
        and c3["status"] == "UNSAT_IMPOSSIBLE"
        and c4["status"] == "SAT_FEASIBLE"
    )
    return {
        "all_expected": ok,
        "cases": {"c1_unsat": c1, "c2_sat": c2, "c3_unsat": c3, "c4_sat": c4},
    }


if __name__ == "__main__":
    import json

    res = run_z3_queue_validation()
    print(json.dumps(res, indent=2, sort_keys=True))
    raise SystemExit(0 if res["all_expected"] else 1)
