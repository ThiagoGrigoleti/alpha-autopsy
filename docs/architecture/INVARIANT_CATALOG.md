# RIFT-Bench Invariant Catalog and Oracle Audit Specification

This document formalizes the supported financial accounting, order-lifecycle, temporal-qualification, and differential-comparison invariants of Capture v1 (`schema_version: 1`, `basis: linear_average_cost`), and records the findings of the M3.1 adversarial audit of `src/rift/conformance/`.

## 1. Formal Accounting Model (`linear_average_cost`)

Let a qualified scenario operate on a single linear instrument with fixed contract multiplier $M \in \mathbb{Q}_{>0}$ and quote currency $C$, starting from a flat initial position ($q_0 = 0$) and empty order registry.

For each fill event $k = 1, \dots, n$ in capture order, with side $s_k \in \{+1, -1\}$, quantity $v_k \in \mathbb{Q}_{>0}$, execution price $p_k \in \mathbb{Q}_{>0}$, and signed fee $\phi_k \in \mathbb{Q}$ (positive for charge, negative for rebate) in currency $C$, define the signed execution quantity $\Delta_k = s_k v_k$.

### 1.1 State Variables

At step $k$ (with $q_0 = B_0 = F_0 = \Phi_0 = P_0^{\text{gross}} = P_0^{\text{net}} = 0$):

1. **Signed Position** (`INV-ACC-01`):
   $$q_k = q_{k-1} + \Delta_k = \sum_{j=1}^{k} s_j v_j$$

2. **Gross Cash Flow** (`INV-ACC-02`):
   $$F_k = F_{k-1} - \Delta_k p_k M = -M \sum_{j=1}^{k} s_j v_j p_j$$

3. **Accumulated Signed Fees** (`INV-ACC-03`):
   $$\Phi_k = \Phi_{k-1} + \phi_k = \sum_{j=1}^{k} \phi_j$$

4. **Carrying Cost Basis $B_k \ge 0$ and Realized Gross PnL $P_k^{\text{gross}}$** (`INV-ACC-04`, `INV-ACC-05`):
   - **Opening or adding to an existing side** ($q_{k-1} \cdot \Delta_k \ge 0$):
     $$B_k = B_{k-1} + v_k p_k, \qquad P_k^{\text{gross}} = P_{k-1}^{\text{gross}}$$
   - **Reducing, closing, or reversing across zero** ($q_{k-1} \cdot \Delta_k < 0$):
     Let $\bar{p}_{k-1} = B_{k-1} / |q_{k-1}|$ be the weighted average entry price of the open position, $c_k = \min(|q_{k-1}|, v_k)$ the closed quantity, and $\sigma_{k-1} = \operatorname{sgn}(q_{k-1}) \in \{+1, -1\}$.
     $$P_k^{\text{gross}} = P_{k-1}^{\text{gross}} + \sigma_{k-1} (p_k - \bar{p}_{k-1}) c_k M$$
     $$B_k = \begin{cases} |q_k| \bar{p}_{k-1} & \text{if } q_{k-1} q_k > 0 \text{ (partial close)} \\ 0 & \text{if } q_k = 0 \text{ (exact flatten)} \\ |q_k| p_k & \text{if } q_{k-1} q_k < 0 \text{ (reversal)} \end{cases}$$

5. **Realized Net PnL** (`INV-ACC-06`):
   $$P_k^{\text{net}} = P_k^{\text{gross}} - \Phi_k$$
   Capture v1 deducts all signed fees (including opening fees) immediately from realized net PnL; negative fees (rebates) increase realized net PnL.

### 1.2 Fundamental Conservation Laws

