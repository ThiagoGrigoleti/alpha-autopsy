# ADR 0008: M6 Alpha Integrity, Paired Controlled Interventions & Reliability Envelopes

- **Status:** Accepted (Research Instrument — Production `src/rift/` Zero-Dependency Core Unchanged)
- **Date:** 2026-12-14
- **Branch:** `feat/RIFT-M6-alpha-integrity`
- **Extends:** [ADR 0007](0007-m5-microtrace-experimental-architecture.md)

---

## Context

M1–M5 established exact-rational accounting verification (`Capture v1`), cryptographic campaign integrity, bounded/SMT formal assurance, native engine forensics (`HftBacktest 2.4.4`, `NautilusTrader 1.231.0`, `Backtrader 1.9.78.123`), and experimental temporal-causality & microstructure verification (`MicroTrace v1-experimental`).

Revisiting `docs/PHASE_0.md`, the original Sprint 3–4 hypotheses — paired nominal vs delayed-observation experiments (`0, 50, 250, 500 ms`), aligned decision divergence, and sensitivity of simulated alpha to execution/regime assumptions — were previously premature because the accounting and causality foundation did not yet exist. With M1–M5 validated, those hypotheses are now scientifically testable *without* resurrecting superseded product features (hosted dashboards, live trading, or strategy optimization).

---

## Decisions

### 1. Research Instrument Scope (Optimize for Truth, Not Profitability)
- Build `experiments/m6_alpha_integrity/` strictly outside `src/rift/`, preserving `pyproject.toml` (`dependencies = []`) and 100% backward compatibility with M1–M5.
- Every strategy policy is a **frozen, deterministic scientific instrument** (no parameter tuning on evaluation data, no black-box neural networks, no live trading).
- Every experiment binds input market seed, policy identifier, frozen parameters, intervention specification, and code digest into a cryptographic scenario identity.

### 2. Paired Controlled Interventions (Common Random Numbers)
- Compare a **nominal** run against a **perturbed** counterpart sharing the exact same underlying market truth stream (`Common Random Numbers`), varying only the explicitly declared intervention across 4 families:
  1. **Information interventions** (feed latency, stale signals, bar-close leakage, dropped/out-of-order observations).
  2. **Execution interventions** (order-entry/cancel latency, queue position, fill probability, slippage, fees/rebates, tick/lot rounding).
  3. **Market-regime interventions** (spread widening, depth thinning, volatility scaling, adverse selection, bursty order flow).
  4. **Simulator interventions** (real native HftBacktest defects `DISC-HFT-01/02/03`, controlled synthetic accounting faults, engine configuration contrasts such as Nautilus `liquidity_consumption`).
- Never conflate native simulator defects, synthetic injected faults, and legitimate model contrasts under a single label.

### 3. Accounting Identities vs. Statistical Attribution & Residuals
- Separate **exact accounting identities** (`net_pnl == gross_pnl - fees`, `gross_pnl == spread_capture + inventory_mtm + adverse_selection_cost + execution_slippage + residual`) from **paired causal intervention effects** (`Delta(I_A)`, `Delta(I_B)`, and **interaction term** `Interaction(A, B) = Delta(A+B) - Delta(A) - Delta(B)`).
- Always report unexplained residuals explicitly rather than forcing outcomes into predefined buckets.

### 4. Reliability Envelopes & Honest Partial Identification
- Define a **Strategy Reliability Envelope** over a tested finite intervention grid: explicitly separating **verified tested grid points**, **interpolated/estimated points** (never claimed as verified), **untested regions**, and **unsupported semantics**.
- Report break-even thresholds, worst-case observed outcomes, and ranking reversals across policies.

### 5. Post-Hoc Ledger Reconstruction vs. Counterfactual Rerun (M6.6)
- For native simulator defects (`HftBacktest` `DISC-HFT-01/02/03`), explicitly distinguish:
  1. **Original native reported metrics** (distorted by the bug),
  2. **Post-hoc reconstructed accounting** (correcting the ledger for the *recorded* fills), and
  3. **Counterfactual patched rerun** (re-running an inventory-dependent strategy with corrected inventory feedback, where decisions themselves diverge!).

---

## Consequences

- **Positive:** Directly tests how fragile simulated alpha is to information, execution, regime, and simulator-defect assumptions; produces falsifiable adversarial alpha-integrity challenges and static offline HTML researcher reports.
- **Limitations:** Synthetic workloads measure internal sensitivity and simulator/assumption fragility — they never establish real-world investment profitability.
