# RIFT-Bench M5 Technical Research Report: Market Microstructure, Temporal Causality & Execution Integrity

- **Status:** Private Research Artifact (Local Branch `feat/RIFT-M5-microstructure-integrity` — Not Pushed Pending Authorization; Not for External Publication)
- **Base Candidate:** `feat/RIFT-M4-scientific-assurance` (`751246c66d68d81aaf068f16663f3918de69e143`, Draft PR #34)
- **Production Core Impact:** Zero changes to `src/rift/` or `pyproject.toml` (`Requires-Dist: []` preserved)

---

## Abstract

We investigate whether independent, observable market and order evidence can establish violations of market microstructure, information availability, temporal causality, and execution constraints without duplicating a matching engine or misclassifying legitimate simulator modeling choices as defects. First, an adversarial audit of the M4 exploratory prototype (`M5.0`) confirmed **19 / 19 foundational weaknesses** (`5` false PASS, `6` unqualified PASS, `3` false FAIL, `4` silent coercions, `1` misattribution), establishing that the M4 prototype must be withdrawn as verification evidence.

Grounded in 17 verified primary publications, regulatory standards, protocol specifications, and simulator manuals (`M5.1`), we designed and implemented `MicroTrace v1-experimental` (`M5.2–M5.5`) as a strictly isolated, zero-dependency research verifier modeling execution evidence as a partially ordered causal event graph across explicit `exchange` and `local` clock domains. Every invariant (`INV-CAUS-01..04`, `INV-MKT-01..06`, `INV-QUE-01..02`) is strictly conditional on declared venue semantics and observability: historical replay abstains (`INCONCLUSIVE`) on displayed-depth conservation rather than false-failing, auctions and consolidated feeds map to `INCOMPARABLE` for continuous uncrossed-book checks, and L2 MBP queue verification uses deterministic partial-identification interval bounds `[ahead_min, ahead_max]` (cross-checked with an optional Z3 `QF_LRA` feasibility solver) rather than fabricating exact queue positions.

Live isolated experiments across `HftBacktest 2.4.4` and `NautilusTrader 1.231.0` (`M5.6`, 12 unique native scenarios / 24 executions, 100% cross-process byte-identical) validated replay-vs-consumable liquidity contrasts (`liquidity_consumption=False` vs `True`) and empirically exposed a concrete architectural model contrast between HftBacktest's continuous-time inflight latency queue and NautilusTrader's data-tick-driven inflight command wake-up (`OrderFilled.ts_event == ts_init`). Development validation (`M5.7–M5.8`) verified `500/500` multi-regime clean workloads (`500/500` dual-oracle agreement with a structurally independent reference model), `200/200` dual-clock timestamp translations, `450/450` mutations across 18 operators, and **`103,082 events/sec`** on a 10,000-event bursty workload.

A pre-registered frozen confirmatory evaluation (`M5.10`, commit `d2ee2aa`, disjoint `9_000_000..9_999_999` seed namespace) passed **10 / 10 quality gates**: **`3,900 / 3,900` matched** (Wilson 95% CI `[99.9016%, 100.000%]`), **`0` incorrect conclusive verdicts** (Wilson 95% upper bound `0.0984%`), `0` seed collisions, `0` partition escapes, and byte-identical cross-process canonical hash `14ef47588a3a5ca5...` in `0.877 s`. In parallel (`M5.11`), we audited upstream `nkaz001/hftbacktest` public prior art, assembled and SHA-256-verified a 21-file private M4 forensic evidence package (`D:\Projetos\_artifacts\rift-bench\forensics\m4-evidence-package`), and drafted a private, unsent maintainer technical disclosure.

---

## 1. Consolidated M5 Evidence Matrix

| Milestone | Objective | Key Quantitative / Empirical Evidence | Primary Reference |
| :---: | :--- | :--- | :--- |
| **M5.0** | Adversarial audit of M4 prototype | **19 / 19** weaknesses confirmed (`5` false PASS, `6` unqualified PASS, `3` false FAIL, `4` silent coercions, `1` misattribution); M4 prototype frozen unmodified | `docs/research/M5_0_PROTOTYPE_AUDIT.md` |
| **M5.1** | Literature review & observability taxonomy | 17 verified primary DOIs/standards/specs (Lamport, Cont/Stoikov, Gould, Hasbrouck/Saar, Huang/Lehalle/Rosenbaum, Budish/Cramton/Shim, Manski, Passmore, Sarswat, RTS 25, Reg NMS 610, ITCH 5.0, CME Globex, FIX 59/18) + 12-invariant precondition taxonomy | `docs/research/M5_1_MICROSTRUCTURE_LITERATURE_AND_TAXONOMY.md` |
| **M5.2–M5.5** | MicroTrace v1-experimental verifier + Z3 queue SMT | 24 typed events, `exchange`/`local` clocks, `INV-CAUS-01..04`, `INV-MKT-01..06`, `INV-QUE-01` (L3 MBO exact FIFO + CME/always priority loss), `INV-QUE-02` (L2 partial identification) + Z3 `QF_LRA` (`4/4` SAT/UNSAT), `11/11` regression tests covering all `W01..W18` | `experiments/m5_microstructure/microtrace/`, `tests/unit/test_microtrace.py` |
| **M5.6** | Native HftBacktest & NautilusTrader experiments | `12` unique scenarios (`24` runs), **100% cross-process byte-identical**; validated `liquidity_consumption` replay contrast & exposed HftBacktest continuous-time vs NautilusTrader tick-driven inflight latency model contrast | `docs/research/M5_6_NATIVE_MICROSTRUCTURE_EXPERIMENTS.md` |
| **M5.7–M5.8** | Independent bounded reference model, 18-op mutations & workloads | `500/500` clean (`500/500` dual-oracle), `200/200` dual-clock translations, `450/450` mutations, **`103,082.5 ev/s`** on 10k bursty stream | `experiments/m5_microstructure/m57_formal_and_mutations.py` |
| **M5.9** | Architecture & ADR | Isolated research module preserving zero-dep `src/rift/` core wheel + ADR-0007 | `docs/adr/0007-m5-microtrace-experimental-architecture.md` |
| **M5.10** | Pre-registered frozen confirmatory evaluation | **10 / 10 gates PASS** (`d2ee2aa`, `9M` namespace): `3,900/3,900` matched (Wilson 95% CI `[99.9016%, 100%]`), `0` FP/FN (upper bound `0.0984%`), `0` collisions, `0` escapes, identical cross-process SHA-256 `14ef4758...` in `0.877 s` | `docs/research/EVALUATION_PROTOCOL_M5.md` |
| **M5.11** | M4 HftBacktest forensic preservation & prior-art audit | 21-file SHA-256-verified private evidence package (`verified=True`) + upstream GitHub prior-art audit + private unsent maintainer disclosure draft | `docs/research/PRIVATE_HFTBACKTEST_DISCLOSURE_DRAFT.md` |

---

## 2. Answering the Central Research Question

> *Can independent, observable market and order evidence establish whether simulated executions violate necessary market microstructure, information availability, temporal causality, or execution constraints, without duplicating an entire matching engine or confusing legitimate modeling choices with defects?*

**Empirical Answer: Yes — strictly within an explicit, fail-closed observability boundary.**
- **What CAN be proven conclusively (`FAIL`) without duplicating a matching engine:**
  1. Observable look-ahead violations (`INV-CAUS-01`: strategy decision/feature depends on a message delivered locally *after* the decision, or a bar emitted before `bar_close_t`, or a causal cycle).
  2. Clock-skew-adjusted physical delivery/entry latency violations (`INV-CAUS-02/03`) and same-clock local round-trip violations (`response_rx - order_submit < min_entry + min_response`, verifiable even with unsynchronized clocks).
  3. Match-quote look-ahead (`INV-CAUS-04`), single-venue continuous atomic crossed/locked books (`INV-MKT-01`), tick/lot violations (`INV-MKT-02`), static/amended limit breaches (`INV-MKT-03`), order conservation/lifecycle violations (`INV-MKT-04`), `FOK`/`IOC`/`post_only` violations (`INV-MKT-05`), consumable shared-liquidity over-depletion (`INV-MKT-06`), L3 MBO FIFO queue jumps (`INV-QUE-01`), and L2 MBP lower-bound queue impossibilities (`INV-QUE-02` / Z3 `UNSAT`).
- **What CANNOT be proven externally (and MUST abstain as `INCONCLUSIVE` or `INCOMPARABLE`):**
  1. Unobserved strategy look-ahead when no `decision` / `feed_rx` provenance is logged (`decision_provenance == "absent"`).
  2. Counterfactual depth conservation under `immutable_replay` or possible hidden/iceberg liquidity.
  3. Exact queue position under L2 MBP data alone (only `[ahead_min, ahead_max]` feasibility is identifiable; Z3 `SAT_FEASIBLE` proves feasibility, never actual history).
  4. Cross-clock one-way latencies under `unsynchronized` clocks or overlapping timestamp uncertainty intervals (`t_unc`).

---

## 3. M5.10 Frozen Evaluation Breakdown (`d2ee2aa`, `9_000_000..9_600_299`)

Artifact bundle: `D:\Projetos\_artifacts\rift-bench\m5\m510-frozen-eval\m5_frozen_eval_bundle.json`

| Cohort | Partition | Matched / Total | Dual-Oracle Agreement | Expected Verdict | Gate |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `m5_clean_controls` (7 regimes) | `9_000_000..9_000_999` | `1,000 / 1,000` | `1,000 / 1,000` | `PASS` | `G1` PASS |
| `m5_ood_independent_clean` | `9_100_000..9_100_499` | `500 / 500` | — | `PASS` | `G2` PASS |
| `m5_temporal_causality_faults` (8 ops) | `9_200_000..9_200_799` | `800 / 800` (`0` skipped) | — | `FAIL` | `G3` PASS |
| `m5_book_exec_queue_faults` (8 ops) | `9_300_000..9_300_799` | `800 / 800` (`0` skipped) | — | `FAIL` | `G4` PASS |
| `m5_abstention_ambiguity` | `9_400_000..9_400_299` | `300 / 300` | — | `INCONCLUSIVE` | `G5` PASS |
| `m5_unsupported_semantics` | `9_500_000..9_500_199` | `200 / 200` | — | `INCOMPARABLE` | `G6` PASS |
| `m5_metamorphic_translations` | `9_600_000..9_600_299` | `300 / 300` | — | `PASS` | `G7` PASS |
| **Total** | `9_000_000..9_600_299` | **`3,900 / 3,900`** | — | `0` incorrect conclusive | **`10 / 10` PASS** |

- **Empirical Wilson 95% CIs:** Overall match rate `[99.9016%, 100.000%]`; incorrect conclusive rate `[0.0000%, 0.0984%]` (empirical upper bound on tested distributions — not a universal proof).
- **Cross-process determinism:** `run1` and `run2` produced identical `canonical_results_sha256 = 14ef47588a3a5ca535b02ace56d71044a22919d7b724df52abd8a595fefdf4a5`.

---

## 4. Limitations & Explicit Negative Results

1. **Uninstrumented black-box look-ahead remains unobservable:** Without explicit `decision` -> `feed_rx` provenance instrumentation, an external trace verifier cannot rule out hidden strategy code peeking at future files or memory.
2. **NautilusTrader `ts_event == ts_init` fill timestamping:** Because NautilusTrader's backtest engine wakes inflight commands on data ticks and stamps `OrderFilled.ts_event == ts_init`, one-way response latency separation (`fill.ts_event -> fill.ts_init`) is not independently observable in default backtest mode (`nt_ioc_partial_fill_clean` documented as a model contrast, not a defect).
3. **Production promotion deferred:** `MicroTrace v1-experimental` remains in `experiments/m5_microstructure/microtrace/` pending owner review, native L3 MBO collector trials, and a future decision on whether to version a `Capture v2` contract.
