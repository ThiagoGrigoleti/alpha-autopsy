# M4.3 — Counterexample Fidelity & Structured Diagnostic Semantics

**Artifact:** `D:\Projetos\_artifacts\rift-bench\counterexamples\m43-fidelity\m43_fidelity_report.json`  
**Implementation:** `src/rift/minimizer.py` (`SIGNATURE_VERSION = 2`), `src/rift/cli.py` (`rift minimize --mode`)  
**Remediates:** `M4-AUD-04`

---

## 1. Weakness of Legacy v1 Signatures (`extract_signature_v1`)

In M3, `extract_signature` retained only `(status, kind, reason, first_finding_checkpoint, first_finding_field, record_kind)`. Across 8 constructed adversarial violation pairs representing genuinely distinct defects, **legacy v1 collided on all 8/8 pairs (0.0% distinguishing fidelity)**:

1. `P1_different_order_ids`: `ord_A` vs `ord_B` failing with identical lifecycle error.
2. `P2_different_fill_ids`: `fill_1` vs `fill_2` triggering `Order overfilled` on the same order.
3. `P3_simultaneous_accounting_violations`: 3 simultaneous checkpoint mismatches (`position`, `gross_flow`, `fees`) vs 1 mismatch (`position`).
4. `P4_different_causal_witness_payload`: Different overfill quantity/price (`qty=5, price=10` vs `qty=99, price=250`) on same order/fill ID.
5. `P5_multiple_same_type_lifecycle_errors`: Two orders both violating `cancel_ack` without request; v1 allows entity substitution.
6. `P6_discrepancy_magnitude_shift`: `position` discrepancy of `+101` vs `+505`.
7. `P7_different_multi_checkpoint_evidence`: Faults at both `cp_1` and `cp_2` vs only `cp_1`.
8. `P8_generic_reason_side_vs_neg_price`: Verifier's shared message `"Inconsistent fill side, price, or size"` triggered by side mismatch vs negative price.

---

## 2. Versioned Diagnostic Taxonomy & Preservation Modes (`SIGNATURE_VERSION = 2`)

`classify_verdict(verdict)` maps every verdict to stable `DIAG-*` and `INV-*` identifiers, including payload-level refinement of generic verifier reasons (`DIAG-ORD-FILL-SIDE-MISMATCH` vs `DIAG-ORD-FILL-NONPOS-QTY` vs `DIAG-ORD-FILL-NONPOS-PRICE`; `DIAG-ORD-DOUBLE-SUBMIT` vs `DIAG-ORD-SUBMIT-NONPOS-QTY`) without altering backward-compatible `Verdict` fields.

Five explicit preservation modes are supported:

| Mode | Preserved Semantics | Trace Minimization (`minimize_run` / `minimize_capture`) | Native Execution Minimization (`minimize_native_commands`) |
| --- | --- | :---: | :---: |
| `family` | Status, kind, `diagnostic_ids`, `invariant_ids`, `record_kind` | Supported | Supported |
| `invariant` | `family` + complete violated field set at earliest failing checkpoint | Supported | Supported |
| `entity` | `invariant` + violating `order`, `fill_id`, and mismatched `orders` keys | Supported | Supported |
| `discrepancy` *(default)* | `entity` + exact rational deltas (`actual - expected`) and exact order diffs at earliest checkpoint | Supported | Supported |
| `causal_witness` | `discrepancy` + all multi-checkpoint discrepancies + violating record witness payload | Supported | Not applicable (native re-execution alters non-failing checkpoints/IDs) |

---

## 3. Empirical Fidelity & Reduction Benchmark

Measured via `benchmark/measure_signature_fidelity.py` across the 8 adversarial collision pairs and 42 noisy failing traces (21 `FAIL` mutation operators × 2 seeds, 10–14 orders, 3–4 checkpoints):

| Signature / Mode | Adversarial Fidelity (8 pairs) | Mean Reduction | Median Reduction | Mean Oracle Evals | Failure Preserved | Repro Stable | Runtime (42 traces) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| `v1_legacy` | **0 / 8 (0.0%)** | — | — | — | — | — | — |
| `v2_family` | 3 / 8 (37.5%) | 83.89% | 90.91% | 6.48 | 42 / 42 | 42 / 42 | 0.337s |
| `v2_invariant` | 3 / 8 (37.5%) | 83.89% | 90.91% | 6.48 | 42 / 42 | 42 / 42 | 0.349s |
| `v2_entity` | 6 / 8 (75.0%) | 83.89% | 90.91% | 6.48 | 42 / 42 | 42 / 42 | 0.332s |
| `v2_discrepancy` *(default)* | **7 / 8 (87.5%)** | **83.89%** | **90.91%** | **6.48** | **42 / 42** | **42 / 42** | **0.348s** |
| `v2_causal_witness` | **8 / 8 (100.0%)** | **78.35%** | **90.24%** | **6.74** | **42 / 42** | **42 / 42** | **0.419s** |

**Key scientific takeaway:** Upgrading the default preservation mode from `v1_legacy` to `v2_discrepancy` raises adversarial distinguishing fidelity from **0.0% to 87.5%** at **zero cost in reduction ratio (83.89% mean / 90.91% median)** and **zero overhead in oracle evaluations (6.48)**. Selecting `causal_witness` reaches **100.0% fidelity (8/8)** with a transparent 5.5 percentage point trade-off in mean reduction ratio because distinct multi-checkpoint findings are retained rather than truncated. Already-minimal traces remain explicitly retained with `minimized: False` and `not_reducible_reason`.
