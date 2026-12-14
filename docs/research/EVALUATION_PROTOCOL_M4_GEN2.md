# Second-Generation Pre-Registered Frozen Evaluation Protocol (M4.8)

**Protocol status:** Frozen and committed **prior to execution**.  
**Historical M3 suite status:** `benchmark/frozen_eval_m3.json` (`900_000..910_550`) is retired as historical regression evidence per `docs/research/M4_0_SCIENTIFIC_INTEGRITY_AUDIT.md` (`M4-AUD-02`).  
**Rule of non-tuning:** No production verifier, generator, or threshold code may be altered after executing this frozen evaluation to improve scores on partition `5_000_000..5_999_999`. Any discovered defect must be preserved and reported; subsequent fixes require a new evaluation revision.

---

## 1. Strictly Disjoint Bounded Seed Partitions

| Role | Seed Partition | Enforced Upper Bound? |
| --- | --- | :---: |
| Legacy M3 development & Hypothesis | `10_000 .. 19_999` | Historical |
| Retired M3 frozen confirmatory | `900_000 .. 919_999` | Historical (retired) |
| **M4.8 Exploratory stress campaign (100,000 scenarios)** | `2_000_000 .. 2_999_999` | Disjoint |
| **M4.8 Gen-2 Frozen Confirmatory Evaluation** | **`5_000_000 .. 5_999_999`** | **Hard-enforced per cohort (`enforce_disjoint_seeds=true`)** |

### Cohort Sub-Partitions (`5_000_000 .. 5_999_999`)

Each cohort owns a **100,000-seed exclusive sub-partition** (`seed_end` hard-enforced by `src/rift/campaign.py`), making cross-cohort collisions and partition escapes mathematically impossible:

| Cohort | Generator / Oracle Basis | Exclusive Partition | Exact Denominator ($N$) | Label Visibility |
| --- | --- | --- | ---: | --- |
| `gen2_clean_controls` | Production generator (`scenarios.py`) | `5_000_000 .. 5_099_999` | 2,000 | Campaign |
| `gen2_ood_independent_clean` | Independent OOD generator (`gen2_ood_generator.py` using Epoch-Conservation 3rd oracle, near-tolerance jitter $\le 10^{-8}$, odd fractional multipliers, non-canonical numeric formats) | `5_100_000 .. 5_199_999` | 1,000 | **Blind subprocess** |
| `gen2_subtle_realistic_faults` | 10 realistic subtle fault operators (`SUB-*`, 100 per operator: `1e-8+1e-11` breach, HFT #316 partial omit, FIFO vs avg-cost, omitted opening fee, dropped multiplier PnL, cumulative overfill, float64 drift, stale reversal basis, late cancel_ack on filled, duplicate econ fill) | `5_200_000 .. 5_299_999` | 1,000 | **Blind subprocess** |
| `gen2_fail_mutations` | 21 `FAIL` trace mutation operators (50 each) | `5_300_000 .. 5_399_999` | 1,050 | Campaign |
| `gen2_inconclusive_abstentions` | 9 `INCONCLUSIVE` abstention operators (50 each) | `5_400_000 .. 5_499_999` | 450 | Campaign |
| `gen2_incomparable_semantics` | 5 `INCOMPARABLE` scope operators (50 each) | `5_500_000 .. 5_599_999` | 250 | Campaign |
| `gen2_metamorphic_all7` | All 7 formal metamorphic relations with exact relational snapshot assertions (100 each) | `5_600_000 .. 5_699_999` | 700 | Campaign |
| `gen2_heldout_v2_minimization` | 21 `FAIL` operators × 5 noisy traces, `mode="discrepancy"` | `5_700_000 .. 5_799_999` | 105 | Separate eval |
| **Total confirmatory evaluated tasks** | | **`5_000_000 .. 5_799_999`** | **6,450** (+105 min) | |

---

## 2. Statistical Justification & Epistemic Interpretation

Sample sizes are chosen for exact Wilson 95% binomial confidence bounds rather than arbitrary round numbers:
- At $N = 6{,}450$ confirmatory tasks with 0 observed incorrect conclusive verdicts, the Wilson 95% confidence interval for the empirical error rate is $[0.0000\%, 0.0595\%]$.
- At $N = 1{,}000$ independent OOD clean controls or subtle faults with 0 errors, the Wilson 95% upper bound on failure probability is $0.383\%$.
- **Zero observed failures is NEVER interpreted as proof of zero failure probability**; empirical error bounds are strictly separated from M4.2 formal bounded model checking and Z3 SMT proofs.

---

## 3. Falsifiable Quality Gates (`G1` – `G10`)

- `G1`: Clean-control acceptance (`2000/2000`)
- `G2`: Blind independent OOD clean acceptance + dual-oracle agreement (`1000/1000`)
- `G3`: Blind subtle realistic fault detection across all 10 `SUB-*` classes (`1000/1000`)
- `G4`: 21-operator `FAIL` mutation detection (`1050/1050`)
- `G5`: 9 `INCONCLUSIVE` + 5 `INCOMPARABLE` abstentions (`700/700`)
- `G6`: All 7 metamorphic relations with exact relational snapshot equality (`700/700`)
- `G7`: Zero incorrect conclusive verdicts across all `6,450` tasks (`0/6450`)
- `G8`: Zero consumed-seed collisions and zero partition escapes across all consumed seeds
- `G9`: Identical `canonical_results_sha256` across `workers=1`, `workers=4`, and crash-truncated resume, with `verify_campaign_artifacts` passing on all 3 runs
- `G10`: `105/105` held-out v2 `discrepancy`-mode signature preservation during minimization

---

## Revision 2 Addendum (Pre-Registered After Rev 1 G8 Defect Discovery)

Execution of Revision 1 (commit `50663e5`, namespace `5_000_000..5_999_999`) achieved `6,450 / 6,450` verdict accuracy (`0` incorrect conclusive verdicts) and passed 9/10 gates, but **failed Gate `G8`** due to **1 within-cohort seed collision**:
- `gen2_fail_mutations:seed_5300028:MUT-FILL-AFTER-CANCEL` advanced by `offset=1 * retry_stride=1009` to `used_seed = 5301037`, colliding with the base seed of `gen2_fail_mutations:seed_5301037:MUT-FILL-AFTER-REJECT` because `count = 1050 > retry_stride = 1009`.

Per the scientific protocol, Revision 1's artifacts (`frozen-eval-m4-gen2`) are **preserved unmodified**. The root cause was fixed in `src/rift/campaign.py` (enforcing `retry_stride >= count` whenever `enforce_disjoint_seeds=True`, mathematically guaranteeing pairwise-disjoint residue classes modulo `retry_stride` across all tasks in a cohort), covered by unit regression tests, and **Revision 2** is pre-registered below on a fresh, strictly disjoint seed namespace `6_000_000..6_999_999`:

- Config: `benchmark/frozen_eval_m4_gen2_rev2.json` (`retry_stride = 2003 > 1050`)
- Namespace: `6_000_000..6_999_999` (disjoint from M3 dev `10_000..19_999`, M3 frozen `900_000..919_999`, M4.8 exploratory `2_000_000..2_999_999`, and Gen-2 Rev 1 `5_000_000..5_999_999`)
- Acceptance gates `G1..G10` remain identical.
