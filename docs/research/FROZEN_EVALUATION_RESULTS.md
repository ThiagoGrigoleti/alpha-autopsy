# Frozen Confirmatory Evaluation Results (Track H, M3.5)

**Evaluated commit:** `c4e1c7a22e57e6276bbd1160d4e080cf639b97dd` (pre-registered protocol commit; zero code or threshold tuning performed on held-out seeds).
**Protocol:** `docs/research/EVALUATION_PROTOCOL.md` · **Config:** `benchmark/frozen_eval_m3.json` (SHA-256 `af1dce995e58a290b9af502da1e71bb9bddc816e838e1a9c00dc57d4142e06b6`).
**Environment:** Windows 11 x64, AMD Ryzen 5 5600, 15.89 GB RAM, CPython `3.12.13`, `rift-bench 0.1.0a1`.
**Full artifact bundle:** `D:\Projetos\_artifacts\rift-bench\campaigns\frozen-eval-m3\`.

## 1. Pre-Registered Quality Gates

| Gate | Description | Result | Observed Evidence |
| --- | --- | --- | --- |
| `G1` | Clean-control acceptance rate | **PASS** | `1000 / 1000` (100.0%) `PASS` on held-out seeds `900_000..900_999` |
| `G2` | Observable injected-fault detection (21 `FAIL` ops) | **PASS** | `1050 / 1050` (100.0%) `FAIL` on held-out seeds `901_000..902_049` |
| `G3` | Incorrect conclusive verdict rate | **PASS** | `0 / 3211` (0.0%) across all frozen cohorts |
| `G4` | Correct abstention & incomparability | **PASS** | `450 / 450` `INCONCLUSIVE` + `250 / 250` `INCOMPARABLE` (`700 / 700`, 100.0%) |
| `G5` | Independent lot-pool reference oracle agreement | **PASS** | `3200 / 3200` (100.0%) exact status & snapshot agreement, `0` disagreements |
| `G6` | Preserved CE-02, CE-03, and M1 quickstart verdicts | **PASS** | `11 / 11` (100.0%) reproduced identically |
| `G7` | Software implementation mutation kill rate (M3.2) | **PASS** | `22 / 22` (100.0%) killed (up from initial `20 / 22` after closing SWM-04 & SWM-18 gaps) |
| `G8` | Cross-process determinism (two fresh isolated runs) | **PASS** | Identical canonical SHA-256 `4ce2d9046e93561c80fc7fdd741463b8a82b380f582e044fae2dd99aab16c64f` |

## 2. Frozen Campaign Cohort Breakdown ($N = 3{,}211$)

- **Runtime:** `9.7683s` (`workers=1`), **Peak traced memory:** `1.403 MiB`.
- **Verdict distribution:** `PASS=1456`, `FAIL=1052`, `INCONCLUSIVE=453`, `INCOMPARABLE=250`.

| Cohort | Type | Executed | Matched | Observed Verdicts |
| --- | --- | ---: | ---: | --- |
| `frozen_clean_controls` | `generated_clean` | 1,000 | 1,000 | `PASS=1000` |
| `frozen_fail_mutations` | `generated_mutated` | 1,050 | 1,050 | `FAIL=1050` |
| `frozen_inconclusive_abstentions` | `generated_mutated` | 450 | 450 | `INCONCLUSIVE=450` |
| `frozen_incomparable_semantics` | `generated_mutated` | 250 | 250 | `INCOMPARABLE=250` |
| `frozen_metamorphic_controls` | `generated_metamorphic` | 450 | 450 | `PASS=450` |
| `historical_ce02_hftbacktest` | `capture_file` | 4 | 4 | `FAIL=1, INCONCLUSIVE=3` |
| `historical_ce02_nautilustrader` | `capture_file` | 3 | 3 | `PASS=3` |
| `historical_ce03_backtrader` | `capture_file` | 2 | 2 | `PASS=2` |
| `quickstart_controls` | `capture_file` | 2 | 2 | `PASS=1, FAIL=1` |

## 3. Held-Out Counterexample Reduction ($N = 105$, Seeds `904_000..904_104`)

Five held-out noisy traces (12–16 orders, 3–4 checkpoints) per each of the 21 `FAIL` mutation operators:

- **Exact `FAIL` signature preserved:** `105 / 105` (100.0%, zero degenerations to `INCONCLUSIVE`).
- **Cases reduced:** `105 / 105` (100.0%).
- **Overall reduction ratio:** mean **89.25%**, median **92.50%**, max **98.59%**.
- **Per-family mean reduction ratio:**
  - `lifecycle`: **92.04%**
  - `accounting_checkpoint`: **90.05%**
  - `execution`: **85.95%**

## 4. Runtime and Peak Memory Scaling Profile

Measured on CPython `3.12.13` with pure stdlib exact `Fraction` arithmetic:

| Actual Records | Verification Time (ms) | Throughput (records/s) | Peak Traced Memory (MiB) |
| ---: | ---: | ---: | ---: |
| 9 | 0.633 | 14,218.0 | 0.004 |
| 97 | 5.643 | 17,189.4 | 0.038 |
| 997 | 53.613 | 18,596.2 | 0.375 |
| 9,997 | 527.507 | 18,951.4 | 3.975 |
| 49,997 | 3,017.956 | 16,566.5 | 20.721 |

- **AUD-02 coprime stress test (30 distinct prime denominators):** `PASS` in `1.148 ms` with exact 67-digit common denominator.
- **Architectural conclusion:** Throughput scales linearly at ~16.6k–19.0k records/s (~414 B/record) with zero native dependencies; introducing C++/Rust extensions is unnecessary and unjustified for the measured workload.

## 5. Reproduction

```powershell
uv run --locked --python 3.12 python benchmark/run_frozen_eval.py --output D:\Projetos\_artifacts\rift-bench\campaigns\frozen-eval-repro
```
