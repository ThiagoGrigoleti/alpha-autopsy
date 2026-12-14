# ADR 0007: MicroTrace v1-Experimental Architecture, Clock-Domain Separation & Conditional Observability

- **Status:** Accepted (Experimental Research Module — Production `src/rift/` Unchanged)
- **Date:** 2026-12-14
- **Branch:** `feat/RIFT-M5-microstructure-integrity`
- **Extends:** [ADR 0006](0006-m4-scientific-assurance-and-campaign-integrity.md)

---

## Context

The M5.0 adversarial audit (`docs/research/M5_0_PROTOTYPE_AUDIT.md`) confirmed 19/19 foundational weaknesses in the M4 exploratory microstructure prototype — including conflating exchange event time with local information availability (`W01`/`W01b`), assuming simulated taker orders consume immutable historical replay liquidity (`W09`), applying single-venue continuous uncrossed-book rules to auctions/consolidated feeds (`W10`/`W11`), and letting vacuous or unchecked traces return `PASS` (`W04`/`W05`/`W12`/`W14`/`W16`/`W17`).

Simultaneously, expanding the production `rift-bench` core wheel (`Capture v1`) before microstructure semantics stabilize would risk breaking backward compatibility and introducing premature assumptions into the zero-dependency accounting verifier.

---

## Decisions

### 1. Isolated Research Package Outside Production Core (`M5.9`)
- Keep `MicroTrace v1-experimental` (`schema = "rift.microtrace/1-experimental"`) strictly inside `experiments/m5_microstructure/microtrace/` with zero third-party runtime dependencies.
- Keep `src/rift/` (`Capture v1`, `rift verify/compare/minimize/campaign/verify-artifacts/report`) and `pyproject.toml` (`dependencies = []`) completely unmodified.
- Keep optional solver tooling (`z3-solver` for `queue_smt.py`) and native simulators (`HftBacktest`, `NautilusTrader`) in isolated external environments.

### 2. Partially Ordered Causal Event Graph & Explicit Clock Domains (`M5.2`, `M5.3`)
- Model traces as 24 strictly typed events partitioned across explicit `exchange` and `local` clock domains (no implicit timestamp defaulting).
- Represent information dependencies explicitly via `feed_rx`, `feature`, `decision`, and `order_submit` provenance links; check transitive availability and cycle freedom in the `local` clock domain so exchange event timestamps alone can never falsely certify information availability.
- Model cross-clock synchronization explicitly (`unsynchronized` vs `bounded_skew{max_skew_ns, offset_ns}` grounded in MiFID II RTS 25) alongside per-event uncertainty (`t_unc`). Same-clock local round-trip latency (`response_rx - order_submit >= min_entry + min_response`) remains verifiable even under `unsynchronized` clocks.

### 3. Conditional Invariants & Partial Identification for Queue State (`M5.4`, `M5.5`)
- Gate every microstructure invariant on explicitly declared venue semantics (`market_model`, `liquidity_state`, `book_data`, `book_scope`, `snapshot_consistency`, `hidden_liquidity`, `matching_priority`, `priority_loss_rule`, `post_only_semantics`, `ioc_fok_atomic_at_arrival`).
- Never assert displayed-depth conservation (`INV-MKT-06`) on `immutable_replay` or when hidden liquidity is possible (`INCONCLUSIVE`).
- Distinguish deterministic `L3_MBO` FIFO queue tracking (`INV-QUE-01`) from `L2_MBP` partial-identification interval bounds `[ahead_min, ahead_max]` (`INV-QUE-02`), optionally cross-checked with Z3 `QF_LRA` feasibility (`SAT_FEASIBLE` != proof of actual history; `UNSAT_IMPOSSIBLE` = proven impossibility).

### 4. Fail-Closed Verdict Lattice & Earliest Diagnostic Timeline
- Empty evidence, dangling references, or zero affirmatively checked invariants can never return `PASS` (`INCONCLUSIVE`).
- Malformed numerics/timestamps (`bool`, `float`, negative/zero order quantities) and out-of-scope order types/market states map strictly to `INCOMPARABLE`.
- Every verification report exposes `earliest_divergence` (ordered by finding > incompatibility > abstention) and `checked_invariants` coverage.

---

## Consequences

- **Positive:** Resolves all 19/19 M5.0 audit weaknesses with zero false positives on historical replay, auctions, consolidated feeds, and NautilusTrader's `liquidity_consumption` toggle; preserves 100% backward compatibility with M1–M4 and zero core wheel dependencies.
- **Trade-offs:** Strategies must emit explicit `decision` / `feed_rx` provenance to obtain a qualified `PASS` on `INV-CAUS-01`; uninstrumented black-box strategies rightly receive `INCONCLUSIVE` on look-ahead rather than an unjustified clean bill of health.
