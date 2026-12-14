# ADR 0006: M4 Scientific Assurance, Cryptographic Campaign Integrity, and Formal Verification Architecture

- **Status:** Accepted
- **Date:** 2026-12-14
- **Branch:** `feat/RIFT-M4-scientific-assurance`
- **Supersedes / Extends:** [ADR 0005](0005-adversarial-conformance-and-campaign-architecture.md)

---

## Context

The M4.0 adversarial integrity audit (`docs/research/M4_0_SCIENTIFIC_INTEGRITY_AUDIT.md`) identified ten scientific and engineering weaknesses in the M3 framework, including:

1. **Stale checkpoint reuse (`M4-AUD-01`):** `src/rift/campaign.py` resumed tasks solely by `task_id`, silently allowing stale results to survive edits to input captures, configs, mutation rules, or verifier source code (even when the package version `0.1.0a1` remained unchanged).
2. **Seed-partition escape and collisions (`M4-AUD-02`):** Precondition retries using `seed + offset * 1009` lacked hard `seed_end` bounds and (discovered in M4.8 Rev 1) could still collide within a cohort whenever `count > retry_stride`.
3. **Metamorphic relation under-checking (`M4-AUD-05`):** Campaign metamorphic cohorts only checked `PASS`, not exact relational snapshot identities (`affine_time`, `qty_fee_scale`, `sign_reflection`, `fill_splitting`, `fee_repartition`, `multiplier_fee_scale`, `rejected_order_insert`).
4. **Coarse counterexample signatures (`M4-AUD-08`):** `extract_signature` v1 collapsed 8/8 distinct adversarial failure pairs into identical signatures.
5. **Unbounded exact rational bit growth (`AUD-02`):** Repeated prime-denominator partial closes grew exact `Fraction` bit-lengths past CPython's 4,300-digit string-conversion limit without a controlled operational fail-safe.
6. **Single-model assurance limits (`M4-AUD-04`, `M4-AUD-06`):** M3 relied on empirical fuzzing and two incremental oracles rather than explicit bounded model checking, a structurally distinct conservation-epoch oracle, and unbounded SMT proofs.

---

## Decisions

### 1. Cryptographic Campaign Identity & Crash-Consistent Checkpoints (`M4.1`)
- Introduce `CHECKPOINT_FORMAT_VERSION = 2` with source-byte `compute_code_identity()` (hashing verifier, campaign, minimizer, mutations, scenarios, and adapter modules rather than trusting package version alone).
- Bind every task to a semantic `task_fingerprint` (SHA-256 over canonical task spec, input capture SHA-256, subsystem digests, and Python version), distinct from operational run identity (`run_id`, timing, worker count).
- Enforce atomic writes (`tmp + flush + fsync + os.replace`), per-record `record_sha256` checksums in `checkpoint.jsonl`, automatic recovery of trailing truncated lines, rejection of non-final corruption / tampered artifacts / stale fingerprints / duplicate task IDs, bounded sliding-window worker scheduling, enforced `task_timeout_sec`, and independent auditing via `rift verify-artifacts --dir <path>`.
- Under `enforce_disjoint_seeds = true`, enforce disjoint cohort `[seed_start, seed_end]` intervals **and** `retry_stride >= count` for all retry-enabled cohorts so residue classes modulo `retry_stride` are pairwise disjoint across all tasks without inter-thread state.

### 2. Three-Tier Formal Assurance Without Core Dependencies (`M4.2`)
- Keep formal tooling (`z3-solver`) strictly out of `pyproject.toml` (`dependencies = []`).
- Implement an independent 3rd accounting oracle (`experiments/m4_formal/epoch_conservation_oracle.py`) derived from position epochs, cost-retention ratios, and `INV-ACC-07` conservation (zero incremental PnL accumulator, zero `rift`/`tests` imports).
- Provide explicit-state bounded model checkers (`lifecycle_bmc.py`, `accounting_bmc.py`) plus unbounded single-step Z3 `QF_NRA` inductive proofs (`smt_z3_proof.py`). Clearly separate bounded exhaustion from unbounded inductive proofs in all reports.

### 3. Structured Diagnostic IDs & Versioned Multi-Mode Signatures (`M4.3`)
- Upgrade `src/rift/minimizer.py` to `SIGNATURE_VERSION = 2` with deterministic `DIAG-*`/`INV-*` diagnostic classification and 5 explicit preservation modes: `family`, `invariant`, `entity`, `discrepancy` (new default), and `causal_witness`, exposed via `rift minimize --mode`.
- Retain `extract_signature_v1()` exclusively as a historical benchmark baseline.

### 4. Exact-Arithmetic Fail-Safe & Profile-Guided Caching (`M4.6`)
- Enforce `DEFAULT_MAX_RATIONAL_BITS = 12_000` in `src/rift/conformance/_oracle.py`, raising `ResourceBudgetExceeded` and mapping cleanly to `INCONCLUSIVE` with `resource_limit_exceeded = "rational_bit_length"` — never floating-point fallback and never an incorrect `PASS`/`FAIL`.
- Maintain incremental `Ledger._order_states`, direct exact checkpoint comparisons, and canonical-string fast-paths while preserving bit-exact equivalence with the unoptimized reference oracle.

### 5. Separate-Process Blind Evaluation & Zero-Dependency Static HTML Reports (`M4.8`, `M4.9`)
- Separate fixture generation from blind verification (unlabeled Capture v1 JSON inputs only) and publish Wilson 95% empirical intervals rather than claiming zero failure probability from zero observed errors.
- Preserve every failed evaluation revision unmodified (`Gen-2 Rev 1`) and require a fresh disjoint seed namespace for remediated revisions (`Gen-2 Rev 2`).
- Provide stdlib-only offline HTML reporting (`src/rift/html_report.py`, `rift report --format html`) and a single-command reproducibility/audit harness (`benchmark/reproduce_m4.py`) with relative artifact paths.

---

## Consequences

- **Positive:** Resumed campaigns cannot silently serve stale results; seed collisions are mathematically prevented under `enforce_disjoint_seeds`; diagnostic fidelity rose from `0/8` to `7/8` (`discrepancy`) / `8/8` (`causal_witness`); hostile `AUD-02` inputs fail closed as `INCONCLUSIVE`; dense-checkpoint performance improved `4.31×` with `6.89×` lower peak Python memory; core wheel stays strictly zero-dependency (`Requires-Dist: []`).
- **Trade-offs:** Legacy M3 `checkpoint.jsonl` v1 files cannot be resumed directly under v2 and must be re-executed cleanly (preserving M3 historical artifacts read-only). `discrepancy` mode increases mean minimizer oracle calls slightly (~5.9–6.5 vs ~4.5) in exchange for preventing cross-entity / cross-invariant counterexample drift.
