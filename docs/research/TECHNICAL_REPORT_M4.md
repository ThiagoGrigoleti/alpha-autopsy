# RIFT-Bench M4 Technical Research Report: Scientific Assurance, Formal Verification, and Native Engine Forensics

- **Status:** Private Research Artifact (Not for External Publication Without Owner Authorization)
- **Branch:** `feat/RIFT-M4-scientific-assurance` (stacked on M3 candidate `f0cbc8daf70f88086b00c28d0186855e7587e1cf`, PR #33)
- **Hardware Baseline:** AMD Ryzen 5 5600 (6C/12T), 16 GB RAM, Windows 11 x64 + WSL2 (`kali-linux`), CPython 3.12.13 & 3.13.5
- **Core Wheel Contract:** `rift-bench 0.1.0a1` (`Requires-Dist: []`, zero third-party runtime dependencies)

---

## Abstract

We subject the M3 RIFT-Bench adversarial conformance framework to a comprehensive scientific integrity audit, formal verification campaign, native-engine forensic investigation, and second-generation blind evaluation. First, an adversarial audit of M3 (`M4.0`) uncovered ten concrete weaknesses — most critically stale checkpoint reuse by `task_id` alone (`M4-AUD-01`), precondition-retry seed escape and 32 cross-cohort collisions in M3's frozen campaign (`M4-AUD-02`), coarse failure signatures collapsing 8/8 adversarial failure pairs (`M4-AUD-08`), and rational-arithmetic bit exhaustion (`AUD-02`). We remediated each weakness (`M4.1`, `M4.3`, `M4.6`) while preserving all historical M3 artifacts unmodified.

Second, we grounded the accounting and order-lifecycle specification in three-tier formal assurance (`M4.2`): explicit-state bounded model checking across single-order ($Q \in \{1..4\}$, 46 states, 524 transitions) and multi-order interleaved ($K=2, Q=2$, 121 states, 1,900 transitions) lifecycles, 6,292 exhaustive bounded accounting fill sequences plus 1,296 metamorphic checks verified simultaneously by three structurally independent oracles (production, functional lot-pool, and a new position-epoch conservation oracle), and unbounded single-step Z3 `QF_NRA` SMT proofs (`6/6` properties proven `unsat`).

Third, we conducted an independent source-level forensic investigation of `HftBacktest 2.4.4` (`M4.4`), reproducing issue `#316` without importing RIFT-Bench and uncovering **two previously undocumented native accounting defects**: multi-level taker sweep / IOC partial-fill omission in `partialfillexchange.rs` (`DISC-HFT-02`) and **duplicate fill double-counting on rejected cancel/modify requests affecting both `PartialFillExchange` and the default `NoPartialFillExchange`** in `local.rs:102` (`DISC-HFT-03`). A controlled source-level Rust intervention proved that a naive one-line `PartiallyFilled` patch introduces two new double-counting regressions (`7/15` pass), whereas a surgical 3-file candidate patch achieves `15/15` forensic pass + `22/22` upstream `cargo test --lib` pass with zero regressions. An 8-release version bisect (`2.0.0–2.4.4`) mapped the exact introduction boundaries of all three defects.

Fourth, we scaled native conformance testing to **105 unique declarative scenarios (210 executions across 2 fresh processes per engine)** spanning `Backtrader 1.9.78.123`, `NautilusTrader 1.231.0`, and `HftBacktest 2.4.4` (`M4.5`), achieving 100% cross-process byte-identical captures and triaging all findings across an 8-class taxonomy (`14` confirmed native defects in HftBacktest, `0` unexpected discrepancies across Backtrader and NautilusTrader).

Finally, we validated scaling up to **999,997 records** (`M4.6`, `4.31×` faster and `6.89×` lower peak Python memory on dense checkpoints, with a `12,000`-bit exact fail-safe), positioned RIFT-Bench against 20 verified primary literature works (`M4.7`), and executed a pre-registered, separate-process blind second-generation evaluation (`M4.8`) plus a `100,000`-scenario exploratory stress campaign (`99,336/99,336` applicable matched in `62.44 s`). Revision 1 of Gen-2 caught a real within-cohort retry-stride collision (`G8` failed; preserved unmodified), which was fixed at root cause in `src/rift/campaign.py`; Revision 2 passed **10/10 gates** (`6,450/6,450` matched, Wilson 95% CI `[99.9405%, 100.000%]`, `0` incorrect conclusive verdicts, `0` collisions, `0` escapes) alongside `22/22` software mutant kills.

---

## 1. Consolidated Evidence Matrix (M4.0 – M4.9)

| Milestone | Core Scientific Objective | Key Quantitative Evidence | Primary Document / Artifact |
| :---: | :--- | :--- | :--- |
| **M4.0** | Adversarial audit of M3 claims & seed hygiene | 10 findings (`M4-AUD-01..10`); measured 59 retried seeds, 15 escapes `>= 904k`, 32 cross-cohort collisions, `0` dev-seed overlap | `docs/research/M4_0_SCIENTIFIC_INTEGRITY_AUDIT.md` |
| **M4.1** | Cryptographic campaign identity & crash-consistent resume | v2 checkpoints, `record_sha256`, atomic writes, `verify-artifacts`, disjoint retry strides (`retry_stride >= count`), `14/14` adversarial tests | `docs/architecture/CAMPAIGN_INTEGRITY.md` |
| **M4.2** | Formal verification & bounded model checking | 46 single-order + 121 interleaved states (`2,424` transitions), `6,292` accounting + `1,296` metamorphic sequences across 3 independent oracles, **`6/6` Z3 `QF_NRA` unbounded inductive proofs (`unsat`)**, `0` counterexamples | `docs/research/M4_2_FORMAL_VERIFICATION.md` |
| **M4.3** | Counterexample fidelity & structured diagnostics | 5 signature modes (`v2`); adversarial pair separation improved **`0/8 (0%)` -> `7/8 (87.5%)`** (`discrepancy`, `83.9%` reduction) & **`8/8 (100%)`** (`causal_witness`, `78.4%` reduction) | `docs/research/M4_3_COUNTEREXAMPLE_FIDELITY.md` |
| **M4.4** | HftBacktest native forensic investigation | Standalone zero-RIFT repro (`3/3` clean PASS, `8/8` defect FAIL); **3 distinct native defects** (`DISC-HFT-01`, `DISC-HFT-02`, `DISC-HFT-03`); controlled Rust patch **`3/15 -> 7/15 (naive, 2 regressions) -> 15/15 (surgical)`** + `22/22` upstream tests; 8-version PyPI bisect (`2.0.0–2.4.4`) | `docs/research/M4_4_HFTBACKTEST_FORENSIC_DOSSIER.md` |
| **M4.5** | Expanded 3-engine native adversarial campaign | **105 unique scenarios / 210 native runs** (`Backtrader`: 36, `NautilusTrader`: 36, `HftBacktest`: 33), `100%` cross-process byte-identical, `14` confirmed native defects (HftBacktest), `0` unexpected defects (BT/NT), negative 4th-engine triage (`ABIDES`, `LEAN`) | `docs/research/M4_5_NATIVE_ADVERSARIAL_CAMPAIGN.md` |
| **M4.6** | Numerical robustness (`AUD-02`) & scaling | `12,000`-bit fail-safe (`INCONCLUSIVE`, never wrong `PASS`/`FAIL`); **`4.31×` faster & `6.89×` less peak Python memory** on dense checkpoints; **`999,997` records in `58.43 s` (`17,114 rec/s`, `678 MiB` actual Windows RSS)** | `docs/research/M4_6_NUMERICAL_ROBUSTNESS_AND_PERFORMANCE.md` |
| **M4.7** | Verified literature review & positioning | 20 primary peer-reviewed / authoritative references with verified DOIs; related-work matrix & non-inflated contribution statement | `docs/research/M4_7_LITERATURE_AND_POSITIONING.md` |
| **M4.8** | Second-generation blind frozen evaluation + 100k stress | Rev 1 preserved (`6,450/6,450`, `G8` caught 1 stride collision -> fixed); **Rev 2: `10/10` gates PASS (`6,450/6,450`, `0` collisions, `0` escapes, Wilson 95% CI `[99.9405%, 100%]`)**; 100k exploratory (`99,336/99,336` applicable in `62.44 s`); `22/22` SW mutants killed | `docs/research/FROZEN_EVALUATION_RESULTS_M4_GEN2.md` |
| **M4.9** | Reproducibility bundle & offline HTML reporting | Single-command `benchmark/reproduce_m4.py` (`--profile core/full`, `--verify`), stdlib-only `rift report --format html`, ADR-0006, clean Python 3.12 & 3.13 offline wheels | `docs/adr/0006-m4-scientific-assurance-and-campaign-integrity.md` |

---

## 2. M4.0 — Adversarial Audit of M3 Foundations

Treating every M3 claim as a falsifiable hypothesis revealed ten findings (`M4-AUD-01..10`) recorded in `docs/research/M4_0_SCIENTIFIC_INTEGRITY_AUDIT.md`:

- **Measured M3 seed contamination (`M4-AUD-02`):** Inspecting every `used_seed` in M3's preserved `frozen-eval-m3/run_1/checkpoint.jsonl` showed `59` tasks retried via `seed + offset * 1009` (`offset` up to `9`), `15` seeds escaped `>= 904_000`, `7` escaped `>= 905_000` (max `910,550`), `32` cross-cohort seed collisions, `1` within-cohort collision, and `3` overlaps with held-out minimization — but **`0` overlap with development seeds (`10_000..~19_500`)** and zero post-hoc editing after pre-registration commit `c4e1c7a`. M3's historical report was formally qualified rather than rewritten.
- **Resumption integrity defect (`M4-AUD-01`):** Reproduced live in M4.0: modifying an input capture file, changing expected verdicts, or altering verifier code while reusing `--resume` silently returned stale `PASS` verdicts because M3 keyed checkpoints only on `task_id`.
- **Other resolved findings:** Weak metamorphic checking (`M4-AUD-05`, fixed in M4.1 to check all 7 exact relational snapshot identities), coarse minimizer signatures (`M4-AUD-08`, fixed in M4.3), stale `"34"` operator doc-comments (`M4-AUD-07`, fixed in M4.8 alongside 10 realistic subtle fault operators), and `AUD-02` rational bit explosion (fixed in M4.6).

---

## 3. M4.1 — Campaign Integrity & Crash-Consistent Execution

`src/rift/campaign.py` (`CHECKPOINT_FORMAT_VERSION = 2`) enforces:
1. **Cryptographic identity:** `compute_code_identity()` hashes source bytes of all core modules (`verifier`, `campaign`, `minimizer`, `mutations`, `scenarios`, `adapters`) rather than relying on static package versions; every task carries a semantic `task_fingerprint` binding spec, input capture SHA-256, subsystem digests, and Python version.
2. **Crash consistency:** Atomic file writes (`tmp + flush + fsync + os.replace`), per-record `record_sha256`, safe recovery of a torn final JSONL line, and strict rejection of non-final corruption, tampered checksums/artifacts, stale fingerprints, or duplicate `task_id`s.
3. **Mathematical seed disjointness:** Under `enforce_disjoint_seeds = true`, cohorts cannot overlap on `[seed_start, seed_end]` AND retry-enabled cohorts require `retry_stride >= count` (preventing residue-class collisions across workers without shared state — a safeguard directly motivated by M4.8 Rev 1).
4. **Operational safety & auditability:** Sliding-window bounded `ThreadPoolExecutor` (`1..4` workers), enforced `task_timeout_sec` yielding explicit `TIMEOUT`/`ERROR` outcomes (never silent `PASS`), canonical ordering yielding identical `canonical_results_sha256` across `w=1`, `w=4`, and truncated crash-resume, plus `rift verify-artifacts --dir <path>`.

---

## 4. M4.2 — Formal Verification & Bounded Model Checking

We deliberately distinguish **bounded exhaustive model checking** from **unbounded deductive proof**:

1. **Order Lifecycle BMC (`experiments/m4_formal/lifecycle_bmc.py`):**
   - Single-order ($Q \in \{1..4\}$): **46 reachable states, 524 transitions, 0 counterexamples** across all 8 lifecycle invariants (no execution after terminal state, overfill prohibition, `cancel_ack` requires `pending_cancel`, duplicate fill ID rejection, reject-vs-fill immunity, fill/cancel quantity conservation, invalid transitions cannot yield `PASS`, exact reachability of all 9 declared states and unreachability of the 3 invalid states).
   - Multi-order interleaved ($K=2$ orders, $Q=2$): **121 reachable states ($11^2$), 1,900 transitions, 0 counterexamples** confirming zero cross-order state interference.
2. **Triple-Oracle Bounded Accounting BMC (`experiments/m4_formal/accounting_bmc.py`):**
   - Introduced a third mathematically distinct oracle (`experiments/m4_formal/epoch_conservation_oracle.py`) computing realized PnL purely from position epochs, cost-retention ratios, and the conservation identity `realized_gross = gross_flow + residual_cost_basis` (zero incremental PnL accumulator, AST-verified zero `rift`/`tests` imports).
   - Verified **6,292 exhaustive fill sequences** (lengths 1–4 covering opens, adds, partial closes, exact flattens, zero-crossing reversals, reopens, positive fees, negative maker rebates, and fractional multipliers `1, 5/2, 1/3`) plus **1,296 metamorphic checks** across all 3 oracles simultaneously: **0 counterexamples**.
3. **Unbounded Single-Step Z3 `QF_NRA` Inductive Proofs (`experiments/m4_formal/smt_z3_proof.py`):**
   - Using ephemeral `z3-solver 5.5.0` (kept outside core dependencies), proved **6/6 unbounded single-step transition theorems** (`SMT-01..SMT-06`: exact position conservation, cash-flow conservation, `INV-ACC-07` inductive preservation across add/partial-close/exact-flatten/reversal branches, net-gross fee identity, flat-position equivalence, and multiplier/quantity scaling homogeneity) as `unsat` (zero counterexamples over $\mathbb{Q}$) in `0.35 s`.
   - **Explicit limitation:** Bounded model checks guarantee exhaustiveness *only within declared state/depth bounds*; Z3 proofs cover single-step accounting semantics over $\mathbb{Q}$ and do not formally prove CPython memory/runtime bounds or external simulator Rust/C++ code.

---

## 5. M4.3 — Counterexample Fidelity & Structured Diagnostics

Auditing `extract_signature` v1 on 8 adversarial collision pairs (different order IDs, different fill IDs, simultaneous accounting faults, different causal prefixes, distinct lifecycle errors of the same class, discrepancy magnitude shifts, multi-checkpoint evidence, generic error strings) revealed **`0 / 8 (0.0%)` separation** under v1.

We introduced `SIGNATURE_VERSION = 2` (`src/rift/minimizer.py`) with structured `DIAG-*`/`INV-*` classification and 5 explicit preservation modes:

| Mode | Adversarial Pair Separation | Mean Record Reduction | Median Record Reduction | Mean Oracle Evals | Failure Preservation & Stability |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `v1_legacy` (baseline) | `0 / 8` (`0.0%`) | `86.20%` | `90.91%` | `4.52` | `42 / 42` |
| `v2_family` | `3 / 8` (`37.5%`) | `86.20%` | `90.91%` | `4.52` | `42 / 42` |
| `v2_invariant` | `3 / 8` (`37.5%`) | `86.20%` | `90.91%` | `4.52` | `42 / 42` |
| `v2_entity` | `6 / 8` (`75.0%`) | `83.91%` | `90.91%` | `6.45` | `42 / 42` |
| **`v2_discrepancy` (default)** | **`7 / 8` (`87.5%`)** | **`83.89%`** | **`90.91%`** | **`6.48`** | **`42 / 42`** |
| **`v2_causal_witness`** | **`8 / 8` (`100.0%`)** | **`78.35%`** | **`88.89%`** | **`6.74`** | **`42 / 42`** |

---

## 6. M4.4 — HftBacktest Native Forensic Investigation

Full dossier: `docs/research/M4_4_HFTBACKTEST_FORENSIC_DOSSIER.md` (upstream source & Rust builds strictly external in `D:\Projetos\_artifacts\rift-bench\forensics\`; MIT license preserved; zero upstream publication).

### 6.1 Standalone Zero-RIFT Reproduction (Phase A)
`experiments/m4_hft_forensics/standalone_repro.py` (zero `rift` imports, exact `Fraction` independent expectations) ran across two fresh processes with byte-identical output (`F39BDCE9...`): **3/3 clean full-fill controls PASS**, **8/8 defect probes reproduced**.

### 6.2 Source-Level Root-Cause Analysis (Phase B — `hftbacktest` `py-v2.4.4` / `rust-v0.9.4`, `a244a14`)
Inspecting `local.rs`, `l3_local.rs`, `partialfillexchange.rs`, and `state.rs` uncovered **three distinct native defects** (two previously unreported beyond upstream issue `#316`):

| Defect ID | Upstream Source Location | Affected Exchange Mode(s) | Exact Observed Accounting Failure |
| :--- | :--- | :--- | :--- |
| **`DISC-HFT-01`** (issue `#316`) | `local.rs:102` (`if order.status == Status::Filled`) | `PartialFillExchange` | Drops all `Status::PartiallyFilled` executions (`BUY/SELL partial+cancel`: pos `0` vs `±5`; multi-partial `5+5+10`: pos `10` vs `20`). |
| **`DISC-HFT-02`** *(NEW)* | `partialfillexchange.rs:418-648` (`ack_new` calling `fill::<false>` across multi-level sweeps) | `PartialFillExchange` | Multi-level taker sweeps (`GTC`/`FOK`/`IOC`/`Market`) overwrite `exec_qty` before local sees earlier fills (`5+7 -> 7` instead of `12`); `IOC` partial-then-expire loses fill completely (`0` vs `5`). |
| **`DISC-HFT-03`** *(NEW)* | `local.rs:102` calls `apply_fill(&order)` *before* checking `order.req == Status::Rejected` (`line 109`) | **BOTH `PartialFillExchange` AND DEFAULT `NoPartialFillExchange`** | Calling `cancel()` or `modify()` on an already-`Filled` order causes the rejected-request response (carrying `status == Filled`) to **double-count position, cash, fees, and `num_trades`** (`5 -> 10`). |

### 6.3 Controlled Rust Source Intervention (Phase C — WSL Isolated Cargo)
Compiled unmodified `a244a14` and two controlled patch candidates against a 15-case Rust forensic test matrix + upstream `cargo test --lib` (`22` tests):

| Build Variant | Upstream `cargo test --lib` | Forensic Matrix (15 cases) | Regressions Introduced |
| :--- | :---: | :---: | :--- |
| Unmodified `a244a14` baseline | `22 / 22` PASS | `3 / 15` PASS (`12` FAIL across `DISC-HFT-01/02/03`) | Baseline |
| **Intervention A** (naive 1-line `PartiallyFilled` check in `local.rs`) | `22 / 22` PASS | `7 / 15` PASS (`8` FAIL) | **Introduced 2 NEW double-counting regressions** (`regr_modify_after_partial_fill`: `10 vs 5`; `regr_cancel_fill_race_after_partial`: `25 vs 20`) |
| **Intervention B** (private surgical patch across `local.rs`, `l3_local.rs`, `partialfillexchange.rs`: guard `order.req != Status::Rejected` + track `apply_fill` per-fill delta/emitted response on sweeps) | **`22 / 22` PASS** | **`15 / 15` PASS** | **`0` regressions** |

### 6.4 8-Release Version Regression Bisect (Phase D — PyPI `2.0.0` to `2.4.4`)
- `DISC-HFT-01`: Confirmed affected across **`2.0.0–2.4.4`** (commit `c60d774` in `2.4.1` only fixed order deletion on partial fill, not `local.rs` accounting).
- `DISC-HFT-02`: Confirmed affected across **`2.1.1–2.4.4`** (`2.0.0–2.1.0` used an incompatible legacy exchange API; intervals between unprobed patch tags marked unknown).
- `DISC-HFT-03`: Confirmed **unaffected in `2.0.0–2.1.0`**, **affected in `2.1.1–2.4.4`** (introduced when rejected-request response handling began re-delivering filled order snapshots before the `Status::Rejected` guard).

---

## 7. M4.5 — Expanded Native Engine Adversarial Campaign (105 Scenarios / 210 Runs)

Full report: `docs/research/M4_5_NATIVE_ADVERSARIAL_CAMPAIGN.md`.
Separated `raw_native/` observations from `normalized_captures/`, verified cross-process capture byte-identity (`2` fresh runs per engine), and applied an 8-class defect-triage taxonomy:

| Engine & Pinned Version | Unique Scenarios | Total Executions | Cross-Process Identical | `PASS` | `FAIL` | `INCONCLUSIVE` | Defect Triage Summary |
| :--- | :---: | :---: | :---: | :---: | :---: | :---: | :--- |
| `Backtrader 1.9.78.123` | `36` | `72` | **Yes** | `32` | `0` | `4` | `32` `negative_result`, `4` `observation_limitation` (futures multipliers `2,5,10` lacking `gross_flow`; `0` accounting discrepancies) |
| `NautilusTrader 1.231.0` | `36` | `72` | **Yes** | `26` | `0` | `10` | `26` `negative_result`, `10` `observation_limitation` (`MARGIN`/`CryptoFuture` `mult=2,5,10` lacking `gross_flow`; `0` discrepancies) |
| `HftBacktest 2.4.4` | `33` | `66` | **Yes** | `0` | `10` | `23` | **`14` `confirmed_native_defect`** (`DISC-HFT-01/02/03`: 10 `FAIL` + 4 `INCONCLUSIVE` with confirmed findings on partial-coverage runs), `19` `observation_limitation` (18 clean controls with 0 findings + 1 coverage gap) |
| **Total** | **`105`** | **`210`** | **100%** | `58` | `10` | `37` | **14 confirmed native defects (HftBacktest); 0 unexpected discrepancies (BT/NT)** |

**4th-Engine Feasibility Triage (Negative Result Retained):** Evaluated `ABIDES` (`abides-markets` absent from PyPI / pinned to legacy Python 3.8–3.9) and `QuantConnect LEAN` (requires full .NET/C# SDK build); neither was shoehorned into a superficial adapter.

---

## 8. M4.6 — Numerical Robustness (`AUD-02`) & Performance Engineering

Full report: `docs/research/M4_6_NUMERICAL_ROBUSTNESS_AND_PERFORMANCE.md`.
- **Fail-safe bound:** `DEFAULT_MAX_RATIONAL_BITS = 12_000` intercepts hostile coprime / repeated-partial-close rational growth (`60` prime partial closes reached `15,931` bits and previously crashed CPython's `4,300`-digit `str(int)` cap) and cleanly returns `INCONCLUSIVE` (`resource_limit_exceeded = "rational_bit_length"`) without ever switching to floating point or emitting an incorrect verdict.
- **Profile-guided exact optimizations:** Incremental `Ledger._order_states`, fast exact order-map comparison, canonical-string fast-path, and regex `is_exact` fast-path yielded:
  - **Dense checkpoints (10k records, 100 checkpoints):** `5,818 ms -> 1,351 ms` (**`4.31×` faster**), peak Python memory `62.45 MiB -> 9.07 MiB` (**`6.89×` reduction**).
  - **500k realistic records:** `34.43 s -> 24.53 s` (**`+40.4%` throughput**, `20,382 rec/s`).
  - **~1M realistic records (`999,997` records):** **`58.43 s` (`17,114 rec/s`)**, `271.19 MiB` peak Python traced allocation, **`678.01 MiB` actual Windows RSS** (verified via Win32 `psapi.GetProcessMemoryInfo`).

---

## 9. M4.7 & M4.8 — Literature Positioning and Second-Generation Frozen Evaluation

- **Literature Review (`docs/research/M4_7_LITERATURE_AND_POSITIONING.md`):** Positioned RIFT-Bench against 20 verified primary publications (CADE-26, JAR 2025, TACAS 1999/2008, TSE 2002/2011/2015, PLDI 2011, ICFP 2000, ICST 2020, CSUR 2018, SIGSIM-PADS 2020, JCF 2016, Science 2011, ACM Badging v1.1). RIFT-Bench does **not** claim to be the first formal or differential trading verifier; its defensible contribution is an **open-specification, zero-dependency, exact-rational offline conformance verifier combining triple-oracle accounting assurance, observation-faithful v2 counterexample minimization, cryptographic crash-consistent campaigns, and empirical multi-engine forensics across heterogeneous open-source quantitative simulators**.
- **Second-Generation Frozen Evaluation (`docs/research/FROZEN_EVALUATION_RESULTS_M4_GEN2.md`):**
  - **Gen-2 Rev 1 (`50663e5`, `5M` namespace, preserved unmodified):** `6,450 / 6,450` verdict accuracy, `9/10` gates passed; Gate `G8` caught 1 real within-cohort seed collision (`5300028 + 1009 = 5301037` because `count = 1050 > retry_stride = 1009`), triggering the root-cause fix in `src/rift/campaign.py` (`962b5ea`, `988fa3d`).
  - **Gen-2 Rev 2 (`988fa3d`, `6M` namespace):** **10/10 gates PASSED** — `6,450 / 6,450` matched (Wilson 95% CI `[99.9405%, 100.000%]`), `0` incorrect conclusive verdicts (Wilson 95% upper bound `0.0595%`), `1,000 / 1,000` blind independent OOD clean controls (100% triple-oracle agreement), `1,000 / 1,000` subtle realistic faults (`100/100` on each of 10 operators including `1.001e-8` boundary breach and synthetic `DISC-HFT-01/03`), `0` seed collisions, `0` partition escapes, identical canonical SHA-256 `add4bb9d...` across `w=1`, `w=4`, and truncated crash-resume (`1` torn line recovered), and `105 / 105` held-out v2 minimizations (`84.54%` mean / `90.91%` median reduction, `5.90` mean evals).
  - **Exploratory 100,000-scenario stress campaign (`2M` namespace):** `99,336 / 99,336` applicable matched (`664` explicitly reported `SKIPPED_PRECONDITION`, `0` incorrect conclusive, Wilson 95% upper bound `0.0039%`) in `62.435 s` (`1,601.7 scen/s`).
  - **Oracle software mutation self-test:** **`22 / 22` (`100.0%`)** software mutants killed against the hardened M4.6 verifier.

---

## 10. Threats to Validity, Limitations & Reproducibility

1. **Statistical vs. Formal Guarantees:** Empirical zero-error runs provide Wilson upper bounds on tested distributions (`<= 0.0595%` confirmatory, `<= 0.0039%` exploratory at 95% confidence), never a proof of zero bugs on unseen inputs.
2. **Scope Boundaries:** The production verifier audits single-instrument, single-currency, flat-start `linear_average_cost` accounting and the 9-state order lifecycle. Multi-currency FX, margin liquidation, short-borrow financing, FIFO/LIFO tax lots, and market microstructure matching physics remain outside the production contract (abstaining cleanly as `INCOMPARABLE` or `INCONCLUSIVE`).
3. **One-Command Independent Reproduction:** `python benchmark/reproduce_m4.py --output ./m4-repro-bundle --profile core` reproduces the M4.2 BMC, M4.3 minimization, M4.6 `AUD-02` fail-safe, M4.1 crash-consistent campaign, static offline HTML reports, and SHA-256 manifest in `~4 s` with zero third-party packages; `--profile full` adds Gen-2 Rev 2; `--verify <dir>` audits every hash and campaign directory independently.
4. **Remaining Non-Technical Blockers:** Hosted GitHub Actions CI remains blocked by repository billing lock `#22`; public licensing/redistribution remains gated on `#4`. All M4 research artifacts remain private pending owner authorization.
