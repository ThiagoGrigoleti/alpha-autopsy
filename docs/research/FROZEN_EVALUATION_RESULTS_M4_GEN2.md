# RIFT-Bench M4.8 — Second-Generation Frozen Evaluation Results

**Protocol:** `docs/research/EVALUATION_PROTOCOL_M4_GEN2.md`
**Historical M3 Baseline:** Preserved unmodified in `docs/research/FROZEN_EVALUATION_RESULTS.md` (with M4.0 audit qualification in `docs/research/M4_0_SCIENTIFIC_INTEGRITY_AUDIT.md`).

---

## 1. Executive Summary & Revision History

Per the pre-registered scientific protocol, every frozen evaluation run is committed before execution and preserved unmodified even when a quality gate fails.

| Run | Commit | Seed Partition | Verdict Accuracy | Incorrect Conclusive | Consumed Seeds | Seed Collisions / Escapes | Gates Passed | Status |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Gen-2 Rev 1** | `50663e5` | `5_000_000..5_999_999` | `6,450 / 6,450` (100.0%) | `0` | `6,450` (`6,449` unique) | **`1` collision** / `0` escapes | **9 / 10 (`G8` FAIL)** | **Preserved Defect Record** |
| **Gen-2 Rev 2** | `988fa3d` | `6_000_000..6_999_999` | `6,450 / 6,450` (100.0%) | `0` | `6,450` (`6,450` unique) | **`0` collisions / `0` escapes** | **10 / 10 (ALL PASS)** | **Confirmatory Pass** |
| **Exploratory 100k** | `50663e5` | `2_000_000..2_999_999` | `99,336 / 99,336` applicable (`664` skipped) | `0` | `100,000` attempted | `0` / `0` | N/A (exploratory) | **Stress Pass** (`1,601.7 scen/s`) |
| **Oracle SW Mutants** | `988fa3d` | N/A (source AST mutations) | `22 / 22` killed (100.0%) | N/A | N/A | N/A | `0` survivors | **Hardened Oracle Verified** |

---

## 2. Revision 1 Preserved Defect Finding (`G8` Failure)

Revision 1 (`50663e5`, artifact directory `D:\Projetos\_artifacts\rift-bench\campaigns\frozen-eval-m4-gen2`) passed 9 of 10 gates with `6,450 / 6,450` exact verdict matches, `0` incorrect conclusive verdicts, `0` partition escapes, and identical canonical result hashes (`f3cebbdff7984fded707661cd44a80f423abaf556ed176d434fb0a38dc676d57`) across `workers=1`, `workers=4`, and truncated crash-resume.

However, the consumed-seed audit caught **1 within-cohort seed collision**, failing Gate `G8`:
- `gen2_fail_mutations:seed_5300028:MUT-FILL-AFTER-CANCEL` did not satisfy its precondition at `5300028` and retried at `5300028 + 1 * 1009 = 5301037`.
- `gen2_fail_mutations` contained `count = 1050` consecutive base seeds (`5300000..5301049`), so `5301037` collided with the base seed of `gen2_fail_mutations:seed_5301037:MUT-FILL-AFTER-REJECT`.

**Root-cause remediation (`962b5ea`, `988fa3d`):**
- Hardened `src/rift/campaign.py` so that whenever `enforce_disjoint_seeds=True`, every retry-enabled cohort (`generated_mutated` and `generated_metamorphic`) enforces `retry_stride >= count` (auto-widening default strides and rejecting explicit strides `< count` with `CampaignIntegrityError`). Because residue classes modulo `retry_stride` are pairwise disjoint across $0 \le i < \text{count} \le \text{retry\_stride}$, within-cohort retry collisions become mathematically impossible without inter-worker locking.
- Added unit regression tests in `tests/unit/test_campaign.py` (`14/14` passing).
- Preserved Revision 1 untouched and pre-registered Revision 2 (`benchmark/frozen_eval_m4_gen2_rev2.json`, `retry_stride = 2003`) on a fresh disjoint seed namespace `6_000_000..6_999_999`.

---

## 3. Revision 2 Confirmatory Results (`988fa3d`, `6_000_000..6_999_999`)

Artifact bundle: `D:\Projetos\_artifacts\rift-bench\campaigns\frozen-eval-m4-gen2-rev2\gen2_evaluation_bundle.json`
Config SHA-256: `e5a4706eda6306462920c21f3d6e05617257ebfbc2dcb61ab408316e62debee0`
Implementation SHA-256: `0d5e8f0e859f34f5c83eebb762a6e00ca493423d85903d6750105f2ec812e8f6` (`git_dirty: false`)
Total end-to-end runtime (generation + blind eval + `w=1` + `w=4` + crash-resume + 105 minimizations): **`68.43 s`**

### 3.1 Blind Separate-Process OOD & Subtle-Fault Evaluation ($N = 2,000$)

