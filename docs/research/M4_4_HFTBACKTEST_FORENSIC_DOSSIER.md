# M4.4 — HftBacktest Native Accounting Forensic Investigation & Causal Intervention Dossier

> **CONFIDENTIAL PRIVATE RESEARCH ARTIFACT — DO NOT PUBLISH OR SUBMIT UPSTREAM WITHOUT EXPLICIT OWNER AUTHORIZATION.**

**Target Engine:** `hftbacktest` Python `2.4.4` / Rust crate `0.9.4` (pinned commit `a244a14250b42d97fc305569c93c4117cd5e1dff`, MIT License)  
**Upstream Reference:** `https://github.com/nkaz001/hftbacktest/issues/316`  
**External Forensics Workspace:** `D:\Projetos\_artifacts\rift-bench\forensics\` (upstream source, Rust builds, version regression captures, and private candidate patch kept strictly outside the canonical RIFT-Bench repository)  
**Standalone Reproducer (Zero RIFT imports):** `experiments/m4_hft_forensics/standalone_repro.py`

---

## 1. Executive Summary

Independent standalone reproduction, Rust source-level causal tracing, controlled two-stage source intervention, and multi-version PyPI regression analysis (`2.0.0..2.4.4`) established **three distinct native local-accounting defects** in `hftbacktest==2.4.4` (`rust-v0.9.4`):

| Defect ID | Scope / Affected Component | Mechanism | Confirmed Versions | Naive 1-Line Fix? | Surgical Patch? |
| --- | --- | --- | --- | --- | --- |
| `DISC-HFT-01` | `local.rs:102` (`Local`) & `l3_local.rs:282` (`L3Local`) with `PartialFillExchange` | `local.rs` invokes `self.state.apply_fill(&order)` **only** when `order.status == Status::Filled`, permanently omitting all `Status::PartiallyFilled` incremental chunks (`order.exec_qty`). | **`2.0.0` – `2.4.4`** (and `master` `5f3ec40`) | Fixed (but introduces regressions!) | **FIXED (3/3)** |
| `DISC-HFT-02` *(NEW)* | `partialfillexchange.rs:418-648` (`ack_new`) | Multi-level taker sweeps (`GTC`, `FOK`, `IOC`, `Market`) invoke `self.fill::<false>(...)` across each swept level, suppressing intermediate `order_e2l.respond()` events, overwriting `order.exec_qty`/`exec_price_tick`, and on `IOC`/`Market` overwriting `order.status = Status::Expired`. Earlier price levels and IOC partial fills are permanently lost from local accounting. | **`2.1.1` – `2.4.4`** (`2.0.0–2.1.0` failed earlier TIF handling) | **Still broken (0/3)** | **FIXED (3/3)** |
| `DISC-HFT-03` *(NEW)* | `local.rs:102` & `l3_local.rs:282` on **BOTH** `PartialFillExchange` and **DEFAULT `NoPartialFillExchange`** | Calling `cancel()` (or `modify()`) on an already-`Filled` order before `clear_inactive_orders()` echoes the order with `order.req == Status::Rejected` while `order.status == Status::Filled` and `order.exec_qty > 0`. Because `local.rs:102` calls `apply_fill` *before* checking `order.req == Status::Rejected` (line 109), **every rejected cancel/modify double-counts position, cash balance, fees, and `num_trades`**. | **`2.1.1` – `2.4.4`** (unaffected in `2.0.0`, `2.1.0`) | **Still broken (0/2)** | **FIXED (2/2)** |

Additionally, controlled Intervention A empirically **falsified the naive 1-line fix** (`order.status == Status::Filled || order.status == Status::PartiallyFilled`): while fixing `DISC-HFT-01`, it leaves `DISC-HFT-02` and `DISC-HFT-03` broken and **introduces two new double-counting regressions** on in-place `modify()` after partial fill (`pos = 10` vs `5`) and cancel/fill races (`pos = 25` vs `20`) because `partialfillexchange.rs:ack_modify` does not zero stale `order.exec_qty`.

---

## 2. Phase A — Standalone RIFT-Free Reproduction (`hftbacktest==2.4.4`)

Executed `experiments/m4_hft_forensics/standalone_repro.py` (strictly zero `rift` imports; exact `Fraction` independent expectations) in two fresh isolated Python `3.12.13` processes (`PYTHONHASHSEED=0`, Windows 11 x64, `numpy==2.2.6`, `numba==0.68.1`, `llvmlite==0.50.0`):

- **Cross-process SHA-256:** `F39BDCE94B6BD6652AFC23162FD57229187EC685254081289DA398DA53157BC0` (100% byte-identical across Run 1 and Run 2).
- **Clean controls:** `3 / 3` reconciled identically (`ctrl_buy_full_fill`, `ctrl_sell_full_fill`, `ctrl_maker_rebate_full_fill`).
- **Discrepancy reproductions:** `8 / 8` reproduced with exact rational mismatches:

| Case | Category | Expected `(pos, bal, fee, trades)` | Observed `(pos, bal, fee, trades)` | Final Status | Reconciled |
| --- | --- | --- | --- | --- | :---: |
| `ctrl_buy_full_fill` | Clean control | `(5, -500, 0.5, 1)` | `(5, -500, 0.5, 1)` | `FILLED` | **Yes** |
| `ctrl_sell_full_fill` | Clean control | `(-5, 502.5, 0.5025, 1)` | `(-5, 502.5, 0.5025, 1)` | `FILLED` | **Yes** |
| `ctrl_maker_rebate_full_fill` | Clean control | `(5, -500, -0.25, 1)` | `(5, -500, -0.25, 1)` | `FILLED` | **Yes** |
| `disc_hft01_buy_partial_cancel` | `DISC-HFT-01` | `(5, -500, 0.5, 1)` | `(0, 0, 0, 0)` | `CANCELED` | **No** |
| `disc_hft01_sell_partial_cancel` | `DISC-HFT-01` | `(-5, 502.5, 0.5025, 1)` | `(0, 0, 0, 0)` | `CANCELED` | **No** |
| `disc_hft01_multi_partial_then_full_fill` | `DISC-HFT-01` | `(20, -2000, 2.0, 3)` | `(10, -1000, 1.0, 1)` | `FILLED` | **No** |
| `disc_hft02_gtc_two_level_sweep` | `DISC-HFT-02` | `(12, -1209.5, 2.419, 2)` | `(7, -707, 1.414, 1)` | `FILLED` | **No** |
| `disc_hft02_ioc_partial_then_expire` | `DISC-HFT-02` | `(5, -502.5, 1.005, 1)` | `(0, 0, 0, 0)` | `EXPIRED` | **No** |
| `disc_hft02_fok_two_level_sweep` | `DISC-HFT-02` | `(12, -1209.5, 2.419, 2)` | `(7, -707, 1.414, 1)` | `FILLED` | **No** |
| `disc_hft03_cancel_on_filled_partial_exchange` | `DISC-HFT-03` | `(5, -502.5, 1.005, 1)` | `(10, -1005, 2.01, 2)` | `FILLED` | **No** |
| `disc_hft03_cancel_on_filled_default_nopartial_exchange` | `DISC-HFT-03` | `(5, -502.5, 1.005, 1)` | `(10, -1005, 2.01, 2)` | `FILLED` | **No** |

**Engineering side-note (Python binding lifetime hazard):** During Phase A development, constructing `np.array(..., dtype=hbt.event_dtype)` inside a helper function without keeping a Python reference alive after `.data(arr)` caused `HashMapMarketDepthBacktest` to read freed heap memory (`current_timestamp == -8102383044816893559`), immediately caught by our clean controls. Callers must keep the NumPy event buffer alive until `sim.close()`.

---

## 3. Phase B — Source-Level Causal Analysis (`a244a14`)

Tracing `hftbacktest/src/backtest/proc/{partialfillexchange.rs, local.rs, l3_local.rs}` and `state.rs`:

1. **Incremental vs. cumulative execution (`partialfillexchange.rs:230-243`):**
   - `fill()` assigns `order.exec_qty = exec_qty` (the **incremental chunk**, not cumulative), decrements `order.leaves_qty -= exec_qty`, sets `order.status` to `Status::PartiallyFilled` if `(leaves_qty / lot_size).round() > 0.0` else `Status::Filled`, calls `self.state.apply_fill(order)` on the exchange side for **both** statuses, and emits `order.clone()` only when `MAKE_RESPONSE == true`.
2. **Local accounting filter (`local.rs:101-120`, identical in `l3_local.rs:281-300`):**
   - `if order.status == Status::Filled { self.state.apply_fill(&order); }` runs unconditionally **before** `if order.req == Status::Rejected`.
   - Consequence 1 (`DISC-HFT-01`): Every `Status::PartiallyFilled` response skips `self.state.apply_fill(&order)` while still updating `local_order.leaves_qty` and `local_order.status`.
   - Consequence 2 (`DISC-HFT-03`): When a client calls `cancel()` or `modify()` on an order whose local state is already `Status::Filled` (accepted whenever `order.req == Status::None`), the exchange finds `exch_order.is_none()` and responds with `order.req = Status::Rejected` while preserving `order.status == Status::Filled` and `order.exec_qty > 0.0`. `local.rs:102` calls `apply_fill(&order)` again, duplicating the entire execution in `position`, `balance`, `fee`, `num_trades`, `trading_volume`, and `trading_value`.
3. **Suppressed intermediate responses in `ack_new` (`partialfillexchange.rs:418-648`):**
   - All multi-level taker loops (`FOK`, `IOC`, `GTC`, `Market` on both Buy and Sell) call `self.fill::<false>(...)`. Only a single `self.order_e2l.respond(order)` occurs at line 847 after `ack_new` returns, overwriting earlier price levels' `exec_qty`/`exec_price_tick` and overwriting `order.status = Status::Expired` on partially filled `IOC`/`Market` orders.
4. **Stale `exec_qty` on in-place `ack_modify` (`partialfillexchange.rs:716-726`):**
   - Reducing quantity in place on a `PartiallyFilled` order preserves `order.status == Status::PartiallyFilled` and does **not** clear `order.exec_qty`, creating a double-counting trap for any naive fix in `local.rs`.

**Alternative hypotheses evaluated and ruled out:**
- *Response coalescence:* Ruled out—all `DISC-HFT-01` partial fills occur 1,000 ms apart (`constant_order_latency(1ms, 1ms)`), verified non-coalesced.
- *Adapter / Capture v1 mapping artifact:* Ruled out—reproduced directly in both RIFT-free Python (`standalone_repro.py`) and native Rust (`m44_forensic_intervention.rs`).
- *Floating-point rounding drift:* Ruled out—discrepancies are exact integer multiples of fill quantities (`0 vs 5`, `10 vs 20`, `7 vs 12`, `10 vs 5`).

---

## 4. Phase C — Controlled Causal Intervention (Rust `1.100.1`, WSL Linux)

Built `hftbacktest v0.9.4` (`a244a14`) from source in an isolated WSL workspace (`/tmp/m4-hft-*`, artifacts saved in `D:\Projetos\_artifacts\rift-bench\forensics\m44-phase-c\`) and evaluated a 15-case native Rust integration suite (`m44_forensic_intervention.rs`) plus all 22 upstream unit tests (`cargo test --lib`) across three builds:

| Scenario (15 cases) | Expected `(pos, bal, fee, trades)` | Unmodified `a244a14` (3/15) | Intervention A: Naive 1-line `local.rs` (7/15) | Intervention B: Surgical Patch (15/15) |
| --- | --- | --- | --- | --- |
| `ctrl_buy_full_fill` | `(5, -500, 0.5, 1)` | PASS | PASS | **PASS** |
| `ctrl_sell_full_fill` | `(-5, 502.5, 0.5025, 1)` | PASS | PASS | **PASS** |
| `ctrl_maker_rebate_full_fill` | `(5, -500, -0.25, 1)` | PASS | PASS | **PASS** |
| `disc_hft01_buy_partial_cancel` | `(5, -500, 0.5, 1)` | FAIL `(0,0,0,0)` | PASS | **PASS** |
| `disc_hft01_sell_partial_cancel` | `(-5, 502.5, 0.5025, 1)` | FAIL `(0,0,0,0)` | PASS | **PASS** |
| `disc_hft01_multi_partial_then_full` | `(20, -2000, 2, 3)` | FAIL `(10,-1000,1,1)` | PASS | **PASS** |
| `disc_hft02_gtc_two_level_sweep` | `(12, -1209.5, 2.419, 2)` | FAIL `(7,-707,1.414,1)` | FAIL `(7,-707,1.414,1)` | **PASS** |
| `disc_hft02_ioc_partial_then_expire` | `(5, -502.5, 1.005, 1)` | FAIL `(0,0,0,0)` | FAIL `(0,0,0,0)` | **PASS** |
| `disc_hft02_fok_two_level_sweep` | `(12, -1209.5, 2.419, 2)` | FAIL `(7,-707,1.414,1)` | FAIL `(7,-707,1.414,1)` | **PASS** |
| `disc_hft03_cancel_on_filled_partial_exch` | `(5, -502.5, 1.005, 1)` | FAIL `(10,-1005,2.01,2)` | FAIL `(10,-1005,2.01,2)` | **PASS** |
| `disc_hft03_cancel_on_filled_nopartial_exch` | `(5, -502.5, 1.005, 1)` | FAIL `(10,-1005,2.01,2)` | FAIL `(10,-1005,2.01,2)` | **PASS** |
| `regr_modify_after_partial_fill` | `(5, -500, 0.5, 1)` | FAIL `(0,0,0,0)` | **REGRESSION `(10,-1000,1,2)`** | **PASS** |
| `regr_cancel_fill_race_after_partial` | `(20, -2000, 2, 2)` | FAIL `(15,-1500,1.5,1)` | **REGRESSION `(25,-2500,2.5,3)`** | **PASS** |
| `regr_multi_asset_0_partial_cancel` | `(5, -500, 0.5, 1)` | FAIL `(0,0,0,0)` | PASS | **PASS** |
| `regr_multi_asset_1_two_level_sweep` | `(12, -1209.5, 2.419, 2)` | FAIL `(7,-707,1.414,1)` | FAIL `(7,-707,1.414,1)` | **PASS** |
| Upstream `cargo test --lib` | `22 passed, 0 failed` | **22/22 PASS** | — | **22/22 PASS** |

**Private candidate patch location:** `D:\Projetos\_artifacts\rift-bench\forensics\m44-phase-c\candidate_fix.patch` (not published or submitted upstream). Summary of minimal surgical changes:
1. `local.rs:102` & `l3_local.rs:282`: guard `apply_fill(&order)` with `order.req != Status::Rejected && (order.status == Status::Filled || order.status == Status::PartiallyFilled) && order.exec_qty > 0.0`.
2. `partialfillexchange.rs:ack_new`: emit intermediate `self.order_e2l.respond(order.clone())` whenever a level sweep leaves `order.status == Status::PartiallyFilled`, and zero `order.exec_qty = 0.0` before emitting `Status::Expired` on IOC/Market tails.
3. `partialfillexchange.rs:{ack_cancel, ack_modify}`: zero `order.exec_qty = 0.0` (and `exch_order.exec_qty = 0.0` on in-place modify) so non-fill control responses never carry stale `exec_qty`.

---

## 5. Phase D — Version Regression Analysis (PyPI `2.0.0` – `2.4.4`)

Executed `standalone_repro.py` in isolated Python 3.12 environments across 8 representative PyPI releases (`D:\Projetos\_artifacts\rift-bench\forensics\m44-phase-d\`):

| PyPI Release | Clean Controls (3) | `DISC-HFT-01` (partial-fill omission) | `DISC-HFT-02` (multi-level sweep / IOC) | `DISC-HFT-03` (cancel-on-filled 2x count) |
| --- | :---: | --- | --- | --- |
| `2.0.0` | 3/3 OK | **AFFECTED** (plus order deleted on 1st partial) | Earlier TIF bug (`obs=0, status=NONE`) | **UNAFFECTED** (`obs=5`, OK) |
| `2.1.0` | 3/3 OK | **AFFECTED** (plus order deleted on 1st partial) | Earlier TIF bug (`obs=0, status=NONE`) | **UNAFFECTED** (`obs=5`, OK) |
| `2.1.1` | 3/3 OK | **AFFECTED** (plus order deleted on 1st partial) | **AFFECTED** (`7/12`, `0/5`, `7/12`) | **AFFECTED** (`10/5` on both exchanges) |
| `2.2.0` | 3/3 OK | **AFFECTED** (plus order deleted on 1st partial) | **AFFECTED** (`7/12`, `0/5`, `7/12`) | **AFFECTED** (`10/5` on both exchanges) |
| `2.3.0` | 3/3 OK | **AFFECTED** (plus order deleted on 1st partial) | **AFFECTED** (`7/12`, `0/5`, `7/12`) | **AFFECTED** (`10/5` on both exchanges) |
| `2.4.0` | 3/3 OK | **AFFECTED** (plus order deleted on 1st partial) | **AFFECTED** (`7/12`, `0/5`, `7/12`) | **AFFECTED** (`10/5` on both exchanges) |
| `2.4.1` | 3/3 OK | **AFFECTED** (commit `c60d774` fixed deletion; `local.rs` still drops partials: `0/5`, `10/20`) | **AFFECTED** (`7/12`, `0/5`, `7/12`) | **AFFECTED** (`10/5` on both exchanges) |
| `2.4.4` *(latest)* | 3/3 OK | **AFFECTED** (`0/5`, `0/-5`, `10/20`) | **AFFECTED** (`7/12`, `0/5`, `7/12`) | **AFFECTED** (`10/5` on both exchanges) |

- **Untested / unknown intervals:** Pre-2.0 pure-Numba Python releases (`1.x`), `2.0.0rc1`, and patch releases `2.4.2`/`2.4.3` were not individually executed (git history shows no changes to `local.rs:102` or `partialfillexchange.rs:ack_new` between `2.4.1` and `2.4.4`). Upstream `master` (`5f3ec40`) retains the unmodified `local.rs:102` and `partialfillexchange.rs:ack_new` conditions by E2 source inspection.
- **Limitations of candidate patch:** Validated on L2 `HashMapMarketDepth` (`PartialFillExchange` and `NoPartialFillExchange`) in Rust; live trading connectors (`live/bot.rs`) and L3 partial-fill extensions (currently unsupported in upstream `L3NoPartialFillExchange`) were not exercised in live execution.
