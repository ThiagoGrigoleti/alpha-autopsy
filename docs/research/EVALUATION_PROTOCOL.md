# Pre-Registered Confirmatory Evaluation Protocol (Track H, M3.5)

**Protocol status:** Frozen prior to execution of the confirmatory campaign.
**Rule of non-tuning:** No production code, oracle formula, qualification threshold, or generator parameters may be modified to improve metrics on the frozen seed range (`900_000..909_999`) after execution. Any observed defect or unexpected verdict must be retained and reported as-is.

## 1. Seed Separation

- **Exploratory / development seeds:** `10_000..19_999` (used during M3.2 development, Hypothesis testing, and corpus construction).
- **Held-out frozen confirmatory seeds:** `900_000..903_999` (strictly disjoint, never executed prior to confirmatory evaluation).

## 2. Frozen Campaign Cohort Construction (`benchmark/frozen_eval_m3.json`)

| Cohort | Type | Seed Range / Source | Exact Denominator ($N$) | Expected Verdict(s) |
| --- | --- | --- | ---: | --- |
| `frozen_clean_controls` | `generated_clean` | `900_000..900_999` | 1,000 | `PASS` |
| `frozen_fail_mutations` | `generated_mutated` (21 `FAIL` operators, with minimization enabled on sample) | `901_000..902_049` | 1,050 (50 per operator) | `FAIL` |
| `frozen_inconclusive_abstentions` | `generated_mutated` (9 `INCONCLUSIVE` operators) | `902_100..902_549` | 450 (50 per operator) | `INCONCLUSIVE` |
| `frozen_incomparable_semantics` | `generated_mutated` (5 `INCOMPARABLE` operators) | `902_600..902_849` | 250 (50 per operator) | `INCOMPARABLE` |
| `frozen_metamorphic_controls` | `generated_metamorphic` (3 relations: `affine_time`, `qty_fee_scale`, `sign_reflection`) | `903_000..903_449` | 450 (150 per relation) | `PASS` |
| `historical_ce02_hftbacktest` | `capture_file` (`experiments/ce02/evidence/hftbacktest.json`) | Preserved CE-02 artifact | 4 | 1 `FAIL`, 3 `INCONCLUSIVE` |
| `historical_ce02_nautilustrader` | `capture_file` (`experiments/ce02/evidence/nautilustrader.json`) | Preserved CE-02 artifact | 3 | 3 `PASS` |
| `historical_ce03_backtrader` | `capture_file` (`experiments/ce03/evidence/backtrader.json`) | Preserved CE-03 artifact | 2 | 2 `PASS` |
| `quickstart_controls` | `capture_file` (`examples/round_trip.json`) | Preserved M1 artifact | 2 | 1 `PASS`, 1 `FAIL` |
| **Total frozen campaign tasks** | | | **3,211** | |

Additionally, the frozen confirmatory evaluation executes:
1. **Independent Reference Oracle Cross-Check:** All 1,000 frozen clean controls + 1,750 frozen mutations + 450 frozen metamorphic controls evaluated independently by `tests/reference/reference_oracle.py` to measure exact dual-oracle verdict agreement.
2. **Counterexample Reduction Evaluation:** Minimization measured on a dedicated held-out cohort of 105 noisy failing traces (5 per `FAIL` mutation family, seeds `904_000..904_104`).
3. **Cross-Process Determinism Check:** Two completely fresh isolated Python processes run `rift campaign --config benchmark/frozen_eval_m3.json` and compare canonical output hashes (excluding wall-clock `elapsed_sec` and `peak_traced_memory_mib`, checking byte-identity of verdicts, counts, `failures.jsonl`, and `rift verify` reports).
4. **Software Implementation Mutation Check:** Isolated run of `benchmark/mutation_testing.py` (22 implementation mutants).
5. **Performance & Peak Memory Scaling Profile:** Measure runtime and peak traced memory (`tracemalloc`) on synthetic Capture v1 traces of size $10, 100, 1{,}000, 10{,}000,$ and $50{,}000$ records, plus coprime-denominator stress profiling (`AUD-02`).

## 3. Primary Metrics & Aspirational Quality Gates

These are **falsifiable gates to test**, not claims asserted in advance:

| Gate ID | Metric | Aspirational Target |
| --- | --- | --- |
| `G1` | Clean-control acceptance rate ($N=1{,}000$) | 100.0% (`1000/1000`) |
| `G2` | Observable injected-fault detection rate across 21 `FAIL` operators ($N=1{,}050$) | 100.0% (`1050/1050`) |
| `G3` | Incorrect conclusive verdict rate across all 3,211 frozen tasks | 0.0% (`0/3211`) |
| `G4` | Correct abstention rate on 9 `INCONCLUSIVE` ($N=450$) + 5 `INCOMPARABLE` ($N=250$) controls | 100.0% (`700/700`) |
| `G5` | Dual-oracle agreement with independent lot-pool reference oracle ($N=3{,}200$ generated) | 100.0% (`3200/3200`) |
| `G6` | Historical CE-02, CE-03, and M1 verdict preservation ($N=11$) | 100.0% (`11/11`) |
| `G7` | Software implementation mutation kill rate ($N=22$) | $\ge 95\%$ (target 100%) |
| `G8` | Deterministic canonical verdict & report hashes across isolated processes | Exact byte match |

## 4. Threats to Validity & Limitations

- Synthetic cohorts test conformance to the Capture v1 specification (`linear_average_cost`), not real market microstructure fidelity or execution realism.
- Dual-oracle agreement tests implementation fidelity against the shared Capture v1 specification, not independent economic convention validity.
- Native simulator results apply exclusively to the pinned versions (`hftbacktest 2.4.4`, `nautilus-trader 1.231.0`, `backtrader 1.9.78.123`) and tested configurations on Windows 11 CPython 3.12.13.
