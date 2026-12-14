# M4.0 — Adversarial Baseline & Scientific Integrity Audit of M3

**Audit date:** 2026-12-14  
**Audited baseline:** `feat/RIFT-M3-adversarial-conformance` (`f0cbc8daf70f88086b00c28d0186855e7587e1cf`, PR #33)  
**Active M4 branch:** `feat/RIFT-M4-scientific-assurance`  
**Machine-readable evidence:** `D:\Projetos\_artifacts\rift-bench\m4-audit\m40_integrity_audit.json`

---

## 1. Baseline Reproduction Summary

Before modifying any code, the M3 HEAD (`f0cbc8d`) was reproduced locally on Windows 11 x64 (AMD Ryzen 5 5600, 6C/12T, 16 GB RAM):

| Check | Result |
| --- | --- |
| `uv lock --check` | **PASS** (10 packages) |
| `uv run --locked ruff check .` | **PASS** |
| `uv run --locked ruff format --check .` | **PASS** (`105 files already formatted`) |
| Python 3.12 (`pytest tests ce01 ce02 ce03 m2_02`) | **289 passed, 2 skipped, 13 subtests passed** (2 live-Backtrader tests skipped in core `.venv` without Backtrader) |
| Python 3.13 (`pytest tests m2_02`, isolated) | **259 passed, 0 skipped, 13 subtests passed** |

---

## 2. Commit Provenance & Pre-Registration Audit (M3 History)

Inspection of `git log --stat 6e7d917..f0cbc8d` establishes exact chronological ordering:

1. `1c9e194` (`12:56:11`) — M3.0 baseline handoff.
2. `ec56d8f` (`12:59:13`) — M3.1 invariant catalog + isolated lot-pool reference oracle (`tests/reference/reference_oracle.py`).
3. `03c3959` (`13:05:49`) — M3.2 generator (`scenarios.py`), 35-op `mutations.py`, 10k dev campaign, 22 SW mutants.
4. `435b1e7` (`13:08:58`) — M3.3 minimizer (`minimizer.py`).
5. `50f7127` (`13:22:06`) — M3.4 capability manifests, differential hardening, native probes.
6. `c4e1c7a` (`13:23:25`) — M3.5 campaign runner (`campaign.py`), `docs/research/EVALUATION_PROTOCOL.md`, `benchmark/frozen_eval_m3.json`, `benchmark/run_frozen_eval.py`.
7. `ad35a95` (`13:24:56`) — M3.5 recorded frozen evaluation results (`summary.json` confirms `git_commit == c4e1c7a22e57e6276bbd1160d4e080cf639b97dd`).
8. `f0cbc8d` (`13:27:53`) — M3.6 JSON schemas, hardening tests, technical report (zero edits to oracle, generator, mutations, or campaign runner after `c4e1c7a`).

**Conclusion on temporal integrity:** No post-hoc code tuning occurred after running the M3 frozen evaluation, and **zero overlap** occurred between development seeds (`10_000..~19_500`) and held-out seeds (`900_000+`). However, direct measurement of `frozen-eval-m3/run_1/checkpoint.jsonl` exposed real methodological defects documented below.

---

## 3. Qualification Notice on Historical M3.5 Frozen Evaluation

Historical artifacts (`docs/research/FROZEN_EVALUATION_RESULTS.md` and `D:\Projetos\_artifacts\rift-bench\campaigns\frozen-eval-m3\`) are preserved unmodified. This audit issues the following formal qualifications on the M3.5 evaluation:

1. **Inconsistent documented seed bounds:** Three ranges were cited in M3 docs: `900_000..909_999` (`EVALUATION_PROTOCOL.md:4`), `900_000..903_999` (`EVALUATION_PROTOCOL.md:9`), and `900_000..904_999` (`FROZEN_EVALUATION_RESULTS.md`, `TECHNICAL_REPORT_M3.md`).
2. **Measured partition escape via `seed + offset * 1009`:** Across the 3,200 generated tasks in `frozen-eval-m3/run_1/checkpoint.jsonl`, **59 tasks** advanced past `offset = 0` (`offset` distribution: `{0: 3141, 1: 35, 2: 10, 3: 7, 4: 4, 6: 2, 9: 1}`):
   - **15 tasks** escaped `>= 904_000`.
   - **7 tasks** escaped `>= 905_000` (`905295`, `905758`, `905820`, `905968`, `907901`, `908009`, `910550`).
   - **1 task** (`frozen_fail_mutations:seed_901469:MUT-FILL-AFTER-CANCEL`, `offset = 9`) escaped `>= 910_000` (`used_seed = 910550`).
   - In `_heldout_minimization_eval` (`base + off * 1013`), **3 of 105 tasks** escaped `>= 905_000` (`905073`, `905077`, `905083`).
3. **Measured cross-cohort seed collisions:** Because cohort seed starts were spaced by only 450–1,050 while the retry stride was `1009`, **32 distinct seeds** were reused across two different cohorts (e.g., `902121` used in both `frozen_fail_mutations` and `frozen_inconclusive_abstentions`, `903151` in both `frozen_fail_mutations` and `frozen_metamorphic_controls`), **1 seed** (`902037`) collided within `frozen_fail_mutations`, and **3 seeds** (`904012`, `904034`, `904100`) overlapped between the frozen campaign and held-out minimization.
4. **No dev/test contamination:** Development runs (`m32-10k-dev`, Hypothesis tests `10_000..15_000`) never reached `900_000+`. The defect is **inter-cohort correlation and partition escape**, not train/test leakage.
5. **Consequence:** The M3.5 suite is hereby reclassified as **historical regression evidence**, not a fresh held-out benchmark. M4.8 establishes a second-generation frozen evaluation with strictly bounded non-overlapping partitions, explicit consumed-seed manifests, and independent scenario generation.

---

## 4. Prioritized Findings Register

| Finding ID | Severity | Affected Component | Evidence | Reproduction Procedure | Scientific Consequence | Proposed Remediation | Validation Status |
| --- | --- | --- | --- | --- | --- | --- | --- |
| `M4-AUD-01` | **Critical** | `src/rift/campaign.py` (`run_campaign`, `_store_dedup_artifact`, `_execute_task`) | Resume keys solely on `task_id` (`campaign.py:346-356`). Mutating input `trace.json` from `PASS` to `FAIL` and changing `expected_scenarios` from `PASS` to `FAIL` with `--resume` silently returned `resumed_tasks=1`, `verdict_distribution={"PASS": 1}`, `matched_count=1`. Also lacks atomic writes, truncated JSONL recovery, duplicate `task_id` detection, `checkpoint.jsonl` hashing in `manifest.json`, source-code digest binding, and per-task timeout enforcement (despite docstring line 8 claiming timeout tracking). | Run `campaign.py` on a `capture_file` cohort, corrupt `trace.json` and edit `expected_scenarios`, rerun with `resume=True`; observe stale `PASS` silently reused. | Resumed campaigns can report fabricated passing results for modified code, configs, or corrupted traces, destroying experimental provenance. | Implement M4.1 strong task/campaign identity model, atomic writes, crash-consistent checkpointing, truncated-line handling, timeout enforcement, and adversarial regression tests. | **Confirmed (Reproduced)** — Scheduled for M4.1 |
| `M4-AUD-02` | **High** | `src/rift/campaign.py:234`, `benchmark/run_frozen_eval.py:108,162`, `docs/research/EVALUATION_PROTOCOL.md` | Measured in `frozen-eval-m3/run_1/checkpoint.jsonl`: 59 tasks used `offset > 0` (`seed + offset * 1009`), 15 escaped `>= 904_000`, 7 escaped `>= 905_000`, 1 reached `910550`, 32 seeds collided across cohorts, 1 within cohort, 3 overlapped held-out minimization; 3 inconsistent range statements in M3 docs. | Parse `frozen-eval-m3/run_1/checkpoint.jsonl` and compare `used_seed` across cohorts and against documented intervals. | Violates independence between evaluation cohorts and invalidates literal claims of bounded seed partitions. | Preserve M3 artifacts with this qualification; enforce strict per-cohort seed bounds, collision rejection, and consumed-seed manifests in M4.1/M4.8. | **Confirmed (Measured)** — Qualified now; fixed in M4.1/M4.8 |
| `M4-AUD-03` | **High** | `src/rift/scenarios.py:55-96` (`_Tracker`) | `_Tracker.fill()` copies `src/rift/conformance/_oracle.py:Ledger._fill()` line-for-line. Clean controls only ever emit zero-residual checkpoints derived from the same scalar-basis equations as the production verifier. | Diff `src/rift/scenarios.py:77-96` against `src/rift/conformance/_oracle.py:71-90`. | Correlated implementation errors between generator and production oracle would pass all `generated_clean` campaign checks unnoticed unless cross-checked by an independent formulation. | Cross-verify against a 3rd independent mathematical formulation (epoch/conservation-law oracle in M4.2) and build an independent out-of-distribution scenario generator for M4.8. | **Confirmed (Source Audit)** — Scheduled for M4.2/M4.8 |
| `M4-AUD-04` | **High** | `src/rift/minimizer.py:43-66` (`extract_signature`) | `extract_signature` retains only `(status, kind, reason, first_finding_checkpoint, first_finding_field, record_kind)`. Confirmed empirically: two distinct orders (`ord_A` vs `ord_B`) failing with the same lifecycle error share identical signatures; a 3-finding checkpoint failure shares the identical signature with a 1-finding failure of completely different magnitude (`-12345` vs `999`). | Compare `extract_signature(verify_run(...))` on `ord_A` vs `ord_B` lifecycle failures and 3-field vs 1-field checkpoint failures. | Minimizer can silently substitute a different failing entity, drop simultaneous violations, or alter failure magnitude while claiming exact signature preservation. | Design versioned structured diagnostic IDs and multi-mode preservation signatures (family, invariant, entity, discrepancy, causal witness) in M4.3. | **Confirmed (Reproduced)** — Scheduled for M4.3 |
| `M4-AUD-05` | **Medium** | `benchmark/run_frozen_eval.py:46-50`, `src/rift/campaign.py:496-510` | `G8` cross-process determinism hashes only `summary.json` (minus `runtime_metrics`), omitting per-task `reason`, `findings`, `checkpoint.jsonl`, and deduplicated artifacts. `manifest.json` omits `checkpoint.jsonl` and `artifacts/`. | Inspect `frozen-eval-m3/run_1/manifest.json` and `run_frozen_eval.py:_canonical_summary_without_timing`. | Aggregate status-count hashes could match across runs even if individual failure reasons, findings, or diagnostic artifacts changed. | Include per-task canonical diagnostic hashes, `checkpoint.jsonl`, and artifact tree hashes in M4.1/M4.8 determinism verification. | **Confirmed (Artifact Audit)** — Scheduled for M4.1/M4.8 |
| `M4-AUD-06` | **Medium** | `src/rift/campaign.py:70-111,264-271`, `tests/property/test_stateful_and_metamorphic.py:464-490` | Campaign metamorphic tasks mutate both inputs and checkpoint actuals and check only `status == "PASS"` without comparing `verify_run(base)["snapshots"]` to `verify_run(trans)["snapshots"]`; only 3 of 7 relations run in campaigns; `MR-6` in Hypothesis tests omits direct snapshot-to-snapshot reflection assertion against `v_base`. | Inspect `campaign.py:264-271` and `test_stateful_and_metamorphic.py:486-490`. | Weakens metamorphic oracle testing in campaigns from relational output verification to status-only checks. | Assert exact relational snapshot transformations directly between `verify_run(base)` and `verify_run(trans)` across all 7 relations in M4.1/M4.2/M4.8. | **Confirmed (Source Audit)** — Scheduled for M4.2/M4.8 |
| `M4-AUD-07` | **Medium** | `src/rift/mutations.py` | Mutations apply coarse fixed perturbations (`+1`, `+5`, `+10`, `limit_qty + 1`) and single-fill overfills, omitting near-tolerance boundaries (`1e-8 + 1e-12`), cumulative partial overfills, subtle accounting bugs (partial-fill omission, FIFO vs average-cost divergence, missing opening fee in net PnL, float64 rounding drift), and duplicate economic fills with distinct IDs. Comment (`mutations.py:460`) and test name (`test_stateful_and_metamorphic.py:546`) say `34` while `len(MUTATION_REGISTRY) == 35`. | Inspect `src/rift/mutations.py:81-316,460`. | High detection rates (100%) on coarse faults overstate sensitivity to subtle real-world simulator defects. | Add realistic, near-tolerance, and subtle accounting fault operators in M4.8; fix stale `34 -> 35` documentation/test labels. | **Confirmed (Source Audit)** — Scheduled for M4.8 |
| `M4-AUD-08` | **Medium** | `src/rift/conformance/__init__.py:41-42` | Non-empty `coverage` short-circuits directly to `INCONCLUSIVE` before inspecting observed records. Confirmed: a `Duplicate fill ID` (unconditionally illegal regardless of missing events) returns `INCONCLUSIVE` when `coverage: ["unrelated_feed_gap"]` is present. | Add `coverage: ["unrelated_feed_gap"]` to a trace containing a duplicate fill ID and call `verify_run`. | Declared coverage gaps can mask gap-invariant lifecycle contradictions (`INV-ORD-01/03/04`). Preserved for accounting gaps (`AUD-05`), but the gap-invariant boundary must be explicitly formalized and documented. | Formalize gap-explainable vs gap-invariant contradictions in `INVARIANT_CATALOG.md` and M4.2 formal model; keep Capture v1 backward-compatible while exposing diagnostic audit mode. | **Confirmed (Reproduced)** — Scheduled for M4.2 |
| `M4-AUD-09` | **Medium** | `src/rift/conformance/_oracle.py`, `contracts.py`, `benchmark/run_frozen_eval.py:297-385` | `AUD-02` coprime-denominator stress was only tested at toy scale (30 small primes 101..257, 67-digit denominator, 1.15 ms), never under 254-digit coprime inputs, repeated partial closes/reversals, large order registries, or dense checkpoints. | Inspect `run_frozen_eval.py:297-385`. | Unverified worst-case CPU/RAM blowup in `Fraction` arithmetic under adversarial exact-rational inputs. | Construct comprehensive numerical stress benchmarks up to 1M records and implement explicit fail-safe computational/bit-length budgets returning operational/inconclusive verdicts in M4.6. | **Confirmed (Audit)** — Scheduled for M4.6 |
| `M4-AUD-10` | **Medium** | `docs/research/PRIVATE_DISCREPANCY_DOSSIER.md`, `experiments/m3_native/` | M3 tested 17 native scenarios across 3 engines and cited HftBacktest `2.4.4` `local.rs` via static source inspection (E2) without a standalone RIFT-free reproducer, source-level build, controlled causal intervention patch, or version-regression analysis. | Inspect `PRIVATE_DISCREPANCY_DOSSIER.md` and `experiments/m3_native/`. | Source-level root cause remains an observational hypothesis (E2) rather than a causally verified intervention (E4), and native coverage is too narrow for broader cross-engine claims. | Execute standalone HftBacktest forensic investigation + controlled source intervention + version bisect (M4.4) and expand native campaign to ~100 distinct scenarios (M4.5). | **Confirmed (Audit)** — Scheduled for M4.4/M4.5 |
