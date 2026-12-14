# Research Log

## 2026-12-14 — M3 Adversarial Conformance Research Program (M3.0–M3.6)

Executed the full M3 adversarial conformance research program on `feat/RIFT-M3-adversarial-conformance` stacked on PR #32 (`6e7d917`). Built a formal invariant catalog and structurally isolated functional lot-pool reference oracle (`M3.1`), executed a 10,000-scenario stateful/metamorphic/35-operator mutation campaign and 22-mutant verifier software mutation suite (20/22 initial -> 22/22 after closing overfill and contract-clock gaps, `M3.2`), implemented dependency-aware trace and native DDmin minimization (`M3.3`), hardened differential provenance coherence (`INV-DIFF-06`) and executed live isolated experiments across Backtrader `1.9.78.123`, NautilusTrader `1.231.0`, and HftBacktest `2.4.4` (`M3.4`), and ran a pre-registered frozen confirmatory evaluation over held-out seeds `900_000..904_999` (`M3.5`: `3211/3211` tasks matched, `0` incorrect conclusive verdicts, `3200/3200` dual-oracle agreement, 89.25% mean minimization across 105 noisy traces, 16.6k–19.0k rec/s linear throughput). Live native findings extended HftBacktest `2.4.4` partial-fill local accounting loss to short-side partial cancels and non-coalesced multi-partial completions (with live native DDmin reducing 8 commands to 3), isolated a NautilusTrader `NETTING` `cache.positions()` vs `position_snapshots()` adapter pitfall and `PositionSnapshot.id` UUID4 non-determinism boundary, and confirmed 5/5 clean Backtrader controls. [Technical Report](research/TECHNICAL_REPORT_M3.md) · [Frozen Results](research/FROZEN_EVALUATION_RESULTS.md) · [Discrepancy Dossier](research/PRIVATE_DISCREPANCY_DOSSIER.md)

## 2026-11-20 — RIFT-M2-01 differential validation

Synthetic controls exercise equivalent traces, qualified economic and accounting divergences, and uncertainty when comparison declarations are missing or execution assumptions differ. The comparison retains each independent verifier verdict and stops at the first structural mismatch. A matching scenario supports a conclusion about the aligned observations. [Contract and reproduction](architecture/DIFFERENTIAL_V1.md)

## 2026-11-19 — M1 core hardening

Independent review reproduced temporal qualification and report boundary defects in PR #29. The packaged verifier now rejects fill times that precede submission or move backwards, and retains the earliest failing checkpoint when a later lifecycle violation ends replay. Accounting formulas and experiment sources remain intact. The synthetic quickstart uses a terminally reconciled control and a mutated earlier cash checkpoint to isolate the benefit of checking the complete captured trace. [Validation](ops/M1_VALIDATION.md) · [Evaluation brief](research/M1_EVALUATION.md)

## 2026-11-19 — Conformance foundation

The approved CE-03 pivot focuses the product on simulator accounting and order lifecycles. The reusable verifier reproduced the nine archived CE-02/03 engine verdicts and retained the known native discrepancy, qualified controls, synthetic mutations and capture gaps as distinct evidence. The capture boundary adds structural validation before the byte-identical CE-02 oracle. [Architecture and falsifiers](architecture/OVERVIEW.md) · [Contract](architecture/CAPTURE_V1.md)

## 2026-11-19 — CE-03 Independent Backend Challenge

Backtrader reconciled a full round trip and two partial fills followed by cancellation using the unchanged CE-02 oracle. Two isolated processes emitted identical traces. Quantity, price, commission, and a repeated fill ID triggered accounting or lifecycle failures. Missing fill coverage and a missing checkpoint were inconclusive. Compared with the native closed-trade summary, the common evaluator adds open-trade checkpoints and verdicts for inconsistent or insufficient evidence. The seven pinned RIFT-002 source triages sharpen the distinction between native verification, engine-independent statistical auditing, and portable event accounting. Recommend **PIVOT DE ESCOPO** to simulator accounting and lifecycle conformance. [Experiment and evidence](../experiments/ce03/README.md) · [Competitive matrix](research/COMPETITOR_MATRIX.md)

## 2026-11-19 — CE-01 Accounting Conservation

