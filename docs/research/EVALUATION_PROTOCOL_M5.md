# M5.10 — Pre-Registered Frozen Evaluation Protocol (Microstructure & Temporal Causality)

- **Status:** Frozen Pre-Registration (committed BEFORE confirmatory execution)
- **Evaluator:** `experiments/m5_microstructure/evaluate_m5_frozen.py`
- **Target Verifier:** `experiments/m5_microstructure/microtrace/verifier.py` (`rift.microtrace/1-experimental`)
- **Reserved Disjoint Seed Namespace:** `9_000_000 .. 9_999_999` (strictly disjoint from M3 dev `10k`, M3 frozen `900k`, M4 exploratory `2M`, M4 Gen-2 `5M`/`6M`, and M5.7 dev `8M`).

## 1. Cohort Design ($N = 3,900$ Confirmatory Tasks)

| Cohort | Disjoint Partition | $N$ | Expected Verdict | Falsifiable Acceptance Gate |
| :--- | :---: | :---: | :---: | :--- |
| `m5_clean_controls` (7 workload regimes) | `9_000_000..9_000_999` | `1,000` | `PASS` | `G1`: `1,000/1,000` PASS + `1,000/1,000` dual-oracle agreement |
| `m5_ood_independent_clean` (fractional tick `1/8`, negative clock offset `-2500`, `t_unc=3`, CME qty-decrease amend) | `9_100_000..9_100_499` | `500` | `PASS` | `G2`: `500/500` PASS |
| `m5_temporal_causality_faults` (8 causal/look-ahead ops × 100) | `9_200_000..9_200_799` | `800` | `FAIL` | `G3`: `800/800` FAIL with exact expected invariant |
| `m5_book_exec_queue_faults` (8 book/exec/queue ops × 100) | `9_300_000..9_300_799` | `800` | `FAIL` | `G4`: `800/800` FAIL with exact expected invariant |
| `m5_abstention_ambiguity` (`immutable_replay`, `hidden_liquidity=possible`, uncertainty overlap) | `9_400_000..9_400_299` | `300` | `INCONCLUSIVE` | `G5`: `300/300` INCONCLUSIVE (`0` false FAIL, `0` false PASS) |
| `m5_unsupported_semantics` (auction crossed, consolidated locked / `STOP_LIMIT`) | `9_500_000..9_500_199` | `200` | `INCOMPARABLE` | `G6`: `200/200` INCOMPARABLE (`0` false FAIL, `0` false PASS) |
| `m5_metamorphic_translations` (dual-clock shift invariance) | `9_600_000..9_600_299` | `300` | `PASS` | `G7`: `300/300` PASS |
| **Global Hygiene & Determinism Gates** | `9_000_000..9_699_999` | `3,900` | — | `G8`: `0` incorrect conclusive verdicts (`0` FP, `0` FN); `G9`: `0` seed collisions & `0` partition escapes; `G10`: byte-identical canonical results hash across 2 fresh processes |

## 2. Scientific Integrity Rules

1. Skipped or inapplicable mutations are explicitly counted and **never** treated as successful detections.
2. Exact Wilson 95% confidence intervals are reported for empirical rates; zero observed failures are never interpreted as a universal proof of zero failure probability.
3. If any gate fails, the failed outcome is preserved unmodified; any remediation requires a new pre-registered revision on a fresh seed namespace.
