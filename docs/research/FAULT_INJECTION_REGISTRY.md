# RIFT-Bench Fault-Injection and Mutation Registry

This registry catalogs all **35 trace fault-injection operators** implemented in `src/rift/mutations.py` and separates trace fault injection from **software mutation testing** of the verifier implementation (`benchmark/mutation_testing.py`).

## 1. Scientific Distinction

- **Trace fault injection (`src/rift/mutations.py`):** Applies controlled synthetic corruptions or semantic perturbations to qualified Capture v1 traces to test whether the verifier detects contradictions (`FAIL`), abstains on insufficient/malformed evidence (`INCONCLUSIVE`), and rejects out-of-scope conventions (`INCOMPARABLE`). Every injected fault is synthetic and must never be conflated with a native simulator defect.
- **Software mutation testing (`benchmark/mutation_testing.py`):** Injects controlled code defects into temporary isolated copies of `src/rift/conformance/_oracle.py` and `contracts.py` to test whether the test suite kills broken accounting, lifecycle, and qualification logic.

## 2. Trace Mutation Registry (35 Operators)

### 2.1 Execution & Economic Faults (Expected: `FAIL`)

| Mutation ID | Expected Verdict | Invariant | Preconditions | Transformation | Observability Assumptions & Limits |
| --- | --- | --- | --- | --- | --- |
| `MUT-DUP-FILL` | `FAIL` | `INV-ORD-03` | $\ge 1$ fill | Duplicate first fill verbatim | Fill IDs preserved; does not test distinct-ID double booking |
| `MUT-DROP-FILL-UNQUAL` | `FAIL` | `INV-ACC-01` | $\ge 1$ fill + checkpoints | Delete first fill without coverage gap | Independent native checkpoints; correlated drop is undetectable |
| `MUT-FILL-QTY` | `FAIL` | `INV-ACC-01` | $\ge 1$ fill | Halve first fill quantity | Downstream position/flow/orders observed; avoids overfill |
| `MUT-FILL-PRICE` | `FAIL` | `INV-ACC-02` | $\ge 1$ fill | Add `+1` to first fill price | Downstream gross_flow/PnL observed; delta $> 10^{-8}$ |
| `MUT-FILL-FEE` | `FAIL` | `INV-ACC-03` | $\ge 1$ fill | Add `+0.5` to first fill fee | Downstream fees/realized_net observed; delta $> 10^{-8}$ |
| `MUT-FILL-SIDE-INV` | `FAIL` | `INV-ORD-04` | $\ge 1$ fill | Negate first fill side | Submit and fill sides both recorded |
| `MUT-FILL-OVERFILL` | `FAIL` | `INV-ORD-04` | $\ge 1$ fill with submit | Set fill qty to `limit_qty + 1` | Parent submit quantity recorded |

### 2.2 Order Lifecycle Faults (Expected: `FAIL`)

| Mutation ID | Expected Verdict | Invariant | Preconditions | Transformation | Observability Assumptions & Limits |
| --- | --- | --- | --- | --- | --- |
| `MUT-FILL-AFTER-CANCEL` | `FAIL` | `INV-ORD-08` | `cancel_ack` with valid clock slot | Insert fill after `cancel_ack` | Skipped if fill `event_ns` conflicts with adjacent fills |
| `MUT-FILL-AFTER-REJECT` | `FAIL` | `INV-ORD-08` | `reject` with valid clock slot | Insert fill after `reject` | Skipped if fill `event_ns` conflicts with adjacent fills |
| `MUT-FILL-AFTER-FILLED` | `FAIL` | `INV-ORD-08` | Order reaches `FILLED` | Insert extra fill with distinct ID after completion | Tests post-`FILLED` terminal guard |
| `MUT-CANCEL-ACK-WITHOUT-REQ` | `FAIL` | `INV-ORD-05` | $\ge 1$ `accept` | Insert `cancel_ack` right after `accept` | Unsolicited cancels require explicit adapter qualification |
| `MUT-DOUBLE-SUBMIT` | `FAIL` | `INV-ORD-01` | $\ge 1$ `submit` | Duplicate first `submit` | Order IDs unique per run |
| `MUT-UNKNOWN-ORDER-FILL` | `FAIL` | `INV-ORD-02` | $\ge 1$ fill | Rewrite fill `order` to unsubmitted ID | All executions originate from in-horizon submissions |

### 2.3 Corrupted Native Checkpoints (Expected: `FAIL`)

| Mutation ID | Expected Verdict | Invariant | Preconditions | Transformation | Observability Assumptions & Limits |
| --- | --- | --- | --- | --- | --- |
| `MUT-CKPT-POSITION` | `FAIL` | `INV-ACC-01` | Checkpoint has `position` | Add `+1` to `actual.position` | Single-field position corruption |
| `MUT-CKPT-GROSS-FLOW` | `FAIL` | `INV-ACC-02` | Checkpoint has `gross_flow` | Add `+10` to `actual.gross_flow` | Single-field cash flow corruption |
| `MUT-CKPT-FEES` | `FAIL` | `INV-ACC-03` | Checkpoint has `fees` | Add `+1` to `actual.fees` | Single-field fee corruption |
| `MUT-CKPT-REALIZED-GROSS` | `FAIL` | `INV-ACC-04` | Checkpoint has `realized_gross` | Add `+5` to `actual.realized_gross` | Requires native realized gross PnL |
| `MUT-CKPT-REALIZED-NET` | `FAIL` | `INV-ACC-06` | Checkpoint has `realized_net` | Add `+5` to `actual.realized_net` | Requires native realized net PnL |
| `MUT-CKPT-ORDER-STATE` | `FAIL` | `INV-ORD-07` | Checkpoint has $\ge 1$ order | Flip order state (`CANCELED`/`OPEN`) | Requires complete native order map |
| `MUT-CKPT-ORDER-EXEC` | `FAIL` | `INV-ORD-07` | Checkpoint has $\ge 1$ order | Add `+1/1000` to `executed` | Exact rational equality checked |
| `MUT-CKPT-GHOST-ORDER` | `FAIL` | `INV-ORD-07` | Checkpoint has `orders` | Inject unsubmitted `__ghost__` order | Detects spurious broker state entries |

