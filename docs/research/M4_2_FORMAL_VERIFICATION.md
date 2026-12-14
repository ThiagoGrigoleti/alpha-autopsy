# M4.2 — Formal Verification & Exhaustive Bounded Model Checking Report

**Artifact:** `D:\Projetos\_artifacts\rift-bench\formal\m42-run\m42_formal_verification.json`  
**SHA-256:** `bd04d00d420e8e70cc82e38c2fc544b65a26e144c350b12ef7ab07431aa379a2`  
**Core dependency impact:** Zero (`pyproject.toml` remains `dependencies = []`; `z3-solver` runs only as an isolated optional research dependency via `uv run --with z3-solver`).

---

## 1. Methodological Separation: Bounded Model Checking vs. Unbounded SMT Proofs

This verification study strictly separates two classes of formal guarantees:

1. **Exhaustive Explicit-State Bounded Model Checking (BMC):** Explores *every* reachable state and transition within explicitly stated finite bounds (order count, limit quantity, fill sequence length, and rational value domain) and directly tests the executable production implementation (`rift.conformance._oracle.Ledger`, `verify_run`) against declarative formal specifications. **BMC proves absence of counterexamples strictly within the declared bounds—it is NOT an unbounded general proof.**
2. **Unbounded Single-Step SMT Symbolic Proofs (`z3-solver` 5.5.0, `QF_NRA`):** Encodes the exact real-arithmetic transition relation of `linear_average_cost` and proves universal (`forall`) single-step inductive preservation across all positive reals $v, p, M \in \mathbb{R}_{>0}$ and arbitrary signed fees $\phi \in \mathbb{R}$ by confirming unsatisfiability (`unsat`) of each property's negation. Combined with the trivial flat base case ($q_0 = B_0 = F_0 = \Phi_0 = P_0 = 0$), mathematical induction lifts single-step preservation to arbitrary finite fill sequences of the modeled transition relation.

---

## 2. Third Independent Accounting Formulation: Epoch-Conservation Oracle

To break specification/implementation correlation between `scenarios.py:_Tracker` and `_oracle.py:Ledger` (`M4-AUD-03`), `experiments/m4_formal/epoch_conservation_oracle.py` (verified via AST test to have zero imports from `rift` or `tests`) implements a third mathematically distinct derivation:

- **Oracle 1 (`_oracle.py:Ledger`):** Imperative mutable scalar carrying basis $B_k$ and incremental `self.pnl += ...` accumulator.
- **Oracle 2 (`tests/reference/reference_oracle.py`):** Immutable functional `OpenLot` pool scaling every open lot pro-rata by $(1 - c_k/|q_{k-1}|)$.
- **Oracle 3 (`epoch_conservation_oracle.py`):** Zero `OpenLot` pool and **zero incremental PnL accumulator**. Segments fills into zero-crossing position epochs, computes surviving carrying cost $B_n$ of the active epoch solely via backward suffix products of multiplicative reduction retention ratios $\rho_r = |q_r|/|q_{r-1}|$, and derives realized gross PnL algebraically from the conservation law (`INV-ACC-07`):
  $$P_n^{\text{gross}} := F_n + \operatorname{sgn}(q_n) \cdot B_n \cdot M$$

---

## 3. Verification Results

### 3.1 Order Lifecycle Bounded Model Checking (`experiments/m4_formal/lifecycle_bmc.py`)

| Model | Bounds | Explored States | Explored Transitions | Valid / Invalid | Counterexamples | Runtime |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| Single-Order Lifecycle BMC | $Q \in \{1, 2, 3, 4\}$, unit fill step | 46 | 524 | 150 / 374 | **0** | 0.05s |
| Multi-Order Interleaved BMC | $K = 2$ concurrent orders (`o1`, `o2`), $Q_1 = Q_2 = 2$ | 121 ($11^2$) | 1,900 | 690 / 1,210 | **0** | 0.06s |

Note on $11^2 = 121$ states for $Q = 2$: Each order has 11 distinct `(state, pending_cancel, executed)` states—unsubmitted (`None`) plus the 9 declared control states, with `(CANCELED, False)` splitting into `executed = 0` (canceled unfilled) and `executed = 1` (canceled after partial fill).