One independent evaluator reconciled fills, cash and fees in HftBacktest and NautilusTrader. HftBacktest's known split-fill case failed at both checkpoints. Four controls passed. A NautilusTrader balance mutation was detected using only that engine's trace. Matching equivalence was classified INCOMPARABLE because the triggers and model settings differ. The result supports refining the hypothesis around portable accounting checks before building a broader benchmark. [CE-01 specification, evidence and decision](../experiments/ce01/README.md)

## 2026-11-19 — NautilusTrader audit

Four local probes passed against `1.231.0` (`27a8e54`) in an isolated Python 3.12.13 environment. The native node ran two configs. Stable arrival-order ties, a custom observation delay, 5+15 fills with reconciled commissions and cash, and explicit `HALTED` risk denial all reproduced. The fill model also changed shared Python RNG state and custom strategy state survived engine reset. Two fresh processes produced identical captured traces. [Audit and evidence](competitive/nautilustrader-audit.md)

Native batch runs, intervention hooks, reporting, and risk enforcement substantially overlap with a generic benchmark. A common cross-engine protocol remains conditional on demonstrating additional, reproducible evidence over a thin NautilusTrader wrapper. The executed partial-fill fixtures compare the accounting invariant under matched fills, with distinct matching triggers. [Cross-engine comparison](competitive/nautilustrader-audit.md#cross-engine-comparison)

## 2026-11-19 — TickChaos audit

RIFT-002 examined TickChaos at `6288bbb391430c2886672709adc4b0bf96ad8524` (Cargo `0.1.0`). Rust `1.96.0` on WSL passed 119 upstream tests with one performance test ignored. Three in-memory audit probes passed. A seed-only replay claim failed for the rate limiter when arrival timing changed. On a fixed four-slot synthetic trace, a missing observation caused one quote outside the declared constraint. An external freshness guard paused at that slot and preserved the nominal decisions on the no-fault control. [Audit, fixture, and evidence levels](competitive/tickchaos-audit.md)

The result supports treating TickChaos as a candidate for transport perturbations and HftBacktest as a candidate for replay and execution. The comparative claim to test is whether a common protocol can tie observation faults to aligned decisions and known controls across engines. The first source triage prioritizes NautilusTrader, followed by ABIDES and QuantReplay. Preserve the existing HftBacktest #316 reproduction as an execution-accounting conformance candidate. [Triage](competitive/tickchaos-audit.md#initial-triage-for-the-next-deep-audit)

## 2026-11-19 — HftBacktest audit

RIFT-002 reviewed `py-v2.4.4` / `rust-v0.9.4` at `a244a14250b42d97fc305569c93c4117cd5e1dff` and used synthetic events to exercise observation and fill behavior. The engine accepted native feed delay and local-only dropped, reordered, and altered updates on fixed exchange inputs. The audit wrapper measured divergence on matched decision timestamps. The issue #316 probe confirmed missing local partial accounting on `2.3.0` and `2.4.4`. Full-fill controls passed, including their maker fees. The result applies to the tested L2 configuration and fixtures. [Audit and reproduction](competitive/hftbacktest-audit.md)

Keep HftBacktest as an execution adapter candidate. Evaluate the integrated experiment, control, and evidence workflow across additional competitors before making a gap claim. The hosted CI startup failure is tracked independently. [Infrastructure issue](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/22)

## 2026-11-19 — RIFT-Bench scope

The project pivot established a focus on how quantitative conclusions change under controlled observation, execution, and regime interventions. The first research gate calls for a verified competitor comparison and falsifiable hypotheses.

For each study, record the question, target metric, hypothesis status, code and data identifiers, protocol, run references, evidence, limitations, and resulting decision. Retain unsuccessful runs and negative results.


---

## M4 — Scientific Assurance & Native Engine Forensics (`feat/RIFT-M4-scientific-assurance`)

- **M4.0 (`df3cd78`):** Audited all M3 claims & historical `frozen-eval-m3/run_1/checkpoint.jsonl`. Measured 59 precondition-retried seeds, 15 escapes `>= 904_000`, 32 cross-cohort collisions, `0` dev-seed overlap. Recorded 10 prioritized findings (`M4-AUD-01..10`) in `docs/research/M4_0_SCIENTIFIC_INTEGRITY_AUDIT.md`.
- **M4.1 (`70aec9f`, `962b5ea`):** Upgraded `src/rift/campaign.py` to v2 cryptographic identity (`task_fingerprint`, source-byte `compute_code_identity()`, atomic writes, `record_sha256`, truncated JSONL recovery, `rift verify-artifacts`, exact 7-relation metamorphic snapshot checks, and `retry_stride >= count` disjointness).
- **M4.2 (`85df9f3`):** Built 3rd independent Epoch-Conservation oracle, bounded lifecycle BMC (`46` single + `121` interleaved states, `2,424` transitions), triple-oracle accounting BMC (`6,292` sequences + `1,296` metamorphic checks), and `6/6` unbounded single-step Z3 `QF_NRA` inductive proofs (`unsat`, `0` counterexamples).
- **M4.3 (`90595ab`):** Implemented structured `DIAG-*`/`INV-*` v2 5-mode signatures in `src/rift/minimizer.py`. Improved adversarial collision separation from `0/8` (`v1`) to `7/8` (`discrepancy`, `83.9%` reduction) and `8/8` (`causal_witness`, `78.4%` reduction).
- **M4.4 (`7f555da`):** Standalone zero-RIFT HftBacktest reproducer (`3/3` clean PASS, `8/8` defect FAIL), source-level causal analysis of `a244a14` uncovering 2 new native defects (`DISC-HFT-02` multi-level taker sweep / IOC partial loss; `DISC-HFT-03` rejected cancel/modify double-counting affecting default `NoPartialFillExchange` too), controlled Rust intervention (Intervention A naive patch caused 2 new double-count regressions `7/15`; Intervention B surgical patch achieved `15/15` + `22/22` upstream tests), and 8-version PyPI bisect (`2.0.0–2.4.4`).
- **M4.5 (`ba5060b`):** Executed `105` unique native scenarios (`210` runs, 2 fresh processes/engine, `100%` byte-identical captures) across Backtrader `1.9.78.123` (36), NautilusTrader `1.231.0` (36), and HftBacktest `2.4.4` (33) with 8-class defect triage (`14` confirmed native defects in HftBacktest; `0` unexpected discrepancies in BT/NT; negative feasibility triage for ABIDES & LEAN).
- **M4.6 (`577e992`):** Added `DEFAULT_MAX_RATIONAL_BITS = 12_000` fail-safe (`INCONCLUSIVE`, never wrong verdict) and profile-guided exact optimizations: `4.31×` faster and `6.89×` lower peak Python memory on dense checkpoints; `999,997` records verified in `58.43 s` (`17,114 rec/s`, `678.01 MiB` actual Windows RSS).
- **M4.7 (`727ba8f`):** Verified 20 primary publications with DOIs and authored related-work matrix & positioning (`docs/research/M4_7_LITERATURE_AND_POSITIONING.md`).
- **M4.8 (`50663e5`, `988fa3d`, `27b47fd`):** Pre-registered separate-process blind Gen-2 evaluation + 100k exploratory stress (`99,336/99,336` applicable in `62.44 s`). Gen-2 Rev 1 caught 1 within-cohort stride collision (`G8` failed; preserved unmodified), remediated in `campaign.py`; Gen-2 Rev 2 passed `10/10` gates (`6,450/6,450`, `0` collisions, `0` escapes, Wilson 95% CI `[99.9405%, 100%]`); `22/22` SW mutants killed.
- **M4.9:** Added zero-dependency static HTML reporter (`rift report --format html`), single-command `benchmark/reproduce_m4.py` (`--profile core/full`, `--verify`), ADR-0006, and `docs/research/TECHNICAL_REPORT_M4.md`.


---

## M5 — Market Microstructure, Temporal Causality & Execution Integrity (`feat/RIFT-M5-microstructure-integrity`, local-only)

- **M5.0 (`adad762`, `08ed461`):** Adversarially audited the M4 exploratory prototype (`prototype_microstructure_checker.py`, preserved unmodified), confirming `19/19` weaknesses (`5` false PASS, `6` unqualified PASS, `3` false FAIL, `4` silent coercions, `1` misattribution).
- **M5.1 (`a40c3ac`):** Verified 17 primary DOIs, regulatory standards (RTS 25, Reg NMS 610), protocol specs (ITCH 5.0, CME Globex, FIX 59/18), and simulator semantics; published per-invariant observability taxonomy.
- **M5.2–M5.5 (`712a82f`):** Implemented isolated `MicroTrace v1-experimental` (`experiments/m5_microstructure/microtrace/`) with 24 typed events, `exchange`/`local` clocks, `INV-CAUS-01..04`, `INV-MKT-01..06`, `INV-QUE-01` (L3 MBO FIFO), `INV-QUE-02` (L2 partial identification) + optional Z3 `QF_LRA` feasibility (`4/4` SAT/UNSAT) + `11/11` regression tests covering all `W01..W18`.
- **M5.6 (`3b23866`):** Ran 12 unique native scenarios (24 executions, 100% cross-process byte-identical) across isolated `HftBacktest 2.4.4` and `NautilusTrader 1.231.0`, validating `liquidity_consumption` replay contrast and documenting HftBacktest continuous-time vs NautilusTrader tick-driven inflight latency semantics.
- **M5.7–M5.8 (`4355125`):** Built structurally independent bounded reference checker + 18-op MicroTrace mutation registry + 7 synthetic regimes: `500/500` clean (`500/500` dual-oracle), `200/200` dual-clock translations, `450/450` mutations, `103,082.5 ev/s` on 10k bursty workload.
- **M5.11 (`a8ea453`):** Audited upstream `nkaz001/hftbacktest` prior art, assembled & SHA-256-verified 21-file private M4 forensic package (`D:\Projetos\_artifacts\rift-bench\forensics\m4-evidence-package`), and wrote private unsent maintainer disclosure draft.
- **M5.10 (`0a42dcc`, `d2ee2aa`):** Pre-registered and executed frozen M5 confirmatory evaluation (`9M` namespace): **10/10 gates PASS** (`3,900/3,900`, `0` FP/FN, `0` collisions, `0` escapes, Wilson 95% CI `[99.9016%, 100%]`, cross-process identical SHA-256 `14ef4758...` in `0.877 s`).
- **M5.9:** Documented isolated research architecture in ADR-0007 and consolidated `docs/research/TECHNICAL_REPORT_M5.md` while keeping production `src/rift/` and zero-dep wheel completely unchanged.


---

## M6 — Strategy Robustness & Alpha Integrity (`feat/RIFT-M6-alpha-integrity`, local-only)

- **M5 preserved:** Pushed `feat/RIFT-M5-microstructure-integrity` (`2f1a453`) and opened private Draft PR #35 targeting `feat/RIFT-M4-scientific-assurance`.
- **M6.0–M6.1 (`0090ea7`):** Recorded ADR-0008 and verified 10 primary quantitative-robustness DOIs with validity/misleading conditions (`docs/research/M6_1_ROBUSTNESS_LITERATURE_AND_STATISTICS.md`).
- **M6.2–M6.9 (`be02278`):** Built isolated CRN paired intervention engine, 7 frozen deterministic policies, exact attribution (`identity_error == 0.0`), reliability envelopes, dependent statistical suite (circular block bootstrap, DSR, Holm-Bonferroni, CSCV PBO), live native `HftBacktest 2.4.4` defect-impact study (`DISC-HFT-01` native `+$20` vs post-hoc `+$45` vs counterfactual `+$25` with risk-limit breach; `DISC-HFT-03` `+$19.75` / `-$30.25` bidirectional distortion on default `NoPartialFillExchange`), and `8/8` adversarial alpha integrity challenges (`ALPHA-CH-01..08`).
- **M6.10–M6.12 (`fc1c477` + HEAD):** Pre-registered and executed frozen evaluation (`11M` namespace): **`7/7` gates PASS** (`40/40` controls, significant `+$2.87` non-additive latency×fee interaction, `8/8` challenges, `0` collisions/escapes, byte-identical cross-process SHA-256 `443ede24...`), generated offline inline-SVG HTML researcher report (`m6_researcher_report.html`), and authored `docs/research/TECHNICAL_REPORT_M6.md`.
