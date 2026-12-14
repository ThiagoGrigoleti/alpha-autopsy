# RIFT-Bench Mission Handoff

## Active State

- **Current milestone:** M3.5 completed; executing M3.6 (Engineering hardening, wheel validation, and private technical research report)
- **Active branch:** `feat/RIFT-M3-adversarial-conformance`
- **Base branch and commit:** `origin/feat/RIFT-M2-02-controlled-cross-engine` (`6e7d9178b6c5745623883e0ffba73f7c06577289`, PR #32)
- **Last validated commit:** M3.5 frozen evaluation passed all 8 gates (`c4e1c7a`, 3,211/3,211 frozen tasks, 0 incorrect conclusive verdicts, 3,200/3,200 dual-oracle agreement)
- **Local workspace path:** `D:\Projetos\alpha` (reused existing clean canonical clone of `https://github.com/ThiagoGrigoleti/alpha-autopsy.git` instead of creating a duplicate clone)
- **External artifacts path:** `D:\Projetos\_artifacts\rift-bench`

## Completed Work

### M3.0 — Repository Recovery and Verified Baseline

1. Verified existing clone remote, clean Git status, single worktree, and strict linear ancestry across the PR stack:
   - `main`: `514e5968736c674eb27c5110b01a7d9a9994ab9d` (PR #29 merged)
   - PR #30 (`feat/M1-alpha-readiness`): `9d585949f8effad8810cf11dbe7057cde9ba8ae3` (open)
   - PR #31 (`feat/RIFT-M2-01-differential-validation-v31`): `629693b7669c95a5a0dea850926e0e6d55d67785` (open)
   - PR #32 (`feat/RIFT-M2-02-controlled-cross-engine`): `6e7d9178b6c5745623883e0ffba73f7c06577289` (open)
2. Created integration branch `feat/RIFT-M3-adversarial-conformance` from `origin/feat/RIFT-M2-02-controlled-cross-engine` without modifying `main` or merging open PRs.
3. Created external artifact directories under `D:\Projetos\_artifacts\rift-bench\`.
4. Executed local baseline verification on Windows 11 (AMD Ryzen 5 5600, 15.89 GB RAM, `uv 0.11.28`, CPython `3.12.13` and `3.13.5`):
   - `uv lock --check`: exit 0
   - `uv run --locked ruff check .`: exit 0
   - `uv run --locked ruff format --check .`: exit 0
   - `uv run --locked rift --version`: `rift 0.1.0a1` (exit 0)
   - Python 3.12 suite (`tests` + `ce01` + `ce02` + `ce03` + `m2_02`): **107 passed, 2 skipped** (live Backtrader tests require `RIFT_CE03_BACKEND_PYTHON`), **13 subtests passed**
   - Python 3.13 suite (`tests` + `m2_02`): **77 passed, 0 skipped, 13 subtests passed**
   - CLI smoke on `experiments/ce03/evidence/backtrader.json` (`round_trip`): `PASS` (exit 0)
   - CLI smoke on `examples/round_trip.json`: `FAIL` (`clean=PASS`, `cash_mismatch=FAIL`, exit 1)
   - `uv build --out-dir D:\Projetos\_artifacts\rift-bench\baseline\dist`: built wheel (`96c9e4393bfe58461814f9c556b406af8ee5eb963156afb04c96c3193236c58d`) and sdist (`a07d01df7db1dc6a285e24604c45dad3cbcf0ab1ede7657089bad4c21fc5639e`)
5. Recorded machine-readable baseline manifest at `D:\Projetos\_artifacts\rift-bench\baseline\baseline-manifest.json`.

## Pending Work (Prioritized Execution Plan)

- **M3.1:** Deep adversarial oracle audit, formal invariant catalog (`docs/architecture/INVARIANT_CATALOG.md`), structurally distinct independent reference oracle (`tests/reference/reference_oracle.py`), and hand-derived analytical controls.
- **M3.2:** Deterministic scenario generator, Hypothesis stateful & metamorphic property campaigns (10,000-scenario campaign), reusable trace mutation framework + registry (`docs/research/FAULT_INJECTION_REGISTRY.md`), and verifier software mutation testing.
- **M3.3:** Dependency-aware counterexample minimizer (`src/rift/minimizer.py`, `rift minimize`) preserving failure signatures for both captured traces and native executable scenarios, plus counterexample corpus.
- **M3.4:** Engine capability manifest & isolated adapter framework (`src/rift/adapters/`), differential conformance audit & provenance hardening, expanded Backtrader/NautilusTrader/HftBacktest native scenarios, and private native discrepancy discovery dossier (`docs/research/PRIVATE_DISCREPANCY_DOSSIER.md`).
- **M3.5:** Local reproducible campaign runner (`src/rift/campaign.py`, `rift campaign`, `rift report`), pre-registered evaluation protocol (`docs/research/EVALUATION_PROTOCOL.md`), and frozen confirmatory evaluation campaign.
- **M3.6:** Engineering hardening (JSON schemas, diagnostic IDs, resource-exhaustion stress tests, performance/memory profiling, clean offline wheel verification on Python 3.12 & 3.13, reproducible quickstart) and private technical research report (`docs/research/TECHNICAL_REPORT_M3.md`).

## Exact Validation Commands

```powershell
uv lock --check
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked --python 3.12 python -m pytest tests experiments/ce01/test_evaluate.py experiments/ce02/test_oracle.py experiments/ce03/test_ce03.py experiments/m2_02/test_experiment.py --basetemp D:\Projetos\_artifacts\rift-bench\baseline\pytest-py312 -q
uv run --isolated --locked --python 3.13 python -m pytest tests experiments/m2_02/test_experiment.py --basetemp D:\Projetos\_artifacts\rift-bench\baseline\pytest-py313 -q
```

## Executed Experiments and Evidence Locations

- Baseline manifest and build archives: `D:\Projetos\_artifacts\rift-bench\baseline\`
- Preserved historical evidence: `experiments/ce01/evidence/`, `experiments/ce02/evidence/`, `experiments/ce03/evidence/`

## Known Defects and Blockers

- **Issue #22 (Hosted CI):** GitHub Actions rejects job creation due to account billing restriction. Local CI-equivalent verification is executed and distinguished explicitly from hosted CI.
- **Issue #4 (Licensing & distribution):** Repository has no approved license file; public distribution remains blocked.
- **Windows pytest temp permissions:** Default `C:\Users\thiag\AppData\Local\Temp\pytest-of-thiag` raises `WinError 5` on `os.scandir`. Always pass explicit `--basetemp` under `D:\Projetos\_artifacts\rift-bench\`.
- **Historical CE-02 oracle hash binding:** `experiments/ce03/evidence/manifest.json` hashes `experiments/ce02/oracle.py`; that historical artifact must remain unmodified.

## Next Concrete Task

Execute **M3.1**: audit `src/rift/conformance/_oracle.py`, `contracts.py`, `__init__.py`, `_comparison_scope.py`, and `comparison.py`; write `docs/architecture/INVARIANT_CATALOG.md`; build `tests/reference/reference_oracle.py` using a structurally distinct functional lot-inventory + explicit FSM table approach; anchor both oracles against hand-derived analytical controls; and fix any justified defects with regression tests.
