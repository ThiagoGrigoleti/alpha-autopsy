# RIFT-Bench: Adversarial Accounting and Order-Lifecycle Conformance Verification for Quantitative Trading Simulators

> **PRIVATE TECHNICAL RESEARCH REPORT — M3 ADVERSARIAL CONFORMANCE PROGRAM**
> Repository: `ThiagoGrigoleti/alpha-autopsy` (private) · Branch: `feat/RIFT-M3-adversarial-conformance`
> Date: 2026-12-14 · Do not distribute publicly without explicit owner authorization (see issues #4 and #22).

---

## 1. Abstract

Quantitative trading simulators frequently exhibit subtle accounting and order-lifecycle inconsistencies—such as omitted partial-fill state updates, position-cycle aggregation pitfalls, or unannounced capture gaps—that silently corrupt strategy evaluation. RIFT-Bench is an offline, zero-dependency conformance verifier that independently replays normalized Capture v1 execution streams using exact rational arithmetic (`linear_average_cost`), reconciles native simulator checkpoints, qualifies temporal and observational completeness, and separates confirmed contradictions (`FAIL`) from capture limitations (`INCONCLUSIVE`) and unsupported conventions (`INCOMPARABLE`).

In the M3 adversarial conformance research program, we subjected RIFT-Bench and three pinned simulators (HftBacktest `2.4.4`, NautilusTrader `1.231.0`, Backtrader `1.9.78.123`) to systematic independent scrutiny: (1) formalizing all accounting invariants, conservation laws, and the 9-state order FSM alongside a structurally isolated functional lot-pool reference oracle; (2) building a deterministic scenario generator, a 35-operator trace fault-injection laboratory, 7 metamorphic property relations, and a 22-mutant verifier software mutation suite; (3) implementing dependency-aware counterexample minimization for both captured traces and live executable simulator commands; (4) hardening differential provenance coherence (`rift compare`) and establishing versioned engine capability manifests; and (5) executing a pre-registered frozen confirmatory evaluation over strictly held-out seeds (`900_000..904_999`).

Across 10,000 exploratory development scenarios and 3,211 frozen confirmatory tasks, RIFT-Bench achieved 100.0% clean-control acceptance (`1000/1000`), 100.0% detection of observable injected faults (`1050/1050`), 100.0% correct abstention/incomparability (`700/700`), 0 incorrect conclusive verdicts (`0/3211`), 100.0% dual-oracle agreement (`3200/3200`), 22/22 killed software implementation mutants (after closing two test gaps discovered at 20/22), 89.25% mean counterexample reduction across 105 held-out noisy failures, and linear verification throughput of 16.6k–19.0k records/s (20.7 MiB peak memory at 50,000 records). Live native experiments extended the verified scope of HftBacktest `2.4.4` partial-fill accounting loss to short-side partial cancellations and non-coalesced multi-partial completions (with live native DDmin reducing an 8-command scenario to 3 minimal commands), identified a `NETTING` `cache.positions()` vs `position_snapshots()` adapter pitfall and a `PositionSnapshot.id` UUID4 non-determinism boundary in NautilusTrader `1.231.0`, and recorded clean negative defect results across 5 adversarial Backtrader `1.9.78.123` scenarios.

---

## 2. Research Question

Can an offline, engine-independent, exact-arithmetic conformance verifier—augmented with an isolated reference specification, systematic trace and implementation mutation testing, dependency-aware counterexample minimization, and provenance-hardened differential comparison—reliably distinguish (a) genuine native simulator accounting/lifecycle contradictions, (b) synthetic injected faults, (c) execution/fee model contrasts, (d) insufficient or coalesced capture evidence, and (e) unsupported financial conventions, with zero incorrect conclusive verdicts on frozen held-out controls?

---

## 3. Related Work (Grounded in Verified Repository Audits)

Prior Phase 0 and CE-03 technical audits (`docs/research/COMPETITOR_MATRIX.md`) examined ten pinned quantitative simulation and evaluation repositories plus Backtrader:

- **Executed technical audits (E3):**
  - *HftBacktest `2.4.4` / Rust `0.9.4`* (`a244a14`, MIT): provides high-performance L2/L3 replay, queue models, feed/order latency models, and single-run statistics, but lacked an external accounting conformance verifier and exhibited upstream issue #316 partial-fill local accounting omission (`docs/competitive/hftbacktest-audit.md`).
  - *NautilusTrader `1.231.0`* (`27a8e54`, LGPL-3.0-or-later): provides typed event callbacks, batch nodes, fill/fee/latency models, and risk engines; local probes verified partial fills, risk halts, process-global RNG mutation by `FillModel`, and strategy state persistence across `reset()` (`docs/competitive/nautilustrader-audit.md`).
  - *TickChaos `0.1.0`* (`6288bbb`, MIT): provides declarative transport-layer perturbations (UDP loss, duplication, reordering, delay), not portfolio accounting or order-lifecycle reconciliation (`docs/competitive/tickchaos-audit.md`).
  - *Backtrader `1.9.78.123`* (GPL-3.0-or-later): bar-based event simulator validated as an independent third backend in CE-03 (`experiments/ce03/README.md`).
- **Pinned source triages (E2, unexecuted):**
  - *LEAN* (`53236fa`, Apache-2.0) contains rich native `SecurityPortfolioManagerTests` regression assertions bound directly to LEAN's internal `OrderEvent` and portfolio manager rather than a backend-neutral, capture-qualified trace contract.
  - *LOB-Bench* (`276baf3`) evaluates synthetic order-book distribution metrics rather than execution accounting checkpoints.
  - *Backtest Guard* (`317cd5a`, MIT) independently audits return series for statistical overfitting rather than order-level cash, fee, and lifecycle conservation.
  - *ABIDES* (`c4bf157`, BSD-3-Clause), *QuantReplay* (`39111b6`, Apache-2.0), *Qlib* (`5435523`, MIT), and *QuantBacktest* (`b33c831`, MIT) implement engine-internal bookkeeping or execution structs without a portable, capture-qualified, cross-engine accounting oracle.

RIFT-Bench occupies the narrow, defensible niche established in ADR 0003: portable, evidence-qualified, engine-independent accounting and order-lifecycle verification with explicit abstention semantics.

---

## 4. Formalized Supported Semantics

The complete formal specification and invariant registry (`INV-ACC-01..09`, `INV-ORD-01..08`, `INV-CLK-01..05`, `INV-QUAL-01..07`, `INV-DIFF-01..06`) are maintained in `docs/architecture/INVARIANT_CATALOG.md`.

### 4.1 Linear Average-Cost Ledger

For a single linear instrument with positive rational multiplier $M \in \mathbb{Q}_{>0}$, single quote currency $C$, flat start ($q_0 = 0$), and ordered fills $(s_k, v_k, p_k, \phi_k)$ with $s_k \in \{-1, +1\}$, $v_k > 0$, $p_k > 0$, and signed fee $\phi_k \in \mathbb{Q}$ (negative for rebates):

- Position: $q_k = \sum_{j=1}^k s_j v_j$
- Gross cash flow: $F_k = -M \sum_{j=1}^k s_j v_j p_j$
- Accumulated fees: $\Phi_k = \sum_{j=1}^k \phi_j$
- Carrying basis $B_k$ and realized gross PnL $P_k^{\text{gross}}$ update via average entry price $\bar{p}_{k-1} = B_{k-1}/|q_{k-1}|$ on reductions and carry reversed excess at crossing fill price $p_k$.
- Realized net PnL: $P_k^{\text{net}} = P_k^{\text{gross}} - \Phi_k$.
- **Fundamental Conservation Identity (`INV-ACC-07`):** $F_k + \operatorname{sgn}(q_k) B_k M = P_k^{\text{gross}}$ holds identically at every transition, reducing to $F_k = P_k^{\text{gross}}$ whenever $q_k = 0$.

### 4.2 Nine-State Order Lifecycle FSM

Order control states are pairs `(state, pending_cancel)` across 9 reachable states (`SUBMITTED`, `OPEN`, `PARTIAL`, `FILLED`, `CANCELED`, `REJECTED`, with `pending_cancel=True` reachable only in `OPEN`, `PARTIAL`, and `FILLED`). First fills imply acceptance from `SUBMITTED`; fills remain allowed while `pending_cancel=True`; if a fill completes an order while a cancel is in flight, the order enters `(FILLED, True)`, where a late `cancel_reject` is allowed while `cancel_ack` fails.

### 4.3 Evidence Qualification & Verdict Taxonomy

- **`PASS`:** Qualified trace with all required checkpoint metrics within inclusive $10^{-8}$ tolerance and exact rational order-map equality.
- **`FAIL`:** Qualified contradiction of a lifecycle rule or observed checkpoint (retained even when other fields like native PnL are unavailable, or when a later lifecycle violation ends replay).
- **`INCONCLUSIVE`:** Malformed JSON/numbers, declared `coverage` gaps, missing/misaligned checkpoints, non-monotone or non-causal timestamps, or unavailable checkpoint observations without an independent contradiction.
- **`INCOMPARABLE`:** Unsupported schema version, non-`linear_average_cost` basis, nonpositive multiplier, nonflat initial position, multiple instruments, or mixed fee currencies.

---

## 5. Architecture

RIFT-Bench maintains a strict zero-dependency core package (`pyproject.toml`: `dependencies = []`, Python 3.12–3.13):

```text
src/rift/
  cli.py                    # CLI: verify, compare, minimize, campaign, report
  conformance/
    __init__.py             # Capture v1 JSON boundary, depth/duplicate guards, verify_capture/verify_run
    contracts.py            # Structural, temporal, and exact-number qualification
    _oracle.py              # Packaged exact rational scalar-basis Ledger and audit loop
    _comparison_scope.py    # Differential qualification, provenance coherence (INV-DIFF-06)
    comparison.py           # Ordinal order alignment and first-divergence diff engine
    report.py               # Canonical deterministic JSON/text serializer and SHA-256 manifest writer
  scenarios.py              # Deterministic qualified scenario generator (dev vs frozen seed namespaces)
  mutations.py              # 35 precondition-checked trace fault-injection operators
  minimizer.py              # Observation-faithful trace DDmin + executable native command DDmin
  adapters/
    manifest.py             # Versioned EngineCapability manifest (v1) and capability filtering
    runner.py               # Subprocess-isolated collector execution and repeatability verification
  campaign.py               # Declarative, resumable, content-addressed local campaign runner

tests/reference/
  reference_oracle.py       # Structurally isolated functional pro-rata lot-pool reference oracle
                            # (zero imports from rift/experiments enforced by AST test)
```

---

## 6. Experimental Methodology

1. **Dual-Oracle Differential Scrutiny:** Every generated scenario, analytical control, FSM transition, and historical fixture is verified simultaneously by `rift.conformance.verify_run` (imperative scalar-basis ledger) and `tests/reference/reference_oracle.py` (pure-functional immutable pro-rata lot-pool model + declarative FSM transition table, recomputing position and cash flow directly from immutable fill history and asserting `INV-ACC-07` at every step).
2. **Seed Hygiene:** Exploratory development and Hypothesis testing use seeds `10_000..19_999`. Confirmatory evaluation uses pre-registered held-out seeds `900_000..904_999` (`docs/research/EVALUATION_PROTOCOL.md`, committed at `c4e1c7a` before execution) with zero post-hoc tuning.
3. **Trace Fault Injection vs Verifier Software Mutation Testing:** Trace fault injection applies 35 operators (`src/rift/mutations.py`) across `FAIL`, `INCONCLUSIVE`, and `INCOMPARABLE` expectations. Separately, `benchmark/mutation_testing.py` injects 22 code bugs into isolated temporary copies of `_oracle.py` and `contracts.py` and runs the pytest suite in subprocesses to measure test-suite fault sensitivity.
4. **Isolated Native Experiments:** Backtrader `1.9.78.123`, NautilusTrader `1.231.0`, and HftBacktest `2.4.4` run exclusively in separate pinned Python 3.12 virtual environments outside the repository (`D:\Projetos\_artifacts\rift-bench\envs\`), invoked with `PYTHONHASHSEED=0` and two-process repeatability checks.

---

## 7. Controls and Fault Models

- **Analytical Controls (M3.1):** 22+ hand-derived exact rational fixtures (multi-step weighted average adds/partial closes/reversals, short mirrors, fractional multipliers `2.5` and `1/3`, maker rebates, cancel/fill races, inclusive $10^{-8}$ boundaries, exact `orders.executed` checks) plus exhaustive verification of all 63 `(9 states × 7 events)` FSM transitions.
- **Metamorphic Relations (M3.2):** 7 formally preconditioned relations (same-price fill splitting, intra-interval fee repartitioning, affine timestamp scaling/translation, quantity+fee linear scaling, multiplier+fee scaling, long/short sign reflection, independent rejected-order insertion).
- **Trace Fault Registry (35 operators):** 7 execution/economic (`FAIL`), 6 order-lifecycle (`FAIL`), 8 corrupted checkpoint (`FAIL`), 9 temporal/structural/qualification abstentions (`INCONCLUSIVE`), and 5 out-of-scope conventions (`INCOMPARABLE`).
- **Differential Controls (M3.4):** 9-scenario Backtrader vs NautilusTrader matrix covering model contrasts, fee divergence, missing policy, spoofed `input_sha256` contradicting `settings.dataset_sha256`, spoofed provenance `instrument` contradicting `run.instrument`, external `expected_input_sha256` manifest mismatch, independent side `FAIL` precedence, and qualified self-controls.

---

## 8. Results

### 8.1 Development Conformance Campaign (10,000 Scenarios, Dev Seeds)

- Executed **10,000** scenarios in **13.84s** (`722.7 scenarios/s`):
  - Clean controls: `4000 / 4000` `PASS`, `4000 / 4000` dual-oracle agreement.
  - Trace mutations: `4500 / 4500` exact expected verdict across all `35 / 35` operators, `4500 / 4500` dual-oracle agreement.
  - Metamorphic controls: `1500 / 1500` `PASS` across 3 relations.
  - Failures: `0`.

### 8.2 Software Mutation Testing of Verifier Implementation (22 Mutants)

- Initial pass killed **20 / 22 (90.9%)**, exposing two real test-suite gaps:
  - `SWM-04` (disable overfill check) survived due to absence of a reconciled single-fill overfill unit test.
  - `SWM-18` (disable `event_ns > ts_ns` check in `contracts.py`) survived due to `_oracle.py` defense-in-depth masking contract-layer precedence before basis checks.
- After adding two targeted regression tests in `tests/unit/test_oracle_audit.py`, all **22 / 22 mutants were killed (100.0%)**.

### 8.3 Pre-Registered Frozen Confirmatory Evaluation (Held-Out Seeds `900_000..904_999`)

Executed once at commit `c4e1c7a` with zero tuning (`docs/research/FROZEN_EVALUATION_RESULTS.md`):

| Metric | Observed Result |
| --- | --- |
| Clean-control acceptance (`G1`) | **1,000 / 1,000 (100.0%)** |
| Observable `FAIL` mutation detection across 21 ops (`G2`) | **1,050 / 1,050 (100.0%)** |
| Incorrect conclusive verdicts across all 3,211 tasks (`G3`) | **0 / 3,211 (0.0%)** |
| Correct abstentions (`INCONCLUSIVE` + `INCOMPARABLE`, `G4`) | **700 / 700 (100.0%)** |
| Independent dual-oracle agreement (`G5`) | **3,200 / 3,200 (100.0%)** |
| Preserved historical CE-02/CE-03/M1 verdicts (`G6`) | **11 / 11 (100.0%)** |
| Cross-process canonical determinism (`G8`) | **Identical SHA-256 (`4ce2d904...`)** |
| Held-out counterexample minimization (`N = 105`) | **105 / 105 preserved, 89.25% mean / 92.50% median reduction** |

### 8.4 Performance and Memory Scaling (CPython `3.12.13`)

| Trace Size (records) | Verification Time (ms) | Throughput (rec/s) | Peak Traced Memory (MiB) |
| ---: | ---: | ---: | ---: |
| 9 | 0.633 | 14,218 | 0.004 |
| 97 | 5.643 | 17,189 | 0.038 |
| 997 | 53.613 | 18,596 | 0.375 |
| 9,997 | 527.507 | 18,951 | 3.975 |
| 49,997 | 3,017.956 | 16,567 | 20.721 |

Linear $O(N)$ scaling (~16.6k–19.0k rec/s, ~414 B/record) confirms pure Python exact rational arithmetic requires no native extensions for desktop verification workloads.

### 8.5 Live Native Engine Experiments and Discrepancy Dossier

Full evidence in `docs/research/PRIVATE_DISCREPANCY_DOSSIER.md` (all 3 pinned versions confirmed as latest PyPI releases on 2026-12-14):

- **HftBacktest `2.4.4` (`DISC-HFT-01` — Native Engine Defect, Extended Scope):** Confirmed issue #316 not only on BUY partial-cancel, but symmetrically on **`sell_short_partial_cancel`** (expected `pos=-5, flow=+502.5, fee=0.5025`; observed `0.0/0.0/0.0`) and **`multi_partial_then_full_fill`** (two non-coalesced partial fills of 5+5 followed by final 10 reaching `FILLED`: expected `pos=20, flow=-2000, fee=2.0`; observed `10.0/-1000.0/1.0`, losing both earlier partial chunks permanently). Full-fill short and negative maker-rebate controls reconciled with 0 findings. Live executable DDmin reduced an 8-command, 4-order, 14-record HftBacktest scenario to **3 minimal native commands** (6 records) in 10 real engine executions.
- **NautilusTrader `1.231.0` (`OBS-NT-01` & `OBS-NT-02`):** Verified 5/5 `CASH` adversarial controls (`multi_partial_cancel`, `interleaved_two_orders`, `maker_rebate_round_trip`, `two_round_trips_cash_netting_cycle`, `zero_fee_round_trip`) as `PASS`, and 2/2 `MARGIN` scenarios (`margin_long_to_short_reversal`, `margin_short_round_trip`) with 0 findings (`gross_flow` omitted as unavailable on margin accounts). Exposed two critical engineering pitfalls: (1) naive adapters summing `cache.positions()` silently drop archived `cache.position_snapshots()` realized PnL on `NETTING` reversals/reopens, whereas `portfolio.realized_pnl(inst.id)` reconciles identically; and (2) `cache.position_snapshots()[i].id` appends a fresh random UUID4 across runs even under fixed seeds, while Capture v1 `records` stay byte-identical.
- **Backtrader `1.9.78.123` (`CTRL-BT-01`):** Passed 5/5 adversarial scenarios (`short_round_trip`, `single_order_reversal_long_to_short`, `multi_partial_reversal` with `FixedSize(2)` filler, `zero_commission_round_trip`, `margin_rejection`) with 0 findings and byte-identical repeats.

---

## 9. Negative Results

1. **No new native accounting defects discovered in Backtrader `1.9.78.123` or NautilusTrader `1.231.0`** across 12 newly constructed adversarial scenarios; the initial NautilusTrader `MARGIN` reversal failure was rigorously traced to an adapter/account-model observation error (`cache.positions()` omitting archived `NETTING` snapshots and `MARGIN` balance semantics), not an engine bug.
2. **HftBacktest `2.4.4` native realized PnL remains unobservable** via `state_values(0)`, preventing full `PASS` verdicts on non-failing HftBacktest controls (honest `INCONCLUSIVE` abstention is retained).
3. **Trace-only minimization cannot drop earlier filled orders on checkpoint accounting failures** without altering observed engine checkpoint numbers; executable native-scenario minimization (`minimize_native_commands`) is required when prior filled distractors must be eliminated faithfully.
4. **Initial software mutation score was 90.9% (20/22)** before hardening, proving that high line coverage alone had missed single-fill reconciled overfills and contract-layer clock precedence.

---

## 10. Threats to Validity

- **Specification-level correlation:** Both the production oracle and the independent lot-pool reference oracle were derived from `docs/architecture/CAPTURE_V1.md` within the same research program; agreement validates implementation fidelity against Capture v1, not agreement with arbitrary broker conventions (e.g., FIFO tax lots).
- **Synthetic fixture scope:** All native and generated runs use synthetic prices, books, and bars under single-instrument `linear_average_cost` semantics; multi-currency collateral, funding rates, corporate actions, and market-impact realism are out of scope.
- **Platform & version specificity:** Native evidence applies specifically to Windows 11 x64, CPython `3.12.13`, and the pinned engine releases (`hftbacktest 2.4.4`, `nautilus-trader 1.231.0`, `backtrader 1.9.78.123`).

---

## 11. Limitations and Operational Blockers

- **Audit findings documented (`AUD-02..08`):** Coprime rational denominators in hostile synthetic traces can grow LCM bit-length quadratically across fills (`AUD-02`); non-fill callback `event_ns` causality against submission time is not constrained by Capture v1 (`AUD-04`); Differential v1 enforces strict structural event alignment including explicit vs implicit `accept` (`AUD-08`).
- **Caller-supplied metadata in `rift compare`:** Even with internal coherence checks (`INV-DIFF-06`) and optional `expected_input_sha256` manifest binding, matching caller-declared `execution_model` strings does not mathematically prove identical matching-engine semantics.
- **Unresolved release blockers:** Hosted GitHub Actions remains blocked by an account billing lock (issue `#22`); public distribution remains blocked pending project licensing and third-party notices (issue `#4`).

---

## 12. Reproduction Instructions

From repository root (`D:\Projetos\alpha`), using PowerShell:

```powershell
# 1. Core + property + audit + minimizer + campaign tests (Python 3.12 and 3.13)
uv lock --check
uv run --locked ruff check .
uv run --locked ruff format --check .
uv run --locked --python 3.12 python -m pytest tests experiments/ce01/test_evaluate.py experiments/ce02/test_oracle.py experiments/ce03/test_ce03.py experiments/m2_02/test_experiment.py --basetemp D:\Projetos\_artifacts\rift-bench\logs\repro-312 -q
uv run --isolated --locked --python 3.13 python -m pytest tests experiments/m2_02/test_experiment.py --basetemp D:\Projetos\_artifacts\rift-bench\logs\repro-313 -q

# 2. Frozen confirmatory evaluation (held-out seeds 900_000..904_999)
uv run --locked --python 3.12 python benchmark/run_frozen_eval.py --output D:\Projetos\_artifacts\rift-bench\campaigns\frozen-eval-repro

# 3. Verifier software mutation testing (22 isolated mutants)
uv run --locked --python 3.12 python benchmark/mutation_testing.py --output D:\Projetos\_artifacts\rift-bench\campaigns\sw-mutants-repro

# 4. Live 3-engine adversarial matrix and native HftBacktest DDmin
uv run --locked --python 3.12 python -m experiments.m3_native.run_matrix `
  --backtrader-python D:\Projetos\_artifacts\rift-bench\envs\backtrader\Scripts\python.exe `
  --nautilus-python D:\Projetos\_artifacts\rift-bench\envs\nautilus\Scripts\python.exe `
  --hft-python D:\Projetos\_artifacts\rift-bench\envs\hftbacktest\Scripts\python.exe `
  --output D:\Projetos\_artifacts\rift-bench\native-runs\repro-matrix

# 5. Offline wheel & sdist build
uv build --out-dir D:\Projetos\_artifacts\rift-bench\builds\repro-dist
```
