# RIFT-Bench M6 Technical Research Report: Strategy Robustness, Controlled Interventions & Alpha Integrity

- **Status:** Private Research Artifact (Local Branch `feat/RIFT-M6-alpha-integrity` — Not Pushed Pending Authorization; Not for External Publication)
- **Base Candidate:** `feat/RIFT-M5-microstructure-integrity` (`2f1a453`, Draft PR #35)
- **Production Core Impact:** Zero changes to `src/rift/`, `pyproject.toml` (`Requires-Dist: []`), or `uv.lock`

---

## Abstract

We investigate the central question of quantitative simulation integrity: *to what extent does simulated strategy performance survive scientifically controlled perturbations of the information, execution, market-regime, and simulator assumptions that generated it?* Building strictly outside the zero-dependency production `rift` wheel (`experiments/m6_alpha_integrity/`), we combine M1–M4 exact-rational accounting verification (`Capture v1`), M5 temporal-causality & microstructure verification (`MicroTrace v1-experimental`), paired Common-Random-Numbers (CRN) controlled interventions, 7 frozen deterministic reference policies, dependent-data statistical inference, finite-grid reliability envelopes, and live native `HftBacktest 2.4.4` defect-impact studies.

Three primary scientific results emerge:

1. **Non-Additive Intervention Interactions (M6.4 / M6.10):** Across 40 paired CRN episodes (`11_100_000..11_100_039`) of `latency_fragile_arb`, increasing feed delay (`+200 ms`, $\Delta = +\$21.04$, 95% circular block-bootstrap CI $[+\$14.41, +\$27.37]$) and raising taker fees (`10 bps`, $\Delta = -\$8.60$, CI $[-\$8.90, -\$8.35]$) produce a joint effect ($\Delta = +\$15.32$) with a statistically significant **non-additive interaction term of $+\$2.87$** (CI $[+\$2.63, +\$3.11]$, Holm-Bonferroni adjusted $p = 0.0040$) because delay alters turnover and therefore changes fee exposure.
2. **Real Native Simulator Defects Distort Strategy Decisions Beyond Post-Hoc Ledger Repair (M6.6):** On live `HftBacktest 2.4.4`, `DISC-HFT-01` (partial-fill omission) causes an inventory-aware strategy (`max_pos = 5`) to misread its true `+5` position as `0`, breach its risk limit (`true_pos = +10`), and yield **three distinct outcomes** in a rally (`final_price = 105`): `+$20.0` native reported vs `+$45.0` post-hoc reconstructed (a `-$25.0` suppression) vs `+$25.0` counterfactual true-inventory rerun — proving post-hoc accounting reconstruction cannot repair decisions made under corrupted inventory feedback. In a drop (`95`), the same defect *inflates* reported PnL by `+$25.0` (`-$30.0` vs `-$55.0`). Meanwhile, `DISC-HFT-03` on the **default `NoPartialFillExchange`** doubles position (`5 -> 10`), fees (`0.2525 -> 0.505`), and trade count (`1 -> 2`), inflating rally net PnL by `+$19.7475` (`+100%`) and suppressing drop net PnL by `-$30.2525`.
3. **Adversarial Alpha Integrity Detection & Pre-Registered Frozen Evaluation (M6.9 / M6.10):** All **`8 / 8`** adversarial alpha-integrity challenges (`ALPHA-CH-01..08`: future look-ahead, optimistic maker rebate illusion, partial-fill omission, taker-cost ranking sensitivity, duplicate-fill double-counting, 0ms-vs-250ms feed delay divergence, immutable replay depth illusion, and 20-trial data-snooping detected by DSR/CSCV PBO) were detected deterministically. The pre-registered M6.10 frozen evaluation (`fc1c477`, `11M` namespace) passed **`7 / 7` gates** with `0` seed collisions, `0` escapes, `max |identity_error| = 0.0`, byte-identical cross-process `canonical_results_sha256 = 443ede243915e829...`, and an offline zero-CDN static HTML researcher report (`m6_researcher_report.html`).

---

## 1. Strongest Research Contribution Positioning

Evaluating the four candidate contribution framings across M1–M6, the strongest and most defensible contribution is **a combined accounting, temporal-causality, and controlled-intervention reliability framework for auditing simulated alpha**:

- Unlike analytics libraries (`pyfolio`, `quantstats`, `vectorbt`), RIFT-Bench verifies exact accounting and causal observability *before* computing strategy metrics.
- Unlike pure multiple-testing tools (`DSR`, `PBO`, `White RC`, `Hansen SPA`), RIFT-Bench directly detects look-ahead leakage (`INV-CAUS-01`), replay liquidity illusions (`INV-MKT-06`), and real native simulator accounting bugs (`DISC-HFT-01/02/03`) that statistical tests on return series alone cannot diagnose.

---

## 2. Consolidated M6 Evidence Matrix

| Milestone | Scope | Key Verified Evidence | Reference |
| :---: | :--- | :--- | :--- |
| **M6.0** | Baseline & Phase 0 revisit | Preserved M5 Draft PR #35 (`2f1a453`); recorded ADR-0008 scoping M6 outside `src/rift/` | `docs/adr/0008-m6-alpha-integrity-and-paired-interventions.md` |
| **M6.1** | Robustness literature review | 10 verified primary DOIs (White, Hansen, Politis/Romano, Ledoit/Wolf, Bailey/López de Prado DSR & PBO, Harvey/Liu/Zhu, Glosten/Milgrom, Avellaneda/Stoikov, Almgren/Chriss) with explicit validity/misleading conditions | `docs/research/M6_1_ROBUSTNESS_LITERATURE_AND_STATISTICS.md` |
| **M6.2–M6.5** | Intervention engine, 7 policies, attribution & envelopes | CRN paired engine, 7 frozen policies (`no_trade_control` to `latency_fragile_arb`), exact `Fraction` attribution (`identity_error == 0.0`), 2D reliability envelopes (`arb: 0/12`, `mm: 12/12` on tested synthetic grid) | `experiments/m6_alpha_integrity/{engine,analysis}.py` |
| **M6.6** | Live native `HftBacktest 2.4.4` defect-impact study | `DISC-HFT-01`: native `+$20` vs post-hoc `+$45` vs counterfactual `+$25` (rally) and `-$30` vs `-$55` vs `-$25` (drop), breaching `max_pos=5`; `DISC-HFT-03` (default `NoPartialFillExchange`): `+$19.75` inflation (rally) and `-$30.25` suppression (drop) | `experiments/m6_alpha_integrity/m66_native_defect_impact.py`, `D:\Projetos\_artifacts\rift-bench\m6\m66-native-impact\` |
| **M6.7–M6.9** | Dependent statistics & 8 adversarial challenges | Paired circular block bootstrap, DSR (with sampling-unit & non-normality disclosures), Holm-Bonferroni, CSCV PBO; **`8/8`** adversarial challenges detected (`ALPHA-CH-01..08`) | `experiments/m6_alpha_integrity/m69_challenges_and_html.py`, `tests/unit/test_m6_alpha_integrity.py` |
| **M6.10–M6.11** | Frozen evaluation & offline HTML researcher report | **`7/7` gates PASS** (`fc1c477`, `11M` namespace), `40/40` controls, `8/8` challenges, `0` collisions/escapes, identical cross-process SHA-256 `443ede24...`, offline inline-SVG HTML report (`m6_researcher_report.html`) | `docs/research/EVALUATION_PROTOCOL_M6.md`, `D:\Projetos\_artifacts\rift-bench\m6\m610-frozen-eval\` |

---

## 3. Negative Results, Threats to Validity & Limitations

1. **Honest Negative Profitability Result:** Under exact spread/fee accounting, `latency_fragile_arb` achieved `0/12` passing points on the reliability envelope (`mean = -$64.65` nominally, `DSR = 0.0`). Even `inventory_aware_mm`'s `12/12` pass on the synthetic fee×delay grid collapses under reduced fill probability and elevated adverse selection (`ALPHA-CH-02`). Synthetic runs never establish real-world alpha.
2. **Finite-Grid Envelope Qualification:** A reliability envelope certifies *only* the explicitly tested discrete points; untested interior/exterior regions and unmodeled market regimes remain unverified.
3. **Replay vs. Counterfactual Market Impact:** Synthetic L2 replay and historical replay cannot establish the true market-impact response of real counterparties in live markets.
4. **Reproduction Command:**
   ```sh
   uv run --locked --python 3.12 python -m experiments.m6_alpha_integrity.evaluate_m6_frozen --output ./m6-repro-out
   ```
