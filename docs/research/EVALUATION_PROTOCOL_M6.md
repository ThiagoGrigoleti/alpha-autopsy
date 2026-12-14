# M6.10 — Pre-Registered Frozen Evaluation Protocol (Strategy Robustness & Alpha Integrity)

- **Status:** Frozen Pre-Registration (committed BEFORE confirmatory execution)
- **Evaluator:** `experiments/m6_alpha_integrity/evaluate_m6_frozen.py`
- **Reserved Disjoint Seed Namespace:** `11_000_000 .. 11_999_999` (strictly disjoint from M3 `10k`/`900k`, M4 `2M`/`5M`/`6M`, M5 `8M`/`9M`, and M6 dev/unit `10M`).

## 1. Pre-Registered Cohorts & Falsifiable Gates

| Gate | Cohort | Partition | Acceptance Criterion |
| :---: | :--- | :---: | :--- |
| **`G1`** | Negative & clean controls (`no_trade_control`, `random_control`, `inventory_aware_mm`) | `11_000_000..11_000_039` | `no_trade_control` has `0.0` PnL & `0` divergence under heavy stress across `40/40` episodes; `100%` exact attribution identity (`max |err| < 1e-12`) and `100%` `Capture v1` + `MicroTrace` `PASS` on clean episodes |
| **`G2`** | Paired 2×2 interaction decomposition (`feed_delay=200ms` × `taker_fee=10bps`) | `11_100_000..11_100_039` | Exact paired deltas, interaction term, block-bootstrap 95% CIs (`block_len=4, n_boot=1000`), and Holm-Bonferroni adjusted p-values computed across `40` paired CRN episodes |
| **`G3`** | 2D Strategy Reliability Envelope (`4` feed delays × `3` taker fees = `12` grid points × `20` episodes = `240` runs per policy) | `11_200_000..11_200_019` | Envelope constructed with explicit `VERIFIED_PASS`/`VERIFIED_FAIL` separation, worst-case observed bounds, and ranking-stability tracking |
| **`G4`** | 8 Adversarial Alpha Integrity Challenges (`ALPHA-CH-01..08`) | `11_300_000..11_300_099` | **`8 / 8`** misleading alpha claims detected (`100%` detection of look-ahead, partial-fill omission, duplicate fill, replay illusion, delay divergence, cost sensitivity, and selection bias) |
| **`G5`** | Native HftBacktest `2.4.4` defect-impact verification (`M6.6` evidence check) | External `m66-native-impact` | Independent verification that `DISC-HFT-01` causes risk-limit breach (`pos 10 > 5`) & diverges between post-hoc reconstruction (`+45`) and counterfactual rerun (`+25`), and `DISC-HFT-03` doubles position/fees/trades on default `NoPartialFillExchange` |
| **`G6`** | Seed hygiene | `11_000_000..11_999_999` | `0` cross-cohort seed collisions, `0` partition escapes |
| **`G7`** | Cross-process determinism & M6.11 offline HTML report | 2 fresh processes | Byte-identical `canonical_results_sha256` across `run1` and `run2`, plus valid zero-CDN static HTML report generated directly from frozen artifacts |

## 2. Scientific Limitations

Synthetic market episodes measure internal sensitivity, causal conformance, and assumption fragility — they never demonstrate real-world investment profitability. Reliability envelopes apply strictly to explicitly evaluated finite grid points.