**Verified single-order and multi-order properties (all `True`, 0 counterexamples):**
- `P1`: No execution accepted after any terminal state (`FILLED`, `CANCELED`, `REJECTED`).
- `P2`: $0 \le \text{executed} \le \text{limit\_qty}$ across all reachable states.
- `P3`: `cancel_ack` rejected unless `pending_cancel == True` and `state in {OPEN, PARTIAL}`.
- `P4`: Duplicate fill IDs rejected in every reachable state, including **cross-order** duplicate fill IDs (`o1` fill ID reused on `o2`).
- `P5`: `reject` cannot retroactively invalidate any partial or complete execution.
- `P6`: Fill/cancel races preserve quantity conservation, allow late `cancel_reject` on `(FILLED, True)`, and reject `cancel_ack` on `(FILLED, True)`.
- `P7`: Zero invalid transitions from any reachable state ever yield `verify_run(...)["status"] == "PASS"`.
- `P8`: All 9 declared reachable control states are reached; all 3 declared unreachable states `(SUBMITTED, True)`, `(CANCELED, True)`, `(REJECTED, True)` are confirmed unreachable.
- `P9`: Executable production `Ledger` matches the declarative formal transition relation on 100% of explored states and transitions.

### 3.2 Bounded Three-Oracle Accounting Model Checking (`experiments/m4_formal/accounting_bmc.py`)

| Domain | Exact Bounds | Sequences Checked | Metamorphic Checks | Counterexamples | Runtime |
| --- | --- | ---: | ---: | ---: | ---: |
| Domain A | Lengths $1..3$, $s \in \{-1,+1\}$, $v \in \{1,2,3\}$, $p \in \{10,13\}$, $M \in \{1, 5/2, 1/3\}$ | 2,196 | — | **0** | — |
| Domain B | Length $4$ exhaustive, $s \in \{-1,+1\}$, $v \in \{1,3\}$, $p \in \{10,12\}$, $M = 1/3$ | 4,096 | — | **0** | — |
| Domain C | Length $2$ exhaustive over $\phi \in \{-1/2, 0, 1/2\}$: sign reflection, qty scale ($3/4$), mult scale ($7/3$) | — | 1,296 | **0** | — |
| **Total** | | **6,292** | **1,296** | **0** | **2.42s** |

Every accounting regime was exhaustively exercised: opens/adds, partial closes, exact flattens, long-to-short and short-to-long reversals, reopens after flat, maker rebates, and fractional multipliers. All three structurally independent oracles agreed identically on 6,292 / 6,292 sequences.

### 3.3 Unbounded Single-Step Z3 SMT Proofs (`experiments/m4_formal/smt_z3_proof.py`)

Executed with Z3 `5.5.0` over exact real arithmetic (`QF_NRA`) in `0.35s`:

| Proof ID | Formal Statement | Negation Check | Status |
| --- | --- | --- | --- |
| `SMT-01` | Inductive preservation of `INV-ACC-07` ($F + \operatorname{sgn}(q) B M = P^{\text{gross}}$), $B \ge 0$, and $q = 0 \implies B = 0$ across all 4 regimes | `unsat` | **PROVED** |
| `SMT-02` | Flat-position cash equivalence (`INV-ACC-08`): $q' = 0 \implies P'^{\text{gross}} = F'$ and $P'^{\text{net}} = F' - \Phi'$ | `unsat` | **PROVED** |
| `SMT-03` | Single-step long/short sign reflection symmetry (`INV-ACC-09`) | `unsat` | **PROVED** |
| `SMT-04` | Single-step homogeneity under arbitrary positive real quantity & fee scaling $k > 0$ (`MR-4`) | `unsat` | **PROVED** |
| `SMT-05` | Single-step scaling under arbitrary positive real multiplier & fee scaling $m > 0$ (`MR-5`) | `unsat` | **PROVED** |
| `SMT-06` | Unbounded equivalence of splitting any fill $(v_1 + v_2, p, \phi_1 + \phi_2)$ into two same-price fills across all regimes including zero-crossings (`MR-1`) | `unsat` | **PROVED** |

---

## 4. Assumptions, Unsupported Cases & Formal Qualifications

- **Supported scope:** Single linear instrument, $M \in \mathbb{Q}_{>0}$, single quote currency, flat initial position $q_0 = 0$, average-cost carrying basis (`linear_average_cost`).
- **Explicitly unsupported:** FIFO/LIFO/specific-lot tax accounting, inverse/quanto contracts, multi-currency collateral/FX conversion, funding/borrowing carry, corporate actions, non-flat starting positions.
- **Coverage gap formalization (`M4-AUD-08`):** Capture v1 short-circuits non-empty `coverage` to `INCONCLUSIVE`. Formally, missing events can explain *accounting/state-progression discrepancies* (gap-explainable), whereas *gap-invariant* contradictions (duplicate fill IDs, nonpositive fill qty/price, fill side contradicting submit side, executed quantity exceeding submitted quantity) remain illegal under any extension of the event stream. Under Capture v1 (`AUD-05`), `coverage` precedence is intentionally preserved for backward compatibility and documented as a known observation boundary.