### 2.4 Temporal, Structural & Qualification Abstentions (Expected: `INCONCLUSIVE`)

| Mutation ID | Expected Verdict | Invariant | Preconditions | Transformation | Observability Assumptions & Limits |
| --- | --- | --- | --- | --- | --- |
| `MUT-DROP-CHECKPOINT` | `INCONCLUSIVE` | `INV-QUAL-04` | Ends at checkpoint | Delete final checkpoint record | Tests missing-checkpoint abstention |
| `MUT-REORDER-CHECKPOINTS` | `INCONCLUSIVE` | `INV-QUAL-04` | $\ge 2$ checkpoints | Swap first two IDs in `run.checkpoints` | Tests misaligned checkpoint declaration |
| `MUT-UNRECONCILED-TAIL` | `INCONCLUSIVE` | `INV-QUAL-04` | $\ge 1$ record | Append `submit` after final checkpoint | Horizon must end at required checkpoint |
| `MUT-TS-REGRESSION` | `INCONCLUSIVE` | `INV-CLK-02` | $\ge 2$ records | Set `records[1].ts_ns < records[0].ts_ns` | Observation clock nondecreasing |
| `MUT-FILL-EVENT-BEFORE-SUBMIT` | `INCONCLUSIVE` | `INV-CLK-05` | Fill with submit | Set fill `event_ns < submit_time` | Causal fill-after-submit clock |
| `MUT-EVENT-AFTER-OBS` | `INCONCLUSIVE` | `INV-CLK-03` | $\ge 1$ fill | Set fill `event_ns = ts_ns + 1` | Source time cannot follow observation |
| `MUT-MISSING-CKPT-FIELD` | `INCONCLUSIVE` | `INV-QUAL-05` | Clean run + `realized_gross` | Delete `realized_gross` & `realized_net` | Missing observation never coerced to zero |
| `MUT-DECLARED-COVERAGE-GAP` | `INCONCLUSIVE` | `INV-QUAL-03` | $\ge 1$ fill | Delete fill + append `run.coverage` reason | Coalesced/incomplete evidence abstains |
| `MUT-FLOAT-COERCION` | `INCONCLUSIVE` | `INV-QUAL-01` | $\ge 1$ submit | Replace exact string qty with `float` | Prevents float rounding ambiguity |

### 2.5 Unsupported Accounting Semantics (Expected: `INCOMPARABLE`)

| Mutation ID | Expected Verdict | Invariant | Preconditions | Transformation | Observability Assumptions & Limits |
| --- | --- | --- | --- | --- | --- |
| `MUT-MIXED-CURRENCY` | `INCOMPARABLE` | `INV-QUAL-06` | $\ge 1$ fill | Change fill currency to `OTHER_CCY` | Single quote currency only in v1 |
| `MUT-NONPOS-MULTIPLIER` | `INCOMPARABLE` | `INV-QUAL-06` | Any valid run | Set `multiplier = "0"` | Positive linear multiplier required |
| `MUT-UNSUPPORTED-BASIS` | `INCOMPARABLE` | `INV-QUAL-06` | Any valid run | Set `basis = "linear_fifo"` | Only `linear_average_cost` in v1 |
| `MUT-NONFLAT-INIT` | `INCOMPARABLE` | `INV-QUAL-06` | Any valid run | Set `initial_position = "1"` | Flat initialization required in v1 |
| `MUT-MIXED-INSTRUMENT` | `INCOMPARABLE` | `INV-QUAL-06` | $\ge 1$ fill | Set run `SYM_A` and fill `SYM_B` | Single instrument per run in v1 |

## 3. Software Mutation Testing of Verifier Implementation

Executed via `benchmark/mutation_testing.py` over isolated temporary copies of `src/rift/conformance/` (22 targeted accounting, lifecycle, and qualification mutants across `_oracle.py` and `contracts.py`):

- **Initial run (`m32-sw-mutants`):** 20/22 killed (90.9%). Two surviving mutants revealed real test-suite gaps:
  - `SWM-04` (disable order overfill check): survived because no existing unit test asserted a reconciled single-fill overfill where `actual` matched the overfilled quantity.
  - `SWM-18` (disable `event_ns > ts_ns` check in `contracts.py`): survived because `_oracle.py` provided defense-in-depth after the basis check, and no test checked contract-layer temporal rejection preceding `INCOMPARABLE` basis checks.
- **Post-hardening run (`m32-sw-mutants-v2`):** After adding `test_reconciled_single_fill_overfill_fails_lifecycle` and `test_future_event_ns_qualified_by_contract_before_basis_incomparability` in `tests/unit/test_oracle_audit.py`, all **22/22 mutants were killed (100.0%)** with zero surviving mutants.
- **10,000-scenario development campaign (`m32-10k-dev`):** 4,000 clean controls + 4,500 mutations across all 35/35 registry operators + 1,500 metamorphic transformations executed in 13.84s (722.7 scenarios/s) with 100% dual-oracle agreement and 0 failures.
