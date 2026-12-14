# RIFT-Bench Mission Handoff

## Active State

- **Current milestone:** M4.0 through M4.9 **COMPLETED** (all milestones implemented, experimentally validated, and documented)
- **Active branch:** `feat/RIFT-M4-scientific-assurance`
- **Base branch and commit:** `feat/RIFT-M3-adversarial-conformance` (`f0cbc8daf70f88086b00c28d0186855e7587e1cf`, PR #33)
- **Local workspace path:** `D:\Projetos\alpha` (canonical private repo `https://github.com/ThiagoGrigoleti/alpha-autopsy.git`)
- **External artifacts path:** `D:\Projetos\_artifacts\rift-bench` (strictly outside canonical repo; includes upstream HftBacktest forensic source & private candidate patch)

## Completed Milestones (M4.0 – M4.9)

1. **M4.0 — Scientific Integrity Audit (`df3cd78`):** Audited M3 baseline claims and historical `frozen-eval-m3` checkpoint; recorded 10 prioritized findings (`M4-AUD-01..10`) and issued formal qualification on M3 frozen evaluation without altering historical artifacts (`docs/research/M4_0_SCIENTIFIC_INTEGRITY_AUDIT.md`).
2. **M4.1 — Campaign Integrity & Crash-Consistent Execution (`70aec9f`, `962b5ea`, `988fa3d`):** Upgraded `src/rift/campaign.py` to v2 checkpoints with source-byte `compute_code_identity()`, semantic `task_fingerprint`, atomic writes, per-record `record_sha256`, truncated JSONL recovery, `rift verify-artifacts`, exact 7-relation metamorphic verification, bounded worker scheduling, enforced `task_timeout_sec`, and `retry_stride >= count` disjointness (`docs/architecture/CAMPAIGN_INTEGRITY.md`).
3. **M4.2 — Formal Verification & Bounded Model Checking (`85df9f3`):** Added 3rd independent Epoch-Conservation oracle (`experiments/m4_formal/epoch_conservation_oracle.py`), explicit-state lifecycle BMC (`46` single + `121` interleaved states, `2,424` transitions), triple-oracle accounting BMC (`6,292` sequences + `1,296` metamorphic checks), and `6/6` unbounded single-step Z3 `QF_NRA` inductive proofs (`unsat`, `0` counterexamples; `docs/research/M4_2_FORMAL_VERIFICATION.md`).
4. **M4.3 — Counterexample Fidelity & Structured Diagnostics (`90595ab`):** Implemented v2 structured `DIAG-*`/`INV-*` diagnostics and 5 preservation modes in `src/rift/minimizer.py` (`rift minimize --mode`), improving adversarial pair separation from `0/8` (`v1`) to `7/8` (`discrepancy`, `83.9%` mean reduction) and `8/8` (`causal_witness`, `78.4%` mean reduction; `docs/research/M4_3_COUNTEREXAMPLE_FIDELITY.md`).
5. **M4.4 — HftBacktest Native Forensic Investigation (`7f555da`):** Built zero-RIFT standalone reproducer (`3/3` clean PASS, `8/8` defect FAIL), traced `a244a14` Rust sources to uncover **3 native defects** (`DISC-HFT-01` issue #316, `DISC-HFT-02` multi-level taker sweep/IOC partial loss, `DISC-HFT-03` rejected cancel/modify double-counting on both `PartialFillExchange` and default `NoPartialFillExchange`), ran controlled Rust patch interventions (`3/15 -> 7/15 [naive, 2 regressions] -> 15/15 [surgical]` + `22/22` upstream tests), and completed an 8-release PyPI bisect (`2.0.0–2.4.4`; `docs/research/M4_4_HFTBACKTEST_FORENSIC_DOSSIER.md`).
6. **M4.5 — Expanded Native Adversarial Campaign (`ba5060b`):** Executed `105` unique declarative scenarios / `210` runs across Backtrader `1.9.78.123` (36), NautilusTrader `1.231.0` (36), and HftBacktest `2.4.4` (33), `100%` cross-process byte-identical, triaged with an 8-class taxonomy (`14` confirmed native defects in HftBacktest, `0` unexpected discrepancies in BT/NT; negative 4th-engine triage for ABIDES & LEAN; `docs/research/M4_5_NATIVE_ADVERSARIAL_CAMPAIGN.md`).
7. **M4.6 — Numerical Robustness & Performance Engineering (`577e992`):** Enforced `DEFAULT_MAX_RATIONAL_BITS = 12_000` fail-safe (`INCONCLUSIVE`, never wrong verdict), accelerated dense checkpoints `4.31×` with `6.89×` less peak Python memory, and verified `999,997` records in `58.43 s` (`17,114 rec/s`, `678.01 MiB` actual Windows RSS; `docs/research/M4_6_NUMERICAL_ROBUSTNESS_AND_PERFORMANCE.md`).
8. **M4.7 — Literature Positioning (`727ba8f`):** Verified 20 primary publications with DOIs and authored related-work matrix & contribution statement (`docs/research/M4_7_LITERATURE_AND_POSITIONING.md`).
9. **M4.8 — Second-Generation Frozen Evaluation (`50663e5`, `988fa3d`, `27b47fd`):** Executed 100k exploratory stress (`99,336/99,336` applicable in `62.44 s`), preserved Rev 1 (`G8` caught 1 stride collision -> fixed at root cause), validated Rev 2 (`10/10` gates PASS, `6,450/6,450`, `0` collisions, `0` escapes, Wilson 95% CI `[99.9405%, 100%]`), and verified `22/22` SW mutant kills (`docs/research/FROZEN_EVALUATION_RESULTS_M4_GEN2.md`).
10. **M4.9 — Practitioner Reproducibility & Technical Report:** Added zero-dependency offline HTML reporter (`rift report --format html`), single-command `benchmark/reproduce_m4.py` (`--profile core/full`, `--verify`), ADR-0006, and `docs/research/TECHNICAL_REPORT_M4.md`.

## External Evidence Locations (`D:\Projetos\_artifacts\rift-bench\`)

- `m4-audit/` — M4.0 scientific integrity audit JSON
- `formal/m42-run/` — M4.2 BMC + Z3 SMT JSON results
- `counterexamples/m43-fidelity/` — M4.3 adversarial signature fidelity benchmark
- `forensics/` — M4.4 external HftBacktest `a244a14` checkout (MIT), Phase A/C/D evidence, private `candidate_fix.patch`
- `native-runs/m45-campaign/` — M4.5 105-scenario / 210-run raw native + normalized captures
- `profiling/m46-{before,after}/` — M4.6 stress profiles up to 999,997 records
- `campaigns/{m48-exploratory-100k,frozen-eval-m4-gen2,frozen-eval-m4-gen2-rev2,m48-sw-mutants}/` — M4.8 evaluation bundles
- `m4-repro-bundle/` — M4.9 single-command reproducibility bundle + static HTML reports + verified SHA-256 manifest
- `builds/m4-final/` — Final wheel & sdist + clean Python 3.12 & 3.13 offline install checks

## Remaining Blockers & Owner Decisions

- **Issue #22 (Hosted CI):** GitHub Actions remains blocked by the repository billing lock (local CI-equivalent checks executed across Python 3.12 & 3.13).
- **Issue #4 (License & Distribution):** Public release remains gated on an owner license decision and third-party notices.
- **External Disclosure:** All M4 forensic dossiers (`DISC-HFT-01/02/03`), private candidate patches, and technical reports remain strictly private pending owner authorization.
- **PR Stack Review:** Review PRs #30, #31, #32, #33, and the M4 Draft PR sequentially without force-pushing or merging into `main` until authorized.


---

## M5 Checkpoint (Pause / Resume Point — 2026-12-14)

- **Active branch:** `feat/RIFT-M5-microstructure-integrity` (local commits only — do **not** push or open PR without explicit authorization)
- **Base commit:** `feat/RIFT-M4-scientific-assurance` (`751246c66d68d81aaf068f16663f3918de69e143`, Draft PR #34)
- **Baseline revalidation:** `286 passed, 13 subtests passed` (Python 3.12), M4 repro bundle `valid: true`, PRs #30–#34 untouched.

### Completed So Far in M5

1. **M5.0 — Adversarial Prototype Audit (`adad762`, `08ed461`):**
   - Preserved `experiments/m5_microstructure/prototype_microstructure_checker.py` unmodified.
   - Created `experiments/m5_microstructure/m50_prototype_audit.py` and `docs/research/M5_0_PROTOTYPE_AUDIT.md`.
   - Confirmed **19 / 19** hand-derived weaknesses (`5` false PASS, `6` unqualified PASS, `3` false FAIL, `4` silent coercions, `1` misattribution).
   - Evidence saved to `D:\Projetos\_artifacts\rift-bench\m5\m50-audit\m50_prototype_audit.json`.
2. **M5.1 — Primary Literature & Simulator Specs (DOIs Verified):**
   - Verified primary DOIs and specifications ready for `docs/research/M5_1_MICROSTRUCTURE_LITERATURE_AND_TAXONOMY.md`:
     - Huang, Lehalle & Rosenbaum, *JASA* 2015 (`10.1080/01621459.2014.982278`)
     - Cont, Stoikov & Talreja, *Operations Research* 2010 (`10.1287/opre.1090.0780`)
     - Cont, Kukanov & Stoikov, *Journal of Financial Econometrics* 2014 (`10.1093/jjfinec/nbt003`)
     - Budish, Cramton & Shim, *QJE* 2015 (`10.1093/qje/qjv027`)
     - Hasbrouck & Saar, *Journal of Financial Markets* 2013 (`10.1016/j.finmar.2013.05.003`)
     - Lamport, *CACM* 1978 (`10.1145/359545.359563`)
     - Manski, *Partial Identification of Probability Distributions*, Springer 2003 (`10.1007/b97478`)
     - MiFID II RTS 25 — Commission Delegated Regulation `(EU) 2017/574` (100 µs UTC / 1 µs granularity)
     - SEC Regulation NMS Rule 610 (Release No. `34-51808`, locked/crossed markets)
     - Nasdaq TotalView-ITCH 5.0 (`A/F/E/C/X/D/U`), CME Globex FIFO / Pro-Rata / TOP matching & priority-loss rules, FIX Tag 59 (`GTC/IOC/FOK`) & Tag 18 (`6=Participate don't initiate`)
     - HftBacktest (`exch_ts`/`local_ts`, `ConstantLatency`/`IntpOrderLatency`, `PowerProbQueueModel`/`L3FIFOQueueModel`) and NautilusTrader (`ts_event`/`ts_init`, `LatencyModel`/`FillModel`, `liquidity_consumption`, `L2_MBP`/`L3_MBO`)
     - Free data license audit: LOBSTER (academic waiver, non-commercial, no redistribution), Tardis.dev (1st-of-month free CSV samples), Binance Vision (`CC BY-NC-SA 4.0`, non-commercial only)
3. **M5.2 — MicroTrace v1-experimental Contract (In Progress):**
   - Implemented strict contract parser in `experiments/m5_microstructure/microtrace/contract.py` (`SCHEMA_ID = "rift.microtrace/1-experimental"`, 24 typed events across explicit `exchange`/`local` clock domains, strict int timestamps/sequences, exact `Fraction` parsing, explicit semantics flags, dangling-reference tracking).

### Resume Plan (Next Steps)

1. **M5.1 doc:** Write `docs/research/M5_1_MICROSTRUCTURE_LITERATURE_AND_TAXONOMY.md` (literature matrix + per-invariant observability taxonomy).
2. **M5.2–M5.5 implementation:** Implement `experiments/m5_microstructure/microtrace/verifier.py` (causal DAG, information availability / look-ahead checks, capability-qualified book/execution invariants, MBO exact queue & L2 partial-identification bounds + optional Z3 feasibility check) + `tests/unit/test_microtrace.py` regressing all 19 M5.0 weaknesses (`W01..W18`).
3. **M5.6:** Run controlled native experiments on isolated `HftBacktest 2.4.4` and `NautilusTrader 1.231.0` environments (feed/order latency, sweeps, IOC/FOK, queue models, cancel races, replay vs `liquidity_consumption`).
4. **M5.7–M5.8:** Bounded independent reference model, microstructure mutation registry, and realistic deterministic synthetic workloads.
5. **M5.9–M5.11:** End-to-end architecture + ADR-0007, frozen M5 evaluation protocol & execution, private M4 HftBacktest forensic evidence package (`D:\Projetos\_artifacts\rift-bench\forensics\m4-evidence-package\`) + private maintainer disclosure draft (not sent), M5 technical report, and full Python 3.12/3.13 validation (keeping branch local until push authorization).
