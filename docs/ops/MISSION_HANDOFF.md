# RIFT-Bench Mission Handoff

## Active State

- **Current milestone:** M3.0 through M3.6 **COMPLETED** (all milestones validated locally)
- **Active branch:** `feat/RIFT-M3-adversarial-conformance` (local commits only; not pushed pending owner confirmation)
- **Base branch and commit:** `origin/feat/RIFT-M2-02-controlled-cross-engine` (`6e7d9178b6c5745623883e0ffba73f7c06577289`, PR #32)
- **Local workspace path:** `D:\Projetos\alpha` (reused existing clean canonical clone of `https://github.com/ThiagoGrigoleti/alpha-autopsy.git`)
- **External artifacts path:** `D:\Projetos\_artifacts\rift-bench`

## Completed Milestones (M3.0–M3.6)

1. **M3.0 — Baseline Recovery (`1c9e194`):** Verified clean ancestry `main (514e596)` -> PR #30 (`9d58594`) -> PR #31 (`629693b`) -> PR #32 (`6e7d917`), created `feat/RIFT-M3-adversarial-conformance`, recorded baseline manifest (`D:\Projetos\_artifacts\rift-bench\baseline\baseline-manifest.json`).
2. **M3.1 — Oracle Audit & Reference Specification (`ec56d8f`):** Formalized `linear_average_cost`, `INV-ACC-07`, 9-state order FSM, stable invariant IDs, and 8 audit findings (`AUD-01..08`) in `docs/architecture/INVARIANT_CATALOG.md`; built structurally isolated functional lot-pool reference oracle (`tests/reference/reference_oracle.py`, zero `rift`/`experiments` imports verified via AST) and 94 analytical/FSM/tolerance/historical cross-check tests.
3. **M3.2 — Stateful Fuzzing & Mutation Laboratory (`03c3959`):** Implemented stdlib-only scenario generator (`src/rift/scenarios.py`) with disjoint dev (`10_000+`) and frozen (`900_000+`) seed namespaces, 35-operator trace fault-injection registry (`src/rift/mutations.py`, `docs/research/FAULT_INJECTION_REGISTRY.md`), Hypothesis dual-oracle stateful & 7-relation metamorphic tests, 10,000-scenario development campaign (`10,000/10,000`, 0 failures, `722.7 scen/s`), and isolated 22-mutant verifier software mutation suite (`20/22 -> 22/22` killed after closing `SWM-04` overfill and `SWM-18` contract-clock test gaps).
4. **M3.3 — Counterexample Minimization (`435b1e7`):** Implemented observation-faithful Capture v1 DDmin (`src/rift/minimizer.py`, `rift minimize`) preserving qualification and exact `FAIL` signatures, plus executable native-command DDmin (`minimize_native_commands`); built 6-entry verified corpus (`docs/research/COUNTEREXAMPLE_CORPUS.md`, 93.8%–97.2% reduction on noisy fixtures).
5. **M3.4 — Native Adapters, Differential Hardening & Discrepancy Discovery (`50f7127`):** Added versioned engine capability manifest and subprocess runner (`src/rift/adapters/`, `docs/architecture/ENGINE_CAPABILITY_MATRIX.md`), hardened `rift compare` provenance coherence (`INV-DIFF-06`) and optional manifest hash binding, recorded `docs/adr/0005-adversarial-conformance-and-campaign-architecture.md`, and executed live isolated experiments across Backtrader `1.9.78.123` (5/5 PASS), NautilusTrader `1.231.0` (5/5 CASH PASS + 2/2 MARGIN 0 findings; documented `NETTING` `cache.positions()` vs `position_snapshots()` pitfall and `PositionSnapshot.id` UUID4 non-determinism), and HftBacktest `2.4.4` (confirmed short-side partial-cancel and non-coalesced multi-partial-then-full-fill accounting loss plus 8->3 live native DDmin) in `docs/research/PRIVATE_DISCREPANCY_DOSSIER.md`.
6. **M3.5 — Campaign Runner & Frozen Confirmatory Evaluation (`c4e1c7a`, `ad35a95`):** Implemented stdlib-only local campaign runner (`src/rift/campaign.py`, `rift campaign`, `rift report`) with resume checkpoints and SHA-256 artifact deduplication; pre-registered `docs/research/EVALUATION_PROTOCOL.md` & `benchmark/frozen_eval_m3.json` before executing held-out seeds `900_000..904_999`. All 8 gates passed (`3,211/3,211` tasks matched, `0` incorrect conclusive verdicts, `3,200/3,200` dual-oracle agreement, `105/105` held-out minimizations with 89.25% mean reduction, cross-process identical canonical SHA-256 `4ce2d904...`, linear scaling 16.6k–19.0k rec/s up to 50k records at 20.7 MiB peak memory).
7. **M3.6 — Engineering Hardening, Wheel Validation & Private Technical Report (HEAD):** Added JSON Draft 2020-12 schemas (`docs/architecture/schemas/`), hardening tests (`tests/unit/test_engineering_hardening.py`), updated quickstart (`examples/README.md`) and project state docs, verified clean offline `--no-deps` wheel installs outside the checkout on Python 3.12.13 and 3.13.5 (`Requires-Dist: []`, zero runtime dependencies), confirmed zero changes to historical CE-01/02/03/M2-02 evidence and 0 secret scan hits, and wrote `docs/research/TECHNICAL_REPORT_M3.md`.

## Final Validation Summary (Local CI-Equivalent)

- `uv lock --check`: **PASS**
- `uv run --locked ruff check .` / `ruff format --check .`: **PASS** (`105 files already formatted`)
- **Python 3.12.13** (`tests` + `ce01` + `ce02` + `ce03` live Backtrader + `m2_02`): **291 passed, 0 skipped, 13 subtests passed**
- **Python 3.13.5** (`tests` + `m2_02`): **259 passed, 0 skipped, 13 subtests passed**
- **Built wheel (`rift_bench-0.1.0a1-py3-none-any.whl`):** SHA-256 `1c67d4f20fcf2fde590c9932b63828c93745fef44e745c506c62bcd8157dfa6d` (`Requires-Dist: []`, 23 entries)
- **Built sdist (`rift_bench-0.1.0a1.tar.gz`):** SHA-256 `dedc6482ead361b7465bedafceb478b2c5a803c7a29752bc3f9149c5e8575b1f`
- **Clean offline wheel install outside checkout (Python 3.12 & 3.13):** `verify_clean=0`, `verify_fault=1`, `minimize=0`, `min_verify=1`, `report=0`
- **Secret scan:** `0` hits

## Executed Experiments and Evidence Locations

- Baseline: `D:\Projetos\_artifacts\rift-bench\baseline\`
- 10k Dev Campaign & 22 Software Mutants: `D:\Projetos\_artifacts\rift-bench\campaigns\m32-10k-dev\`, `m32-sw-mutants-v2\`
- Frozen Confirmatory Evaluation: `D:\Projetos\_artifacts\rift-bench\campaigns\frozen-eval-m3\`
- Counterexample Corpus: `D:\Projetos\_artifacts\rift-bench\counterexamples\m33-corpus\`
- Live Native 3-Engine Runs & M2-02 Repro: `D:\Projetos\_artifacts\rift-bench\native-runs\m34-native-campaign-final\`, `m2-02-repro\`
- Isolated Engine Venvs: `D:\Projetos\_artifacts\rift-bench\envs\{backtrader,nautilus,hftbacktest}\`
- Final Builds & Clean Install Checks: `D:\Projetos\_artifacts\rift-bench\builds\m3-final\`, `clean-install-3.12\`, `clean-install-3.13\`

## Remaining Blockers & Owner Decisions Required

- **Issue #22 (Hosted CI):** GitHub Actions remains blocked by an account billing lock.
- **Issue #4 (License & Distribution):** Public release remains blocked pending owner license decision and notices.
- **Private Remote Backup / Draft PR:** Branch `feat/RIFT-M3-adversarial-conformance` is ready locally; push to private `origin` and open a draft PR targeting `feat/RIFT-M2-02-controlled-cross-engine` only after owner authorization.
- **External Disclosure:** `docs/research/PRIVATE_DISCREPANCY_DOSSIER.md` and `docs/research/TECHNICAL_REPORT_M3.md` remain strictly private pending owner authorization.

## Next Concrete Task (Post-Owner Review)

1. Upon owner authorization, push `feat/RIFT-M3-adversarial-conformance` to private `origin` (`git push -u origin feat/RIFT-M3-adversarial-conformance`) and open a draft PR stacked on `feat/RIFT-M2-02-controlled-cross-engine`.
2. Resolve issues #22 (hosted CI billing) and #4 (project license), then review stacked PRs #30–#32 and M3 in order.
