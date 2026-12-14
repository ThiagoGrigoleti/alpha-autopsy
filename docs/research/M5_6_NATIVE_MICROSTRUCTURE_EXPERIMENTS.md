# M5.6 — Controlled Native Engine Microstructure & Latency Experiments

- **Engines (isolated external virtual environments):**
  - `HftBacktest 2.4.4` (`D:\Projetos\_artifacts\rift-bench\envs\hftbacktest`)
  - `NautilusTrader 1.231.0` (`D:\Projetos\_artifacts\rift-bench\envs\nautilus`)
- **Orchestrator:** `experiments/m5_microstructure/run_m56_native.py`
- **Artifacts:** `D:\Projetos\_artifacts\rift-bench\m5\m56-native\` (`hftbacktest_run{1,2}.json`, `nautilustrader_run{1,2}.json`, `m56_native_summary.json`, `manifest.json`)
- **Cross-process determinism:** **100% byte-identical** across 2 fresh processes per engine (`hftbacktest`: `cross_process_identical=True`; `nautilustrader`: `cross_process_identical=True`).

---

## 1. Results Matrix (12 Unique Native Scenarios / 24 Native Executions)

| Engine | Scenario | MicroTrace Verdict | Findings | Abstentions | Scientific Triage & Interpretation |
| :--- | :--- | :---: | :---: | :---: | :--- |
| `HftBacktest 2.4.4` | `hft_const_latency_clean` | `INCONCLUSIVE` | `0` | `3` | **Expected Replay Abstention:** `0` causal/limit/order defects; abstains strictly on `INV-MKT-06` (`immutable_replay` / unknown hidden liquidity). |
| `HftBacktest 2.4.4` | `hft_variable_feed_delay_clean` | `INCONCLUSIVE` | `0` | `1` | **Expected Replay Abstention:** variable feed delay (`1ms -> 5ms -> 2ms`) respects `INV-CAUS-01/02/03`; abstains on `INV-MKT-06`. |
| `HftBacktest 2.4.4` | `hft_ioc_partial_and_expire` | `INCONCLUSIVE` | `0` | `2` | **Known Native Accounting Defect (`DISC-HFT-02`)** observed in raw native state (`final_trading_volume = 0` on IOC partial against depth 5); MicroTrace sees zero reported fills and abstains on unobservable replay depth. |
| `HftBacktest 2.4.4` | `hft_fok_insufficient_depth_rejected` | `INCONCLUSIVE` | `0` | `2` | **Clean FOK Rejection:** `final_trading_volume = 0` when FOK qty `10 > 5`; `0` causal/execution findings. |
| `HftBacktest 2.4.4` | `hft_multilevel_sweep` | `INCONCLUSIVE` | `0` | `3` | **Known Native Accounting Defect (`DISC-HFT-02`)** in raw native state (`final_position = 7` instead of `12` across levels `101`/`102`); `0` causal/limit violations in emitted trace. |
| `HftBacktest 2.4.4` | `hft_cancel_race_delayed_ack` | `INCONCLUSIVE` | `0` | `1` | **Clean Cancel Race:** `0` causal/book violations after fixing initial synthetic feed book-crossing caught by MicroTrace `INV-MKT-01`. |
| `NautilusTrader 1.231.0` | `nt_const_latency_consumable_clean` | **`PASS`** | `0` | `0` | **Qualified PASS:** `liquidity_consumption=True` enables `consumable_shared`; all causal, book, limit, and depth invariants pass. |
| `NautilusTrader 1.231.0` | `nt_consumable_depletion_two_takers_clean` | **`PASS`** | `0` | `0` | **Qualified PASS:** two taker buys of `6` each against displayed ask `10` under `liquidity_consumption=True` respect `INV-MKT-06` (`6 + 4 = 10` filled, `2` rests). |
| `NautilusTrader 1.231.0` | `nt_immutable_replay_two_takers_ambiguous` | **`INCONCLUSIVE`** | `0` | `2` | **Expected Replay Contrast (No False FAIL):** under default `liquidity_consumption=False`, Nautilus fills BOTH orders (`12 > 10`). Declared `immutable_replay` abstains cleanly (`0` findings) instead of raising a false defect! |
| `NautilusTrader 1.231.0` | `nt_fok_insufficient_depth_rejected` | **`PASS`** | `0` | `0` | **Qualified PASS:** FOK order (`8 > 5`) rejected with `0` fills (`INV-MKT-05` satisfied). |
| `NautilusTrader 1.231.0` | `nt_post_only_crossing_rejected` | **`PASS`** | `0` | `0` | **Qualified PASS:** crossing `post_only=True` limit order rejected with `0` taker fills (`INV-MKT-05` satisfied). |
| `NautilusTrader 1.231.0` | `nt_ioc_partial_fill_clean` | `FAIL` *(Model Contrast)* | `1` | `0` | **Model Contrast (Not a Native Defect):** see Section 2 below — NautilusTrader's event-driven inflight command queue wakes at the next data tick (`42 ms`) rather than `t_submit + min_entry` (`14 ms`), filling `5` and canceling `3` atomically at `42 ms`. |

---

## 2. Key Architectural Model Contrasts Observed Empirically

1. **Inflight Latency Queue Semantics (`HftBacktest` vs. `NautilusTrader`):**
   - `HftBacktest 2.4.4` schedules order arrivals and responses on a continuous-time internal priority queue (`t_submit + entry_lat_ns`), independent of market-data tick spacing, and preserves distinct `exch_ts` vs `local_ts` timestamps.
   - `NautilusTrader 1.231.0` processes inflight `LatencyModel` commands on the next market-data/timer clock wake-up (`42 ms` here, `>= 12 ms + 2 ms`), stamping `OrderFilled.ts_event == OrderFilled.ts_init == OrderCanceled.ts_event == 42 ms`. This is a legitimate simulator architecture difference — **not** an execution defect — and demonstrates why adapters must never synthesize unobservable `order_arrive` timestamps when a simulator does not emit an explicit venue-arrival event.
2. **Replay vs. Consumable Liquidity (`liquidity_consumption`):**
   - Toggling `liquidity_consumption=False` vs `True` in NautilusTrader directly validated MicroTrace's `INV-MKT-06` observability gate: `nt_immutable_replay_two_takers_ambiguous` cleanly abstained (`INCONCLUSIVE`, `0` findings) while `nt_consumable_depletion_two_takers_clean` achieved a full qualified `PASS`.