Subprocess A generated unlabeled Capture v1 JSON fixtures using `benchmark/gen2_ood_generator.py` (whose clean expectations are derived solely via the third mathematically independent Epoch-Conservation oracle `experiments/m4_formal/epoch_conservation_oracle.py`) plus a sealed `sealed_expected_labels.json`. Subprocess B verified **only** the unlabeled JSON files.

| Cohort | Partition | Matched / Total | Incorrect Conclusive | Dual/Triple Oracle Agreement | Wilson 95% CI |
| :--- | :---: | :---: | :---: | :---: | :---: |
| Independent OOD Clean Controls (odd fractional multipliers, non-canonical numeric formats, $\pm 10^{-8}$ inclusive boundary jitter) | `6_100_000..6_100_999` | `1,000 / 1,000` (100.0%) | `0` | `1,000 / 1,000` (Prod = Ref = Epoch) | `[99.6173%, 100.0000%]` |
| Subtle Realistic Faults (10 operators × 100 seeds) | `6_200_000..6_200_999` | `1,000 / 1,000` (100.0%) | `0` | N/A (`FAIL`) | `[99.6173%, 100.0000%]` |

Per-operator subtle fault detection (`100 / 100` on every operator):
- `SUB-NEAR-TOL-BREACH` (`1.001e-8` breach): `100 / 100`
- `SUB-HFT316-PARTIAL-OMIT` (synthetic partial-fill omission): `100 / 100`
- `SUB-FIFO-VS-AVGCOST` (FIFO vs linear average-cost basis divergence): `100 / 100`
- `SUB-OMIT-OPEN-FEE-NET` (missing opening-leg fee in `realized_net`): `100 / 100`
- `SUB-DROP-MULTIPLIER-PNL` (missing contract multiplier in realized PnL): `100 / 100`
- `SUB-CUMULATIVE-OVERFILL` (`1 + 1 + 1.001 > 3` across 3 partials): `100 / 100`
- `SUB-FLOAT64-DRIFT` (`1e-5` cash-flow accumulation drift): `100 / 100`
- `SUB-REVERSAL-STALE-BASIS` (stale pre-reversal cost basis after crossing zero): `100 / 100`
- `SUB-LATE-CANCEL-ACK-ON-FILLED` (cancel ack after terminal fill): `100 / 100`
- `SUB-DUPLICATE-ECON-DISTINCT-ID` (economic double-count analog of `DISC-HFT-03`): `100 / 100`

Fixture manifest SHA-256s:
- `unlabeled_ood_clean.json`: `ab5a8447623db53623137f0c2e400bfc5c38e6944a8798884a9162c60a976bff`
- `unlabeled_subtle_faults.json`: `9e8ae0de37ae5b9f2e387604fd37ac5ecaf55bd49206724610c100356c5a30a1`
- `sealed_expected_labels.json`: `e154cd1c7b209cf8def7dbebcaa31b8f4ba5a70c35151b8707439c6ef9e42b04`

### 3.2 Frozen Confirmatory Campaign ($N = 4,450$)

| Cohort | Partition | Executed | Matched | Skipped Precondition | Operational Errors / Timeouts | Observed Verdicts |
| :--- | :---: | :---: | :---: | :---: | :---: | :--- |
| `gen2_clean_controls` | `6_000_000..6_099_999` | `2,000` | `2,000` | `0` | `0 / 0` | `PASS: 2,000` |
| `gen2_fail_mutations` (21 ops) | `6_300_000..6_399_999` | `1,050` | `1,050` | `0` | `0 / 0` | `FAIL: 1,050` |
| `gen2_inconclusive_abstentions` (9 ops) | `6_400_000..6_499_999` | `450` | `450` | `0` | `0 / 0` | `INCONCLUSIVE: 450` |
| `gen2_incomparable_semantics` (5 ops) | `6_500_000..6_599_999` | `250` | `250` | `0` | `0 / 0` | `INCOMPARABLE: 250` |
| `gen2_metamorphic_all7` (all 7 relational checks) | `6_600_000..6_699_999` | `700` | `700` | `0` | `0 / 0` | `PASS: 700` |
| **Total Campaign** | `6_000_000..6_699_999` | **`4,450`** | **`4,450`** | **`0`** | **`0 / 0`** | `PASS: 2,700`, `FAIL: 1,050`, `INCONCLUSIVE: 450`, `INCOMPARABLE: 250` |

Campaign runtime (`w=1`): `22.060 s`, peak traced Python memory: `4.725 MiB`.

### 3.3 Cross-Worker Determinism, Crash-Resume & Artifact Integrity (`G9`)

- `workers=1` `canonical_results_sha256`: `add4bb9d93541740fecdbc656aef6fdaf126abbb1809037183973df5a0ac7254` (`verify_campaign_artifacts`: `valid=True`)
- `workers=4` `canonical_results_sha256`: `add4bb9d93541740fecdbc656aef6fdaf126abbb1809037183973df5a0ac7254` (`verify_campaign_artifacts`: `valid=True`)
- `crash_resume` (first 500 lines + torn JSON tail `{"task_id":"torn`, resumed with `workers=2`):
  - `recovered_truncated_lines = 1`
  - `canonical_results_sha256`: `add4bb9d93541740fecdbc656aef6fdaf126abbb1809037183973df5a0ac7254` (exact match!)
  - `verify_campaign_artifacts`: `valid=True`

