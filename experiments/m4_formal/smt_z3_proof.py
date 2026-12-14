"""Optional Z3 SMT symbolic verification of unbounded single-step accounting invariants.

Requires `z3-solver` in an isolated research environment (never a core runtime dependency).
Proves universal (`forall`) single-step inductive properties over exact real arithmetic
(QF_NRA) by checking unsatisfiability (`unsat`) of the negated invariant.
"""

from __future__ import annotations

from typing import Any


def run_z3_accounting_proofs() -> dict[str, Any]:
    """Run unbounded single-step SMT proofs of linear_average_cost accounting laws."""
    try:
        import z3
    except ImportError:
        return {
            "solver": "z3",
            "available": False,
            "reason": "z3-solver is not installed in the current interpreter",
            "proofs": {},
        }

    def _sgn(x: Any) -> Any:
        return z3.If(x > 0, z3.RealVal(1), z3.If(x < 0, z3.RealVal(-1), z3.RealVal(0)))

    def _abs(x: Any) -> Any:
        return z3.If(x >= 0, x, -x)

    def _step(
        q: Any,
        B: Any,
        F: Any,
        Phi: Any,
        P: Any,
        M: Any,
        s: Any,
        v: Any,
        p: Any,
        phi: Any,
    ):
        signed = s * v
        rem = q + signed
        avg = B / _abs(q)
        closed = z3.If(_abs(q) <= v, _abs(q), v)
        q_sgn = z3.If(q > 0, z3.RealVal(1), z3.RealVal(-1))

        B_next = z3.If(
            q * signed >= 0,
            B + v * p,
            _abs(rem) * z3.If(q * rem > 0, avg, p),
        )
        P_next = z3.If(
            q * signed >= 0,
            P,
            P + (p - avg) * closed * q_sgn * M,
        )
        F_next = F - signed * p * M
        Phi_next = Phi + phi
        return rem, B_next, F_next, Phi_next, P_next

    proofs: dict[str, dict[str, Any]] = {}

    def _prove(name: str, solver: Any, description: str) -> None:
        outcome = str(solver.check())
        proofs[name] = {
            "description": description,
            "negation_check": outcome,
            "proved": outcome == "unsat",
            "counterexample": str(solver.model()) if outcome == "sat" else None,
        }

    # Proof 1: Inductive preservation of INV-ACC-07: F + sgn(q)*B*M == P across ALL transitions
    q, B, F, Phi, P, M, s, v, p, phi = z3.Reals("q B F Phi P M s v p phi")
    s1 = z3.Solver()
    s1.add(M > 0, v > 0, p > 0, B >= 0, z3.Or(s == 1, s == -1))
    s1.add(z3.Implies(q == 0, B == 0))
    s1.add(F + _sgn(q) * B * M == P)  # Inductive hypothesis
    q1, B1, F1, _Phi1, P1 = _step(q, B, F, Phi, P, M, s, v, p, phi)
    # Negation of conclusion: INV-ACC-07 violated OR B1 < 0 OR (q1 == 0 and B1 != 0)
    s1.add(
        z3.Or(
            F1 + _sgn(q1) * B1 * M != P1,
            B1 < 0,
            z3.And(q1 == 0, B1 != 0),
        )
    )
    _prove(
        "SMT-01_inductive_INV_ACC_07_and_basis_nonneg",
        s1,
        "Unbounded inductive preservation of F + sgn(q)*B*M == P_gross, B >= 0, and q==0 => B==0 across all 4 fill regimes (open/add, partial close, exact flatten, reversal)",
    )

    # Proof 2: Flat-position equivalence INV-ACC-08: q1 == 0 => P1 == F1 and P1_net == F1 - Phi1
    s2 = z3.Solver()
    s2.add(M > 0, v > 0, p > 0, B >= 0, z3.Or(s == 1, s == -1))
    s2.add(z3.Implies(q == 0, B == 0))
    s2.add(F + _sgn(q) * B * M == P)
    q2, _B2, F2, Phi2, P2 = _step(q, B, F, Phi, P, M, s, v, p, phi)
    s2.add(q2 == 0)
    s2.add(z3.Or(P2 != F2, (P2 - Phi2) != (F2 - Phi2)))
    _prove(
        "SMT-02_flat_position_cash_equivalence_INV_ACC_08",
        s2,
        "Unbounded flat-position identity: q' == 0 implies P'_gross == F' and P'_net == F' - Phi'",
    )

    # Proof 3: Sign reflection symmetry INV-ACC-09 across single step
    s3 = z3.Solver()
    s3.add(M > 0, v > 0, p > 0, B >= 0, z3.Or(s == 1, s == -1))
    s3.add(z3.Implies(q == 0, B == 0))
    q_a, B_a, F_a, Phi_a, P_a = _step(q, B, F, Phi, P, M, s, v, p, phi)
    q_b, B_b, F_b, Phi_b, P_b = _step(-q, B, -F, Phi, -P, M, -s, v, p, phi)
    s3.add(
        z3.Or(
            q_b != -q_a,
            B_b != B_a,
            F_b != -F_a,
            Phi_b != Phi_a,
            P_b != -P_a,
        )
    )
    _prove(
        "SMT-03_sign_reflection_symmetry_INV_ACC_09",
        s3,
        "Unbounded single-step inductive preservation of long/short sign reflection symmetry",
    )

    # Proof 4: Linear quantity + fee scaling (MR-4) by arbitrary positive real k > 0
    k = z3.Real("k")
    s4 = z3.Solver()
    s4.add(M > 0, v > 0, p > 0, B >= 0, k > 0, z3.Or(s == 1, s == -1))
    s4.add(z3.Implies(q == 0, B == 0))
    q_a, B_a, F_a, Phi_a, P_a = _step(q, B, F, Phi, P, M, s, v, p, phi)
    q_k, B_k, F_k, Phi_k, P_k = _step(
        q * k, B * k, F * k, Phi * k, P * k, M, s, v * k, p, phi * k
    )
    s4.add(
        z3.Or(
            q_k != q_a * k,
            B_k != B_a * k,
            F_k != F_a * k,
            Phi_k != Phi_a * k,
            P_k != P_a * k,
        )
    )
    _prove(
        "SMT-04_linear_quantity_fee_scaling_MR4",
        s4,
        "Unbounded single-step homogeneity under arbitrary positive real quantity+fee scaling k > 0",
    )

    # Proof 5: Multiplier + fee scaling (MR-5) by arbitrary positive real m > 0
    m = z3.Real("m")
    s5 = z3.Solver()
    s5.add(M > 0, v > 0, p > 0, B >= 0, m > 0, z3.Or(s == 1, s == -1))
    s5.add(z3.Implies(q == 0, B == 0))
    q_a, B_a, F_a, Phi_a, P_a = _step(q, B, F, Phi, P, M, s, v, p, phi)
    q_m, B_m, F_m, Phi_m, P_m = _step(
        q, B, F * m, Phi * m, P * m, M * m, s, v, p, phi * m
    )
    s5.add(
        z3.Or(
            q_m != q_a,
            B_m != B_a,
            F_m != F_a * m,
            Phi_m != Phi_a * m,
            P_m != P_a * m,
        )
    )
    _prove(
        "SMT-05_multiplier_fee_scaling_MR5",
        s5,
        "Unbounded single-step scaling under arbitrary positive real multiplier+fee scaling m > 0",
    )

    # Proof 6: Same-price two-part fill splitting (MR-1): one fill (v1+v2, p, phi1+phi2) == two fills
    v1, v2, phi1, phi2 = z3.Reals("v1 v2 phi1 phi2")
    s6 = z3.Solver()
    s6.add(M > 0, v1 > 0, v2 > 0, p > 0, B >= 0, z3.Or(s == 1, s == -1))
    s6.add(z3.Implies(q == 0, B == 0))
    q_one, B_one, F_one, Phi_one, P_one = _step(
        q, B, F, Phi, P, M, s, v1 + v2, p, phi1 + phi2
    )
    q_mid, B_mid, F_mid, Phi_mid, P_mid = _step(q, B, F, Phi, P, M, s, v1, p, phi1)
    q_two, B_two, F_two, Phi_two, P_two = _step(
        q_mid, B_mid, F_mid, Phi_mid, P_mid, M, s, v2, p, phi2
    )
    s6.add(
        z3.Or(
            q_two != q_one,
            B_two != B_one,
            F_two != F_one,
            Phi_two != Phi_one,
            P_two != P_one,
        )
    )
    _prove(
        "SMT-06_same_price_fill_splitting_MR1",
        s6,
        "Unbounded equivalence of splitting any fill (v1+v2, p, phi1+phi2) into two consecutive fills at identical price p across all regimes including zero-crossing reversals",
    )

    return {
        "solver": "z3",
        "solver_version": z3.get_version_string(),
        "available": True,
        "theory": "QF_NRA (exact real arithmetic)",
        "all_proved": all(p["proved"] for p in proofs.values()),
        "proofs": proofs,
    }