- **Cost-Flow-PnL Conservation Identity** (`INV-ACC-07`):
  For every $k \ge 0$, with $\operatorname{sgn}(0) = 0$:
  $$F_k + \operatorname{sgn}(q_k) \cdot B_k \cdot M = P_k^{\text{gross}}$$
  *Proof by induction.* Base $k=0$: $0 + 0 = 0$.
  - Open/add ($q_{k-1}\Delta_k \ge 0$): $\operatorname{sgn}(q_k) B_k - \operatorname{sgn}(q_{k-1}) B_{k-1} = s_k v_k p_k = \Delta_k p_k$. Adding $F_k = F_{k-1} - \Delta_k p_k M$ cancels $\Delta_k p_k M$, preserving $P_k^{\text{gross}} = P_{k-1}^{\text{gross}}$.
  - Partial/full close ($q_{k-1}\Delta_k < 0, v_k \le |q_{k-1}|$): $F_k = F_{k-1} + \sigma_{k-1} v_k p_k M$ and $\operatorname{sgn}(q_k) B_k = \sigma_{k-1}(|q_{k-1}| - v_k)\bar{p}_{k-1} = \sigma_{k-1} B_{k-1} - \sigma_{k-1} v_k \bar{p}_{k-1}$. Summing yields $P_{k-1}^{\text{gross}} + \sigma_{k-1}(p_k - \bar{p}_{k-1}) v_k M = P_k^{\text{gross}}$.
  - Reversal ($q_{k-1}\Delta_k < 0, v_k > |q_{k-1}|$): $F_k = F_{k-1} + \sigma_{k-1} v_k p_k M$ and $\operatorname{sgn}(q_k) B_k = -\sigma_{k-1}(v_k - |q_{k-1}|) p_k$. Summing yields $F_{k-1} + \sigma_{k-1}|q_{k-1}| p_k M = (P_{k-1}^{\text{gross}} - \sigma_{k-1} B_{k-1} M) + \sigma_{k-1}|q_{k-1}| p_k M = P_{k-1}^{\text{gross}} + \sigma_{k-1}(p_k - \bar{p}_{k-1})|q_{k-1}| M = P_k^{\text{gross}}$. $\square$

- **Flat-Position Cash Equivalence** (`INV-ACC-08`):
  Whenever $q_k = 0$, $B_k = 0$, so $P_k^{\text{gross}} = F_k$ and $P_k^{\text{net}} = F_k - \Phi_k$.

- **Pro-Rata Lot-Pool Equivalence (Reference Oracle Basis)**:
  Represent the open inventory in the current zero-crossing epoch as a tuple of positive lots $\{(u_i, r_i)\}_{i=1}^{m}$ with $\sum_i u_i = |q_{k-1}|$ and $\sum_i u_i r_i = B_{k-1}$. Closing quantity $c_k \le |q_{k-1}|$ proportionally scales each lot by $1 - \alpha$ where $\alpha = c_k / |q_{k-1}|$, realizing $\sum_i \alpha u_i (p_k - r_i) \sigma_{k-1} M = \sigma_{k-1} c_k (p_k - \bar{p}_{k-1}) M$ and leaving carrying cost $\sum_i (1 - \alpha) u_i r_i = |q_k| \bar{p}_{k-1}$. Reversals liquidate 100% of every lot and start a fresh opposite-sign epoch $\{((v_k - |q_{k-1}|), p_k)\}$. This provides a structurally distinct lot-level computation for the independent reference oracle (`tests/reference/reference_oracle.py`).