### 3.4 Held-Out v2 Discrepancy Minimization (`G10`, `6_700_000..6_799_999`)

- Cases: `105` (`21` FAIL operators × `5` noisy 12–16 order runs), `105` unique seeds in `[6_700_000, 6_701_084]`, all within bounds.
- `v2` `discrepancy`-mode signature preservation: **`105 / 105` (100.0%)**.
- Cases reduced: `105 / 105` (100.0%).
- Mean reduction ratio: **`84.54%`** (`0.845352`), median reduction ratio: **`90.91%`** (`0.909091`).
- Mean oracle evaluations per minimization: **`5.90`**.

### 3.5 Consumed-Seed Hygiene Audit (`G8`)

- `total_consumed_seeds = 6,450`
- `unique_consumed_seeds = 6,450`
- `collision_count = 0`
- `escaped_partition_count = 0`
- `min_seed = 6,000,000`, `max_seed = 6,602,462` (plus minimization `6_700_000..6_701_084`)

### 3.6 Empirical Statistical Confidence Intervals (Wilson 95%)

- **Overall confirmatory match rate (`6,450 / 6,450`):** `100.0000%`, Wilson 95% CI **`[99.9405%, 100.0000%]`**.
- **Overall incorrect conclusive verdict rate (`0 / 6,450`):** `0.0000%`, Wilson 95% CI **`[0.0000%, 0.0595%]`**.
- **Independent OOD clean acceptance (`1,000 / 1,000`):** `100.0000%`, Wilson 95% CI **`[99.6173%, 100.0000%]`**.
- **Subtle fault detection (`1,000 / 1,000`):** `100.0000%`, Wilson 95% CI **`[99.6173%, 100.0000%]`**.

---

## 4. Exploratory 100,000-Scenario Stress Campaign (`2_000_000..2_999_999`)

Artifact: `D:\Projetos\_artifacts\rift-bench\campaigns\m48-exploratory-100k\exploratory_100k_report.json` (SHA-256 `003dc08309fdac31cada8c1c4cbd87e8a81148183da18a4853f6eb88d43b57e6`)

- **Composition:** 50,000 standard clean controls (`2_000_000..2_049_999`), 20,000 independent OOD clean controls (`2_200_000..2_219_999`), 20,000 35-operator trace mutations (`2_400_000..2_419_999`), and 10,000 subtle realistic faults (`2_600_000..2_609_999`).
- **Outcome:** `100,000` attempted; `664` `SKIPPED_PRECONDITION` (explicitly reported, never silently dropped); `99,336 / 99,336` applicable matched (`100.000%`, `0` incorrect conclusive verdicts; empirical Wilson 95% upper bound on incorrect conclusive rate `<= 0.0039%`).
- **Verdict distribution:** `PASS: 70,000`, `FAIL: 21,391`, `INCONCLUSIVE: 5,093`, `INCOMPARABLE: 2,852`, `SKIPPED_PRECONDITION: 664`.
- **Throughput:** `62.435 s` total (`1,601.7 scenarios/s` on Ryzen 5 5600 single-process Python 3.12).

---

## 5. Oracle Software Mutation Self-Test (Post-M4.6 Hardening)

Artifact: `D:\Projetos\_artifacts\rift-bench\campaigns\m48-sw-mutants\sw_mutants_m4.json`

Re-executed all 22 AST/source-level software mutants (`SWM-01..SWM-22`) against the M4.6-hardened `src/rift/conformance/_oracle.py` and `src/rift/conformance/contracts.py`:
- **Mutation score:** **`22 / 22 (100.0%)` killed**, `0` survivors.

---

## 6. Statistical & Methodological Qualification

1. **Empirical intervals are not mathematical proofs:** Observing `0` errors across `6,450` confirmatory tasks (or `99,336` exploratory tasks) proves an empirical error rate bounded above by `0.0595%` (confirmatory) / `0.0039%` (exploratory) at 95% confidence under the tested distributions — **not** zero failure probability across all arbitrary inputs. Formal assurance is supplied separately by the bounded model checks and unbounded Z3 `QF_NRA` proofs in `docs/research/M4_2_FORMAL_VERIFICATION.md`.
2. **Synthetic vs. native separation:** These results validate verifier soundness, diagnostic fidelity, campaign determinism, and seed hygiene under controlled Capture v1 contracts. Empirical evidence on real native financial engines (`Backtrader`, `NautilusTrader`, `HftBacktest`) is reported separately in `docs/research/M4_4_HFTBACKTEST_FORENSIC_DOSSIER.md` and `docs/research/M4_5_NATIVE_ADVERSARIAL_CAMPAIGN.md`.
