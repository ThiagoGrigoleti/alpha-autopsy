# M4.5 — Expanded Native Engine Adversarial Conformance Campaign (105 Scenarios / 210 Executions)

**Campaign artifact bundle:** `D:\Projetos\_artifacts\rift-bench\native-runs\m45-campaign\`  
**Runner:** `experiments/m4_native/run_m45_campaign.py`  
**Collectors:** `collect_backtrader.py` (36 scenarios), `collect_nautilus.py` (36 scenarios), `collect_hftbacktest.py` (33 scenarios)

---

## 1. Campaign Scope & Experimental Design

M4.5 expands native engine verification from the 17 scenarios in M3.4 to **105 genuinely distinct declarative scenario/configuration combinations** across three pinned engines, each executed in **two fresh isolated Python `3.12.13` processes** (`PYTHONHASHSEED=0`) for **210 total native executions**, separating raw native engine state (`raw_native/*.json`) from normalized Capture v1 traces (`normalized_captures/*.json`).

Covered geometries include:
- Multi-level partial fills at distinct prices (2–4 price levels / bar chunks)
- Partial fill + cancel and cancel near final execution
- Order rejections (margin rejection, post-only rejection, GTX expiry)
- Long-to-short, short-to-long, double, triple, and partial reversals
- Multi-cycle position reopens (2–4 cycles archiving `NETTING` position snapshots)
- Multiple concurrent and interleaved orders (2–4 overlapping orders)
- Maker rebates (`-0.0005`, `-0.001`), mixed maker/taker execution, zero-fee controls, and high-precision fee rounding (`0.00033`, `0.00077`)
- Contract multipliers (`mult = 0.5, 2, 5, 10`) across Backtrader futures (`stocklike=False`), NautilusTrader `CryptoFuture`, and HftBacktest `.linear_asset(M)`
- Distinct timestamp and latency geometries (100 µs, 1 ms, 1 s, daily bars; symmetric 2 ms venue latency; asymmetric `1ms/5ms` and `5ms/1ms` latencies)
- Dense multi-checkpoint progressions (up to 6 independent checkpoints per run)
- Both `PartialFillExchange` (24 scenarios) and `NoPartialFillExchange` (9 scenarios) in HftBacktest

---

## 2. Summary Results & Defect-Triage Taxonomy

| Engine & Pinned Version | Unique Scenarios | Total Executions | Cross-Process Capture Identical | `PASS` | `FAIL` | `INCONCLUSIVE` | `confirmed_native_defect` | `observation_limitation` | `negative_result` |
| --- | ---: | ---: | :---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Backtrader** `1.9.78.123` | 36 | 72 | **Yes** | 32 | 0 | 4 | 0 | 4 | 32 |
| **NautilusTrader** `1.231.0` | 36 | 72 | **Yes** | 26 | 0 | 10 | 0 | 10 | 26 |
| **HftBacktest** `2.4.4` | 33 | 66 | **Yes** | 0 | 10 | 23 | **14** | 19 | 0 |
| **Total** | **105** | **210** | **3 / 3 (100%)** | **58** | **10** | **37** | **14** | **33** | **58** |

All 8 formal defect-triage classes (`confirmed_native_defect`, `suspected_native_defect`, `adapter_defect`, `specification_mismatch`, `unsupported_behavior`, `observation_limitation`, `model_contrast`, `negative_result`) were defined in `run_m45_campaign.py`; `0` unresolved `suspected_native_defect` or `adapter_defect` cases remain after triage.

---

## 3. Engine-by-Engine Findings & Adapter Assumptions

### 3.1 Backtrader `1.9.78.123` (36 Scenarios — Zero Native Defects Found)
- **32 / 32 stocklike scenarios (`PASS`, `negative_result`):** Zero findings across partial fills at distinct prices, partial cancels, reversals (including triple reversal and partial reversals), 3-cycle reopens, concurrent/interleaved orders, margin rejections, 6-checkpoint progressions, and `0.00033` fee rounding.
- **4 / 4 futures multiplier scenarios (`bt_33..bt_36`, `mult = 2, 5, 10`, `stocklike=False`, `observation_limitation`):** **0 accounting/lifecycle findings** across `position`, `fees`, `realized_gross`, `realized_net`, and `orders`; `INCONCLUSIVE` strictly because margin futures cash balances do not represent spot `gross_flow` (honestly omitted).

### 3.2 NautilusTrader `1.231.0` (36 Scenarios — Zero Native Defects Found)
- **26 / 26 `CASH` + `NETTING` scenarios (`PASS`, `negative_result`):** Zero findings across L2 3-level partials (with `liquidity_consumption=True`), partial cancels, post-only rejections, 4-order concurrent grids, maker rebates (`-0.0005`, `-0.001`), mixed maker/taker, 4-cycle reopens archiving multiple `PositionSnapshot`s, microsecond/multisecond timestamp geometries, and 2 ms venue latency.
- **10 / 10 `MARGIN` & `CryptoFuture` multiplier (`mult = 2, 5, 10`) scenarios (`observation_limitation`):** **0 accounting/lifecycle findings** across `position`, `fees`, `realized_gross`, `realized_net`, and `orders` (including double reversals, short-to-long reversals, maker-rebate reversals, and 4-level L2 short partial cancel); `gross_flow` honestly omitted under `AccountType.MARGIN` and leveraged futures.
- **Adapter note captured during development:** Without `liquidity_consumption=True`, NautilusTrader's L2 book does not deplete level quantities on crossing orders, causing intended partial-cancel scenarios to fill 100%; explicitly tracked in `raw_native` adapter assumptions.

### 3.3 HftBacktest `2.4.4` (33 Scenarios — 14 Confirmed Native Defects Across 3 Root Causes)
- **18 clean full-fill controls (`hft_01..18`, `observation_limitation`):** **0 findings** across `position`, `gross_flow`, `fees`, and `orders` on both `PartialFillExchange` and `NoPartialFillExchange` (covering maker rebates, zero fees, multipliers `0.5, 2, 5`, asymmetric `1ms/5ms` and `5ms/1ms` latencies, reversals, reopens, GTX post-only rejects, and interleaved orders). `INCONCLUSIVE` strictly on unavailable native realized PnL (`realized_gross`, `realized_net`).
- **7 `DISC-HFT-01` scenarios (`hft_19..25`, `FAIL`, `confirmed_native_defect`):** Partial-fill accounting omission confirmed across BUY/SELL partial-cancel, 2-partial and 3-partial completions, maker-rebate partial, multiplier `2` partial, and interleaved clean+partial orders.
- **4 `DISC-HFT-02` scenarios (`hft_26..29`, `INCONCLUSIVE` via coverage guard -> `confirmed_native_defect` per M4.4):** GTC/FOK 2-level BUY/SELL sweeps and IOC partial-then-expire trigger the collector's response-completeness guard (`leaves fell by 12, visible last fill is 7`) because `partialfillexchange.rs:ack_new` suppresses intermediate responses; raw native checkpoints directly record the lost fills (`7` vs `12`, `0` vs `5`).
- **3 `DISC-HFT-03` scenarios (`hft_30..32`, `FAIL` + raw native 2x/3x corruption, `confirmed_native_defect`):** Capture v1 flags `DIAG-ORD-TRANSITION-CANCEL_REQUEST-FROM-FILLED`, while the separated `raw_native` checkpoints confirm native `position` doubles (`5 -> 10`) on single cancel-after-filled (on both `PartialFillExchange` and default `NoPartialFillExchange`) and triples (`5 -> 15`) on two cancels-after-filled.
- **1 coincident-response control (`hft_33`, `observation_limitation`):** Honestly declares `coverage` gap on simultaneous trade+ask fills in the same millisecond.

---

## 4. Fourth-Engine Feasibility Triage (Negative Selection Decision)

Evaluated two candidate engines before deciding against adding a superficial 4th adapter:
- **ABIDES (`abides-jpmc-public`):** Confirmed via `uv pip compile --python 3.12` that `abides-markets` is not published on PyPI, and upstream source pins legacy Python 3.8–3.9 / older `pandas`/`numpy` incompatible with CPython 3.12 without patching.
- **LEAN (`QuantConnect/Lean`):** Requires a .NET SDK / C# compilation pipeline outside the isolated Python subprocess runner architecture (already audited at E2 source level in `docs/research/COMPETITOR_MATRIX.md`).

Per M4.5 methodological discipline, effort was focused on 105 high-diversity scenarios across the three verified engines rather than building a fragile or superficial adapter.
