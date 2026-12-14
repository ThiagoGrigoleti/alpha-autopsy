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

## M5 Final Handoff (M5.0–M5.11 COMPLETED — Local Branch Only)

- **Active branch:** `feat/RIFT-M5-microstructure-integrity` (**strictly local — NOT pushed pending owner authorization**)
- **Base commit:** `feat/RIFT-M4-scientific-assurance` (`751246c66d68d81aaf068f16663f3918de69e143`, Draft PR #34)
- **Production core impact:** Zero modifications to `src/rift/`, `pyproject.toml`, `uv.lock`, or historical `CE-01/02/03`/`M2-02`/`M3`/`M4` evidence.
- **All M5.0–M5.11 milestones completed:**
  - `M5.0`: `19/19` M4 prototype weaknesses confirmed (`docs/research/M5_0_PROTOTYPE_AUDIT.md`).
  - `M5.1`: 17 verified DOIs/specs + observability taxonomy (`docs/research/M5_1_MICROSTRUCTURE_LITERATURE_AND_TAXONOMY.md`).
  - `M5.2–M5.5`: `MicroTrace v1-experimental` verifier + Z3 `QF_LRA` L2 queue feasibility (`11/11` tests, `4/4` Z3).
  - `M5.6`: 12 native scenarios / 24 runs across `HftBacktest 2.4.4` and `NautilusTrader 1.231.0`, `100%` cross-process identical (`docs/research/M5_6_NATIVE_MICROSTRUCTURE_EXPERIMENTS.md`).
  - `M5.7–M5.8`: Bounded reference model (`500/500` dual-oracle), `200/200` dual-clock translations, `450/450` 18-op mutations, `103,082.5 ev/s` on 10k bursty stream.
  - `M5.9`: ADR-0007 (`docs/adr/0007-m5-microtrace-experimental-architecture.md`) & `docs/research/TECHNICAL_REPORT_M5.md`.
  - `M5.10`: Frozen confirmatory evaluation (`9M` namespace, commit `d2ee2aa`): **10/10 gates PASS**, `3,900/3,900`, `0` FP/FN, `0` collisions, `0` escapes, cross-process SHA-256 `14ef4758...`.
  - `M5.11`: 21-file SHA-256-verified private M4 HftBacktest forensic package (`D:\Projetos\_artifacts\rift-bench\forensics\m4-evidence-package`, `verified=True`) + unsent private disclosure draft (`docs/research/PRIVATE_HFTBACKTEST_DISCLOSURE_DRAFT.md`).

### Next Concrete Action (Requires Owner Authorization)

1. Review `feat/RIFT-M5-microstructure-integrity` locally (`docs/research/TECHNICAL_REPORT_M5.md`).
2. Upon owner authorization, push `feat/RIFT-M5-microstructure-integrity` to private `origin` and open a Draft PR targeting `feat/RIFT-M4-scientific-assurance`.
3. Upstream disclosure of `DISC-HFT-01/02/03` remains strictly blocked pending explicit owner authorization.



---

## M6 Final Handoff (M6.0–M6.12 COMPLETED — Local Branch Only)

- **Active branch:** `feat/RIFT-M6-alpha-integrity` (**strictly local — NOT pushed pending owner authorization**)
- **Base commit:** `feat/RIFT-M5-microstructure-integrity` (`2f1a453`, Draft PR #35: https://github.com/ThiagoGrigoleti/alpha-autopsy/pull/35)
- **Production core impact:** Zero modifications to `src/rift/`, `pyproject.toml`, `uv.lock`, or historical M1–M5 artifacts.
- **External artifacts (`D:\Projetos\_artifacts\rift-bench\m6\`):**
  - `m66-native-impact/` — Live `HftBacktest 2.4.4` `DISC-HFT-01` & `DISC-HFT-03` strategy-level impact study + SHA-256 manifest
  - `m610-frozen-eval/` — Pre-registered M6.10 frozen evaluation (`7/7` gates PASS, cross-process SHA-256 `443ede24...`) + M6.11 offline inline-SVG HTML report (`m6_researcher_report.html`)
- **Next Concrete Action (Requires Owner Authorization):** Review `docs/research/TECHNICAL_REPORT_M6.md` and authorize pushing `feat/RIFT-M6-alpha-integrity` to private `origin` / opening Draft PR #36 targeting `feat/RIFT-M5-microstructure-integrity`.