- **Long/Short Sign Reflection Symmetry** (`INV-ACC-09`):
  Negating every order and fill side ($s_k' = -s_k$) while preserving prices, quantities, multiplier, and fees maps $(q_k, F_k, \Phi_k, P_k^{\text{gross}}, P_k^{\text{net}}) \mapsto (-q_k, -F_k, \Phi_k, -P_k^{\text{gross}}, -P_k^{\text{gross}} - \Phi_k)$.

## 2. Formal Order Lifecycle FSM

Each order $o$ has immutable `(side, qty)` set at `submit`, monotonically nondecreasing `executed` ($0 \le \text{executed} \le \text{qty}$), and finite control state `(state, pending_cancel)`.

### 2.1 Reachable Control States

| Control State | `state` | `pending_cancel` | Terminal? |
| --- | --- | --- | --- |
| `S0` | `SUBMITTED` | `False` | No |
| `S1` | `OPEN` | `False` | No |
| `S2` | `OPEN` | `True` | No |
| `S3` | `PARTIAL` | `False` | No |
| `S4` | `PARTIAL` | `True` | No |
| `S5` | `FILLED` | `False` | Yes |
| `S6` | `FILLED` | `True` | Filled with in-flight cancel awaiting optional `cancel_reject` |
| `S7` | `CANCELED` | `False` | Yes |
| `S8` | `REJECTED` | `False` | Yes |

States `(SUBMITTED, True)`, `(CANCELED, True)`, and `(REJECTED, True)` are unreachable.

### 2.2 Complete Transition Matrix

| From State | `accept` | `reject` | `cancel_request` | `cancel_ack` | `cancel_reject` | `fill` (partial) | `fill` (complete) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `(SUBMITTED, F)` | `(OPEN, F)` | `(REJECTED, F)` | **FAIL** | **FAIL** | **FAIL** | `(PARTIAL, F)` | `(FILLED, F)` |
| `(OPEN, F)` | **FAIL** | **FAIL** | `(OPEN, T)` | **FAIL** | **FAIL** | `(PARTIAL, F)` | `(FILLED, F)` |
| `(OPEN, T)` | **FAIL** | **FAIL** | **FAIL** | `(CANCELED, F)` | `(OPEN, F)` | `(PARTIAL, T)` | `(FILLED, T)` |
| `(PARTIAL, F)` | **FAIL** | **FAIL** | `(PARTIAL, T)` | **FAIL** | **FAIL** | `(PARTIAL, F)` | `(FILLED, F)` |
| `(PARTIAL, T)` | **FAIL** | **FAIL** | **FAIL** | `(CANCELED, F)` | `(PARTIAL, F)` | `(PARTIAL, T)` | `(FILLED, T)` |
| `(FILLED, F)` | **FAIL** | **FAIL** | **FAIL** | **FAIL** | **FAIL** | **FAIL** | **FAIL** |
| `(FILLED, T)` | **FAIL** | **FAIL** | **FAIL** | **FAIL** | `(FILLED, F)` | **FAIL** | **FAIL** |
| `(CANCELED, F)` | **FAIL** | **FAIL** | **FAIL** | **FAIL** | **FAIL** | **FAIL** | **FAIL** |
| `(REJECTED, F)` | **FAIL** | **FAIL** | **FAIL** | **FAIL** | **FAIL** | **FAIL** | **FAIL** |

Notes on subtle semantics:
- **Implicit acceptance** (`INV-ORD-05`): A `fill` from `(SUBMITTED, F)` is permitted and transitions directly to `PARTIAL` or `FILLED`; a subsequent `accept` or `reject` is then rejected as `FAIL`.
- **Cancel/fill race** (`INV-ORD-06`): Fills arriving while `pending_cancel = True` remain valid; if they exhaust the order, the order transitions to `(FILLED, True)`, where a late `cancel_reject` is permitted (clearing `pending_cancel`) while `cancel_ack` is rejected as `FAIL`.
- **Cancel retry**: After `cancel_reject` clears `pending_cancel`, a subsequent `cancel_request` is allowed if the order is still `OPEN` or `PARTIAL`.

## 3. Stable Invariant Identifier Registry

| ID | Category | Invariant Statement | Violation Verdict |
| --- | --- | --- | --- |
| `INV-ACC-01` | Accounting | Observed `position` reconciles with $\sum s_j v_j$ within $10^{-8}$. | `FAIL` |
| `INV-ACC-02` | Accounting | Observed `gross_flow` reconciles with $-M \sum s_j v_j p_j$ within $10^{-8}$. | `FAIL` |
| `INV-ACC-03` | Accounting | Observed `fees` reconciles with $\sum \phi_j$ within $10^{-8}$. | `FAIL` |
| `INV-ACC-04` | Accounting | Observed `realized_gross` reconciles with average-cost lot closure within $10^{-8}$. | `FAIL` |
| `INV-ACC-05` | Accounting | Reversal carries excess quantity at crossing fill price without distorting prior basis. | `FAIL` |
| `INV-ACC-06` | Accounting | Observed `realized_net` reconciles with $P^{\text{gross}} - \Phi$ within $10^{-8}$. | `FAIL` |
| `INV-ACC-07` | Accounting | Internal conservation $F + \operatorname{sgn}(q) B M = P^{\text{gross}}$ holds identically. | Oracle self-check |
| `INV-ACC-08` | Accounting | Flat-position cash equivalence $q = 0 \implies F = P^{\text{gross}}$. | Oracle self-check |
| `INV-ACC-09` | Accounting | Exact long/short sign reflection symmetry on symmetric fill sequences. | Metamorphic |
| `INV-ORD-01` | Lifecycle | Every order ID is submitted at most once with $v > 0$ and $s \in \{-1, +1\}$. | `FAIL` |
| `INV-ORD-02` | Lifecycle | Every non-submit order event references an already-submitted order ID. | `FAIL` |
| `INV-ORD-03` | Lifecycle | Fill IDs are globally unique across all orders in a run. | `FAIL` |
| `INV-ORD-04` | Lifecycle | Each fill satisfies $v_k > 0$, $p_k > 0$, $s_k = s_{\text{order}}$, and $\text{executed} + v_k \le \text{qty}$. | `FAIL` |
| `INV-ORD-05` | Lifecycle | All state transitions obey the 9-state FSM matrix (including implicit acceptance). | `FAIL` |
| `INV-ORD-06` | Lifecycle | Cancel/fill races allow `cancel_reject` on `(FILLED, T)` and forbid `cancel_ack` on `FILLED`. | `FAIL` |
| `INV-ORD-07` | Lifecycle | Checkpoint `orders` map matches every submitted order's `state` and exact rational `executed`. | `FAIL` |
| `INV-ORD-08` | Lifecycle | Terminal orders (`FILLED`, `CANCELED`, `REJECTED`) accept no further fills or activations. | `FAIL` |
| `INV-CLK-01` | Temporal | All `ts_ns` and optional `event_ns` are exact Python `int` (excluding `bool`). | `INCONCLUSIVE` |
| `INV-CLK-02` | Temporal | Observation timestamps `ts_ns` are nondecreasing across all records. | `INCONCLUSIVE` |
| `INV-CLK-03` | Temporal | Source event time satisfies `event_ns <= ts_ns` on every record. | `INCONCLUSIVE` |
| `INV-CLK-04` | Temporal | Fill source times `event_ns` are nondecreasing across all fills in the run. | `INCONCLUSIVE` |
| `INV-CLK-05` | Temporal | Every fill's `event_ns` is $\ge$ its order's submission source time (`event_ns` or `ts_ns`). | `INCONCLUSIVE` |
| `INV-QUAL-01` | Qualification | Valid UTF-8 JSON with unique object keys, finite numbers, depth $\le 64$, and exact numeric strings ($\le 256$ chars, $|\text{exp}| \le 256$). | `INCONCLUSIVE` |
| `INV-QUAL-02` | Qualification | `schema_version` is integer `1`; if both `engine` and `backend` appear they must agree. | `INCOMPARABLE` / `INCONCLUSIVE` |
| `INV-QUAL-03` | Qualification | Declared non-empty `coverage` list abstains as `INCONCLUSIVE` without inferring missing events. | `INCONCLUSIVE` |
| `INV-QUAL-04` | Qualification | Required `checkpoints` are nonempty, unique, match observed checkpoint IDs in order, and end the horizon. | `INCONCLUSIVE` |
| `INV-QUAL-05` | Qualification | Missing checkpoint fields are tracked as `unavailable`; never coerced to zero. Contradictions elsewhere still yield `FAIL`. | `INCONCLUSIVE` / `FAIL` |
| `INV-QUAL-06` | Qualification | Supported semantics only: `basis == "linear_average_cost"`, `multiplier > 0`, `initial_position == 0`, single instrument, single quote currency. | `INCOMPARABLE` |
| `INV-QUAL-07` | Qualification | Earlier checkpoint contradictions are retained even if a subsequent lifecycle violation halts replay. | `FAIL` |
| `INV-DIFF-01` | Differential | Independent M1 verification runs on both sides; any side `FAIL` takes precedence over comparison. | `FAIL` |
| `INV-DIFF-02` | Differential | Both sides must `PASS` M1 verify and carry matching `provenance.comparison[scenario]` shared controls and `instrument`/`currency`/`basis`/`multiplier`/`checkpoints`. | `INCONCLUSIVE` |
| `INV-DIFF-03` | Differential | Ordered submit intents `(side, qty)` must match exactly; engine-local order IDs align by submit ordinal. | `INCONCLUSIVE` |
| `INV-DIFF-04` | Differential | Contrasting `fee_model` or `execution_model` labels retain observed differences but yield `INCONCLUSIVE` (`model_contrast=True`). | `INCONCLUSIVE` |
| `INV-DIFF-05` | Differential | Aligned events stop at the first structural divergence; aligned numeric fill/checkpoint fields use inclusive $10^{-8}$ tolerance and exact order maps. | `FAIL` / `PASS` |
| `INV-DIFF-06` | Differential | Internal provenance coherence: declared `provenance.comparison[scenario]` fields must not contradict run-level `instrument` or `settings.dataset_sha256` (hardened in M3.4). | `INCONCLUSIVE` |

## 4. Adversarial Audit Findings on the Packaged Core (`src/rift/conformance/`)

Audit baseline: `6e7d9178b6c5745623883e0ffba73f7c06577289`.

| Audit ID | Component | Observation | Severity | Disposition |
| --- | --- | --- | --- | --- |
| `AUD-01` | `_oracle.py` | Core average-cost arithmetic (`Ledger._fill`), reversal handling, fee sign conventions, and 9-state lifecycle FSM are mathematically sound and satisfy `INV-ACC-01`..`08` and `INV-ORD-01`..`08`. | Verified sound | Preserved; independently cross-checked against lot-pool reference oracle. |
| `AUD-02` | `contracts.py` / `_oracle.py` | Coprime exact-fraction denominator growth: `is_exact` bounds each individual fraction to 256 characters, but summing $N$ fills with distinct 254-digit coprime denominators causes $O(N^2)$ bit-length LCM blowup in `fractions.Fraction`. | Medium (resource exhaustion risk on hostile inputs) | Documented as a Track A/J adversarial DoS vector; benchmarked and tested in M3.6 without weakening exact rational arithmetic on valid traces. |
| `AUD-03` | `contracts.py` | `ts_ns` and `event_ns` check `type(x) is int` and `event_ns <= ts_ns`, allowing arbitrary negative integers and integers up to Python's 4300-digit JSON limit (`int_max_str_digits`), unlike `is_exact` which caps integers at $< 10^{256}$. | Low (boundary note) | Documented; negative relative timestamps are mathematically harmless for monotonicity checks, and 4300-digit JSON limit prevents unbounded parsing. |
| `AUD-04` | `contracts.py` | Non-fill lifecycle callbacks (`accept`, `reject`, `cancel_ack`, `cancel_reject`) check `event_ns <= ts_ns`, but do NOT check `event_ns >= submit_event_ns` or cross-callback `event_ns` monotonicity. | Low (matches Capture v1 text) | Explicitly documented as a Capture v1 boundary: only fill source times are required to be globally nondecreasing and $\ge$ submission source time. |
| `AUD-05` | `__init__.py` (`verify_run`) | Non-empty `coverage` short-circuits directly to `audit(run)` before `run_error(run)` and before `initial_position`/`instrument` checks, always returning `INCONCLUSIVE` with `coverage`. | Verified intentional (M4.0 `M4-AUD-08` qualification) | Preserved for Capture v1 compatibility; prevents missing-fill gaps from triggering false accounting `FAIL`s. Explicitly qualified in M4.0/M4.2: gap-invariant lifecycle contradictions (duplicate fill ID, negative qty/price, fill side mismatch, single-fill overfill) cannot be legalized by missing events and are masked whenever `coverage` is non-empty. |
| `AUD-06` | `contracts.py` / `_oracle.py` | Unknown extra keys inside `checkpoint.actual` (e.g., a typo like `"pnl"` instead of `"realized_gross"`) are ignored while the omitted standard field triggers `unavailable` → `INCONCLUSIVE`. | Low (usability note) | Documented; safely fails closed (`INCONCLUSIVE`) rather than falsely passing. |
| `AUD-07` | `_comparison_scope.py` | Caller-supplied `provenance.comparison[scenario]` metadata is compared by string equality only; internal contradictions between `provenance.comparison[scenario].instrument` and `run.instrument`, or between `input_sha256` and `settings.dataset_sha256`, are not currently rejected; when both sides `FAIL`, `reason` only names the left side; when right lacks `instrument`, reason says `"instrument differs"` instead of identifying the missing side. | Medium (Track F comparability integrity) | Scheduled for explicit hardening and regression tests in M3.4 (Track F). |
| `AUD-08` | `comparison.py` | Event-by-event alignment rejects traces that differ only by an optional `accept` record prior to an implicitly accepted first `fill` (Capture v1 permits implicit acceptance on first fill). | Low (strict structural semantics) | Documented explicitly as a strict structural alignment property of Differential v1; retained to avoid hiding genuine lifecycle differences across engines. |

## 5. Independence Limitations of the Reference Oracle

The independent reference oracle in `tests/reference/reference_oracle.py` is structurally isolated from `src/rift/`:
- It contains **zero imports** from `rift` or `experiments` (verified automatically by AST inspection in `tests/unit/test_oracle_audit.py`).
- It uses a **pure functional immutable lot-pool algorithm** (pro-rata scaling of open lots per zero-crossing epoch, recomputing `position` and `gross_flow` from raw fill history and computing `realized_gross` lot-by-lot) rather than the production oracle's imperative mutable `Ledger` with scalar `self.basis`.
- It uses an **explicit declarative FSM transition table** over `(state, pending_cancel, kind)` rather than procedural `if/elif` branching.

**Explicit scientific limitations:**
1. Both implementations were authored against the same Capture v1 specification document (`docs/architecture/CAPTURE_V1.md`); therefore, agreement between the two oracles tests implementation fidelity against the specification, **not** whether the specification itself matches an external exchange's proprietary convention (e.g., FIFO tax lots or mark-to-market daily settlement).
2. The reference oracle was implemented within the same research program and uses Python's `fractions.Fraction` exact rational arithmetic; correlated human/specification misunderstandings remain possible and are mitigated (though not eliminated) by hand-derived analytical controls and cross-checks with `decimal.Decimal` on terminating-decimal fixtures.
