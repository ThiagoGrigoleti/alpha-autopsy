# RIFT-Bench M5 Research Proposal — Market Microstructure & Execution Integrity

- **Status:** Exploratory Research Proposal (Stretch Objective; **zero changes** to production `src/rift/` Capture v1 contract)
- **Prerequisite:** M4 Scientific Assurance gates validated (`feat/RIFT-M4-scientific-assurance`)
- **Exploratory Prototype:** `experiments/m5_microstructure/prototype_microstructure_checker.py`

---

## 1. Concrete Scientific Question

> *Can an offline, exact-rational conformance verifier detect market-microstructure and execution-integrity violations — specifically crossed order books, limit-price execution breaches, displayed top-of-book over-depletion, look-ahead quote leakage, and observation-vs-execution clock inversions — strictly from independently observable L2 top-of-book snapshots, order submissions, and fill records, while failing closed (`INCONCLUSIVE`) whenever hidden/iceberg liquidity or missing L2 context prevents conclusive attribution?*

M1–M4 deliberately isolated **post-fill accounting** and **order-lifecycle FSM conformance** so that verifier verdicts remained independent of each simulator's internal matching physics. Extending toward microstructure introduces an epistemological risk: if a verifier re-implements a matching engine, it conflates *model choice* (queue-position heuristic, pro-rata vs FIFO, latency model) with *conformance bugs*. M5 therefore restricts itself strictly to **matching-model-independent necessary conditions** grounded in observable evidence.

---

## 2. Related Work Grounding

- **Formal venue & auction verification:** Passmore & Ignatovich (*CADE-26*, 2017) formalized Imandra/FIX matching rules for a single venue; Sarswat, Singh & Garg (*LPAR* 2020 / *JAR* 2025) mechanized Coq proofs of double-auction matching invariants (price-time priority, no self-trade, quantity conservation). M5 adapts those venue-side invariants to *offline black-box audit of heterogeneous backtesters* without requiring access to simulator source code.
- **Limit order book & agent-based simulation:** Gould et al. (*Quantitative Finance*, 2013) systematized empirical LOB dynamics; Byrd, Hybinette & Balch (*ACM SIGSIM-PADS*, 2020, ABIDES) highlighted network latency and observation-clock fidelity; Nagy et al. (*LOB-Bench*, 2025) benchmarked generative LOB realism statistically rather than checking hard logical invariants.
- **Backtest leakage & scientific validity:** Bailey, Borwein, López de Prado & Zhu (*Journal of Computational Finance*, 2016) documented look-ahead and selection bias in quantitative backtests. M5 operationalizes *trace-level causal look-ahead detection* (`INV-MKT-04/05`).

---

## 3. Proposed Independent Microstructure Invariants (`MicroTrace v0-draft`)

| Invariant ID | Formal Condition | Independently Observable Evidence | Fail-Closed Abstention Condition (`INCONCLUSIVE`) |
| :---: | :--- | :--- | :--- |
| **`INV-MKT-01`** | At every L2 snapshot, `best_bid < best_ask` and `bid_qty >= 0`, `ask_qty >= 0` | `l2_top` record (`best_bid`, `best_ask`, `bid_qty`, `ask_qty`) | Uncrossed auction/crossing phases explicitly tagged `market_state != "CONTINUOUS"` |
| **`INV-MKT-02`** | For `LIMIT` orders: `side == +1 => fill.price <= limit_price`; `side == -1 => fill.price >= limit_price` | `submit` (`order_type`, `limit_price`, `side`) + `fill` (`price`) | Non-limit / stop-market / pegged orders whose effective limit is dynamic |
| **`INV-MKT-03`** | Cumulative taker volume executing at top-of-book price between consecutive L2 updates cannot exceed displayed top-of-book depth | `l2_top` + `fill` (`liquidity == "taker"`, `price`, `qty`) | `hidden_liquidity_possible == true`, dark midpoint fills, or missing prior `l2_top` quote |
| **`INV-MKT-04`** | `fill.exec_ns >= order.submit_ns + min_order_latency_ns` and `order.signal_quote_event_ns <= order.submit_ns` | `submit` (`obs_ns`, optional `signal_quote_event_ns`), `fill` (`exec_ns`), declared `min_order_latency_ns` | Zero-latency idealized bar-mode runs declaring `min_order_latency_ns = 0` without quote IDs |
| **`INV-MKT-05`** | Every record satisfies `obs_ns >= exec_ns` and nondecreasing `obs_ns` | Dual-clock timestamps (`obs_ns`, `exec_ns`) on `l2_top`, `submit`, `fill` | Single-clock simulators that cannot separate venue event time from local receipt time |

---

## 4. Falsifiable Hypotheses & Controlled Prototype Experiment

- **H-M5-01:** Exact-rational evaluation of `INV-MKT-01..05` accepts clean maker, taker, and sequential partial-depletion scenarios with zero false positives.
- **H-M5-02:** All 7 injected microstructure defect classes (crossed book, BUY/SELL limit breach, top-of-book over-depletion, future-quote look-ahead, sub-latency fill, observation-before-execution clock inversion) produce deterministic `FAIL` verdicts with exact invariant attribution.
- **H-M5-03:** Ambiguous microstructure regimes (declared hidden/iceberg liquidity, missing L2 quote prior to taker fill) abstain cleanly as `INCONCLUSIVE` rather than emitting false `PASS` or false `FAIL`.
- **H-M5-04 (Future M5 Gate):** Applying `MicroTrace v1` to native `HftBacktest` (L2 + latency model) and `NautilusTrader` (L2 order book) will distinguish confirmed look-ahead / latency misconfigurations from benign queue-model differences without modifying core accounting verification.

### Controlled Prototype Outcome (`experiments/m5_microstructure/prototype_microstructure_checker.py`)

Executed on 12 controlled scenarios (`3` clean controls, `7` injected microstructure defects, `2` fail-closed abstentions):
- **Result:** **`12 / 12` matched (`100.0%`)**, `0` false positives, `0` false negatives, `2 / 2` exact `INCONCLUSIVE` abstentions.
- **Artifact:** `D:\Projetos\_artifacts\rift-bench\m5-microstructure\m5_prototype_results.json`.

---

## 5. Non-Expansion Guardrail

This proposal does **not** alter `src/rift/`, `Capture v1`, `rift verify`, or the M4 evaluation claims. Promoting `MicroTrace` into a versioned `Capture v2` module requires: (1) formalizing L2 queue-conservation bounds under partial book snapshots, (2) live native collector trials on `HftBacktest` and `NautilusTrader`, and (3) a dedicated M5 ADR approved by the owner.
