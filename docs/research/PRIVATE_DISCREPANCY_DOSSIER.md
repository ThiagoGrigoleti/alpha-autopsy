# Private Native Discrepancy Dossier (Track I, M3.4)

> **CONFIDENTIAL RESEARCH ARTIFACT — DO NOT PUBLISH OR DISCLOSE EXTERNALLY WITHOUT EXPLICIT OWNER AUTHORIZATION.**

**Inspection date:** 2026-12-14 (Windows 11 x64, CPython 3.12.13, isolated pinned interpreters).
**Latest PyPI versions verified on 2026-12-14:** `hftbacktest==2.4.4`, `nautilus-trader==1.231.0`, `backtrader==1.9.78.123` (all pinned versions remain the latest PyPI releases; historical CE-01/CE-02/CE-03 evidence was never modified).

---

## Executive Summary of Scientific Classifications

| ID | Engine & Version | Classification | Verdict Summary |
| --- | --- | --- | --- |
| `DISC-HFT-01` | HftBacktest `2.4.4` | **Native Engine Defect** (extended scope of upstream #316) | Independently verified across BUY partial-cancel, **SELL (short) partial-cancel**, and **multi-partial-then-full-fill** (permanent loss of all prior partial chunks even after reaching `FILLED`). Clean full-fill short & maker-rebate controls reconcile with 0 findings. Live native DDmin reduced an 8-command scenario to 3 minimal commands. |
| `OBS-NT-01` | NautilusTrader `1.231.0` | **Adapter / Capture Pitfall (NOT a native engine defect)** | Under `OmsType.NETTING`, position cycles archive into `cache.position_snapshots()` and reset `cache.positions()[0].realized_pnl`. Legacy `sum(cache.positions())` drops prior PnL on reversals/reopens, whereas `portfolio.realized_pnl(inst.id)` reconciles 100% exactly across 7 adversarial controls. `MARGIN` accounts settle realized PnL in `balance_total` rather than spot cash notional (`gross_flow` unavailable). |
| `OBS-NT-02` | NautilusTrader `1.231.0` | **Capture Reproducibility Boundary** | `cache.position_snapshots()[i].id` embeds a fresh random UUID4 on every run despite `FillModel(random_seed=7)` and `PYTHONHASHSEED=0`; Capture v1 `records` remain 100% byte-identical across isolated processes. |
| `CTRL-BT-01` | Backtrader `1.9.78.123` | **Negative Defect Result (All Controls PASS)** | All 5 new adversarial probes (`short_round_trip`, `single_order_reversal_long_to_short`, `multi_partial_reversal` with `FixedSize(2)` filler crossing zero, `zero_commission_round_trip`, `margin_rejection`) reconciled with 0 findings and byte-identical 2-process repeatability. |

---

## Dossier Entry 1 — `DISC-HFT-01`: HftBacktest `2.4.4` Partial-Fill Local Accounting Omission (Extended Geometries)

1. **Reproducible native experiment:**
   `experiments/m3_native/probe_hftbacktest.py` executed via `experiments/m3_native/run_matrix.py` in isolated Python 3.12 (`hftbacktest==2.4.4`, `numpy==2.2.6`, `numba==0.68.1`, `llvmlite==0.50.0`). Artifacts retained in `D:\Projetos\_artifacts\rift-bench\native-runs\m34-native-campaign-v3\`.
2. **Expected invariants:**
   - `INV-ACC-01` (signed position conservation): $q_k = \sum s_j v_j$.
   - `INV-ACC-02` (gross cash flow conservation): $F_k = -M \sum s_j v_j p_j$.
   - `INV-ACC-03` (fee accumulation): $\Phi_k = \sum \phi_j$.
3. **Native observations & independent calculations:**
   - **`buy_partial_cancel_repro`** (reproducing #316): Buy 20 @ 100.0, partial fill 5 @ 100.0 (`maker=0.001`), cancel remaining 15.
     - Independent oracle expected: `position=5`, `gross_flow=-500`, `fees=0.5`, `orders["1"]={CANCELED, executed=5}`.
     - HftBacktest `state_values(0)` observed: `position=0.0`, `gross_flow=0.0`, `fees=0.0`, `orders["1"]={CANCELED, executed=5}` (**3 findings, FAIL**).
   - **`sell_short_partial_cancel`** (*new short-side confirmation*): Sell 20 @ 100.5 behind 10 ask depth; 15-unit buy trade fills 5 @ 100.5 (`maker=0.001`), cancel remaining 15.
     - Independent oracle expected: `position=-5`, `gross_flow=+502.5` (`1005/2`), `fees=0.5025` (`201/400`), `orders["1"]={CANCELED, executed=5}`.
     - HftBacktest `state_values(0)` observed: `position=0.0`, `gross_flow=0.0`, `fees=0.0`, `orders["1"]={CANCELED, executed=5}` (**3 findings, FAIL**).
   - **`multi_partial_then_full_fill`** (*new multi-partial completion confirmation, zero coalescence*): Buy 20 @ 100.0; sell trade 15 @ t=3000ms fills 5 (`leaves=15`); sell trade 5 @ t=4000ms fills 5 (`leaves=10`); crossing ask 10 @ t=5000ms completes final 10 (`leaves=0`, `FILLED`).
     - Checkpoint `after_partial_1` (t=3500ms): expected `pos=5, flow=-500, fee=0.5`; observed `0.0 / 0.0 / 0.0`.
     - Checkpoint `after_partial_2` (t=4500ms): expected `pos=10, flow=-1000, fee=1.0`; observed `0.0 / 0.0 / 0.0`.
     - Checkpoint `after_full` (t=6000ms, order `FILLED`): expected `pos=20, flow=-2000, fee=2.0`; observed `pos=10.0, flow=-1000.0, fee=1.0` (**9 findings across 3 checkpoints, FAIL**). Both prior non-coalesced partial fills (5 + 5 = 10 units) are permanently lost from local position, cash balance, and fees even after the order reaches `FILLED`!
4. **Controls ruling out adapter/configuration error:**
   - `full_fill_short_control` (Sell 5 @ 100.5 filled completely in one trade): observed `position=-5.0`, `gross_flow=502.5`, `fees=0.5025` — **0 findings** (`INCONCLUSIVE` solely due to unavailable native `realized_gross`/`realized_net`).
   - `maker_rebate_full_fill_control` (Buy 5 @ 100.0 with negative maker rebate `-0.0005` filled completely): observed `position=5.0`, `gross_flow=-500.0`, `fees=-0.25` — **0 findings** (`INCONCLUSIVE` solely due to unavailable PnL).
5. **Explicit capture qualification:**
   Every response sample was verified for `filled == last_qty`, `state in {PARTIAL, FILLED}`, and exact latency receipt matching (`latency[1] == exch_timestamp` and `latency[2] == now`). `coverage == []` on all 5 scenarios; `realized_gross` and `realized_net` remain explicitly listed in `unavailable` (never fabricated).
6. **Repeated execution:**
   Two fresh isolated Python 3.12 processes (`PYTHONHASHSEED=0`) produced byte-identical captures (`repeat=True`, SHA-256 `1c97bdb9d8156a89f7ef1280001883070fd40e7a922f8529d5204f6c1f508df1`).
7. **Minimized native reproduction (live executable DDmin):**
   Starting from an 8-command, 4-order, 3-checkpoint, 14-record HftBacktest scenario containing 3 distractor full-fill crossing orders, `minimize_native_commands` executed 10 real HftBacktest subprocess runs and isolated the minimal 3-command native reproduction (62.5% command reduction, 57.1% record reduction):
   `[[2000, "buy", "1", 20, 100.0], [4000, "cancel", "1"], [5000, "checkpoint", "after_bug"]]`.
8. **Alternative explanations considered:**
   Consistent with the E2 Rust source root cause already audited in `docs/competitive/hftbacktest-audit.md` (`local.rs` updates local `state` only when `order.status == Status::Filled`, using only the final chunk `order.exec_qty`, ignoring all prior `Status::PartiallyFilled` chunks). Not a coalescence artifact (every partial fill occurred 1000ms apart with verified non-coalesced receipt tuples).
9. **Version-specific conclusion:**
   Confirmed native engine defect in `hftbacktest==2.4.4` (latest PyPI release as of 2026-12-14) affecting L2 `PartialFillExchange` on both BUY and SELL partial cancellations and multi-partial completions.

---

## Dossier Entry 2 — `OBS-NT-01` & `OBS-NT-02`: NautilusTrader `1.231.0` `NETTING` Reversal & Reopen Investigation

1. **Initial adversarial anomaly observed:**
   When running `margin_long_to_short_reversal` (Buy 3 @ 100, Sell 5 @ 110 reversing `+3 -> -2`, Buy 2 @ 105 flattening) using the legacy CE-02 collector pattern `sum(pos.realized_pnl for pos in self.cache.positions())`, RIFT-Bench immediately flagged **6 FAIL findings**: observed `realized_net = -0.44` vs expected `28.30` after reversal, and `9.14` vs expected `37.88` after flattening, plus `gross_flow = 0.0` vs `-300` on `MARGIN`.
2. **Root-cause investigation (alternative explanations & adapter audit):**
   A direct diagnostic against `nautilus-trader==1.231.0` inspected `account.balance_total`, `portfolio.realized_pnl(inst.id)`, `cache.positions()`, and `cache.position_snapshots()`:
   - `portfolio.realized_pnl(inst.id)` returned `-0.60`, `+28.30`, `+37.88` — matching Capture v1 `realized_net` **identically**!
   - `account.balance_total` moved `1,000,000.00 -> 999,999.40 -> 1,000,028.30 -> 1,000,037.88`, proving NautilusTrader's own engine accounting is **100% consistent**!
   - Under `OmsType.NETTING`, NautilusTrader recycles the single `PositionId` (`SYNTHUSDT.SIM-ProbeStrategy-000`), archives the closed position cycle (`+28.74`) into `cache.position_snapshots()`, and resets `cache.positions()[0].realized_pnl` to the active cycle (`-0.44`, later `9.14`).
   - Additionally, on `AccountType.MARGIN`, `balance_total` settles realized PnL and fees (not full spot purchase notional), so deriving `gross_flow` from `balance_total - starting_cash + fees` is only valid on `AccountType.CASH`.
3. **Verification after fixing adapter observation (`probe_nautilus.py` v3):**
   - `two_round_trips_cash_netting_cycle` (`CASH` + `NETTING`, 2 consecutive cycles archiving 1 position snapshot): **PASS** (0 findings across all 4 checkpoints and all 6 fields!).
   - `multi_partial_cancel` (3 fills across 3 L2 ask levels + cancel): **PASS**.
   - `interleaved_two_orders`: **PASS**.
   - `maker_rebate_round_trip` (negative maker fee `-0.0005` rebate): **PASS** (negative commission reconciled cleanly across fills, account balance, and portfolio realized PnL!).
   - `zero_fee_round_trip`: **PASS**.
   - `margin_long_to_short_reversal` & `margin_short_round_trip` (honestly omitting `gross_flow`): **0 findings** (`INCONCLUSIVE` strictly on `unavailable=['gross_flow']`).
4. **Reproducibility boundary (`OBS-NT-02`):**
   Two-process comparison revealed that `cache.position_snapshots()[i].id` appends a fresh random UUID4 on every run (`SYNTHUSDT.SIM-ProbeStrategy-000-<uuid4>`), even with `FillModel(random_seed=7)` and `PYTHONHASHSEED=0`. Capture v1 execution `records` remain 100% byte-identical across isolated processes.
5. **Version-specific conclusion:**
   **No native accounting defect discovered in NautilusTrader `1.231.0`** across the 7 tested scenarios. RIFT-Bench caught a real adapter pitfall (`cache.positions()` omitting archived `NETTING` snapshots) and documented an engine metadata non-determinism boundary (`PositionSnapshot.id` UUID4).

---

## Dossier Entry 3 — `CTRL-BT-01`: Backtrader `1.9.78.123` Extended Adversarial Controls

1. **Tested scenarios:**
   `short_round_trip`, `single_order_reversal_long_to_short` (`+2 -> -3 -> 0`), `multi_partial_reversal` (`FixedSize(2)` filler crossing zero across 3 bars), `zero_commission_round_trip`, and `margin_rejection` (insufficient cash triggering native `Margin` status mapped to `REJECTED`).
2. **Result:**
   **5/5 PASS**, 0 findings, byte-identical two-process repeatability (`repeat=True`), all 6 checkpoint fields reconciled against exact rational average-cost expectations.
3. **Version-specific conclusion:**
   **No native accounting defect discovered in Backtrader `1.9.78.123`** within the tested daily bar stocklike configuration.
