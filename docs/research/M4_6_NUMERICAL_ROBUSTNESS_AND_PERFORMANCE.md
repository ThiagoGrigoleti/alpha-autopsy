# M4.6 — Numerical Robustness, AUD-02 Fail-Safe Budgets & Performance Engineering

**Profiler:** `benchmark/profile_m46_stress.py`  
**Artifacts:** `D:\Projetos\_artifacts\rift-bench\profiling\m46-after\m46_profile_report.json` (plus baseline `m46-before\`)  
**Regression Tests:** `tests/unit/test_numerical_robustness.py`  
**Remediates:** `AUD-02` / `M4-AUD-09`

---

## 1. Root Cause of `AUD-02` & Fail-Safe Computational Budget

Even when every input string satisfies Capture v1's 256-character numeric bound (`is_exact`), exact `fractions.Fraction` arithmetic grows numerator/denominator bit-lengths superlinearly under:
1. **Coprime fill quantities** (`1/p_1 + 1/p_2 + ... + 1/p_N`): reaches `14,110` bits at `N = 1,200` primes.
2. **Repeated average-cost partial closes** (`avg = basis / |pos|`, `basis = |rem| * avg`): grows even faster—reaching `4,004` bits at 30 steps, `15,931` bits at 60 steps, and **`66,651` bits** at 120 steps. Prior to M4.6, once a rational numerator/denominator exceeded CPython's 4,300-digit integer-to-string limit (~14,284 bits), `str(value)` at checkpoint serialization raised `ValueError` and degraded into an opaque `"Missing or invalid trace values (ValueError)"` message after unbounded CPU spend.

**Implemented fail-safe (`src/rift/conformance/_oracle.py`):**
- `Ledger` enforces `DEFAULT_MAX_RATIONAL_BITS = 12_000` (~3,612 decimal digits—far above any realistic financial accounting computation, safely below CPython's 4,300-digit conversion ceiling), configurable via `max_rational_bits`.
- Exceeding the bound raises `ResourceBudgetExceeded`, which `audit()` converts into an explicit operational **`INCONCLUSIVE`** verdict (`resource_limit_exceeded: "rational_bit_length"`, `max_rational_bits: 12000`)—never a false `PASS` or `FAIL`, and without replacing exact rational arithmetic with floating point.

---

## 2. Profile-Guided Exact Optimizations (Before vs. After)

Baseline profiling (`m46-before`) exposed two hot spots in pure-Python exact verification:
1. **Quadratic $O(C \times O)$ checkpoint order-map rebuild:** `Ledger.order_states()` and `_audit()` re-converted every order's `Fraction` to `str` and re-parsed every `actual["orders"]` entry at every checkpoint, causing 100 checkpoints over 10,000 records to run **9.1× slower** (`5,818 ms` vs `642 ms`) and use **15.6× more memory** (`62.45 MiB` vs `3.99 MiB`).
2. **Redundant `Fraction()` parsing in `contracts.py:is_exact`** on plain integer/decimal strings (`[+-]?[0-9]+(?:\.[0-9]+)?`) that are guaranteed syntactically valid exact rationals.

**Exact-preserving optimizations implemented:**
- Incremental `Ledger._order_states` cache updated only when an order is submitted or changes state/executed quantity.
- Exact fast-path `_orders_match_fast` and canonical-string metric equality check: if an observed string is already byte-equal to the canonical `str(Fraction)` expected string, rational equality is mathematically guaranteed; any non-canonical encoding (`"2.0"`, `"4/2"`, `"1e2"`) falls through to exact `Fraction(...)` comparison (verified identical against `tests/reference/reference_oracle.py`).
- Plain-integer/decimal regex fast path in `contracts.py:is_exact` (preserving `NUMBER_LIMIT = 256` and exact `Fraction` parsing for fractions/scientific notation).

---

## 3. Benchmark Results (CPython `3.12.13`, Windows 11 x64, Ryzen 5 5600, 16 GB RAM)

### 3.1 Realistic Workload Scaling (1,000 to 1,000,000 Records)

| Actual Records | Before Wall (ms) | After Wall (ms) | After Throughput (rec/s) | Before Peak Py (MiB) | After Peak Py (MiB) | Actual OS RSS (MiB) | Snapshot Serialize (ms) |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 997 | 66.1 | **46.2** | 21,578 | 0.39 | **0.29** | 29.06 | 2.0 |
| 9,997 | 735.1 | **620.2** | 16,118 | 3.99 | **2.91** | 35.24 | 16.4 |
| 49,997 | 3,710.2 | **2,642.0** | 18,924 | 20.72 | **15.33** | 61.98 | 87.0 |
| 199,997 | 14,486.6 | **9,997.9** | 20,004 | 78.73 | **57.18** | 159.75 | 391.7 |
| 499,997 | 34,396.1 | **24,566.5** | **20,353** (+40%) | 189.43 | **135.54** (-28%) | 351.87 | 976.7 |
| **999,997** | *(not run)* | **58,430.5** | **17,114** | — | **271.19** | **678.01** | 2,117.3 |

### 3.2 Checkpoint Density Scaling (10,000 Records, Varying Checkpoint Count $C$)

| Checkpoints ($C$) | Before Wall (ms) | After Wall (ms) | Speedup | Before Peak Py (MiB) | After Peak Py (MiB) | Memory Reduction |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1 | 642.0 | **548.5** | 1.17× | 3.99 | **2.91** | 1.37× |
| 10 | 1,075.1 | **712.8** | 1.51× | 10.47 | **3.50** | 2.99× |
| 50 | 3,075.7 | **936.1** | 3.29× | 34.11 | **6.03** | 5.66× |
| **100** | 5,818.2 | **1,351.1** | **4.31×** | 62.45 | **9.07** | **6.89×** |

### 3.3 Adversarial Stress Workloads (Post-Hardening)

| Workload | Unconstrained Peak Bits | Observed Verdict | Wall Time (ms) | Outcome |
| --- | ---: | --- | ---: | --- |
| Coprime primes $N = 30..600$ | `227` – `6,433` | `FAIL` | `3.9 – 99.3` | Exact within 12,000-bit budget |
| Coprime primes $N = 1,200$ | `14,110` | **`INCONCLUSIVE`** | **180.7** | Fail-safe halt at `12,002 > 12,000` bits |
| Repeated partial closes $S = 10..30$ | `537` – `4,004` | `FAIL` | `3.3 – 11.0` | Exact within budget |
| Repeated partial closes $S = 60$ | `15,931` | **`INCONCLUSIVE`** | **22.4** | Fail-safe halt at `12,379 > 12,000` bits |
| Repeated partial closes $S = 120$ | `66,651` | **`INCONCLUSIVE`** | **30.0** | Fail-safe halt at `12,379 > 12,000` bits |
| Extreme magnitudes (`1e200`, `1e-200`) | `~665` | `PASS` | `0.94` | Exact reconciliation |
| Deeply nested JSON (depth `65, 250, 1000`) | — | **`INCONCLUSIVE`** | `2.5 – 13.6` | Rejected cleanly at `MAX_JSON_DEPTH = 64` |
