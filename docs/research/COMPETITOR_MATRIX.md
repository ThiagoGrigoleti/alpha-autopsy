# Competitor Matrix

**Status:** Week 1 review in progress. HftBacktest has a technical evidence record. Review at least nine more candidates before the Sprint 1 gate.

| Candidate | Area to investigate |
| --- | --- |
| HftBacktest | Historical replay, fill, queue, and latency assumptions |
| NautilusTrader | Event semantics, backtest parity, and simulator integration |
| QuantReplay | Matching, replay, and supported inputs |
| ABIDES | Simulated agents, exchange behavior, and latency |
| TickChaos | Feed perturbations and scenario reproducibility |
| LOB-Bench | Benchmark design and statistical comparisons |
| Qlib | Research workflow and evaluation protocols |
| LEAN | Backtest semantics and engine interfaces |
| Backtest Guard | Research validation and audit capabilities |
| QuantBacktest | Backtest scope, experiment setup, and reporting |

Consider LOB-Impact, alphaOS, and concrete metamorphic testing projects as additional candidates. For each reviewed candidate, cite the implementation or technical documentation and verify its license. Record which behavior was exercised and the result. Distinguish documented features, examples that require custom code, and unverified claims.

| Candidate and version | License | Adapter contract | Declarative interventions | Cross-engine comparison | Policy ranking stability | Reliability envelope | Evidence, test status, and date |
| --- | --- | --- | --- | --- | --- | --- | --- |
| HftBacktest `2.4.4` / Rust `0.9.4`, `a244a14` | MIT | **E2** Python event arrays and configurable replay and execution. **E3** isolated L2/L3 examples. | **E3** native fixed feed delay. Custom local event rewrites reproduce dropped, reordered, and altered observations. A campaign schema was not located. | A cross-engine experiment runner was not located in the reviewed release. | **E2** parameter sweeps, order-latency comparisons, and single-run stats. A standard paired decision or ranking comparison was not located. | A report applying experimental controls and reliability constraints across scenarios was not located. | 2026-11-19. Synthetic local probes and the #316 reproduction on `2.3.0` and `2.4.4`. [Audit and evidence rubric](../competitive/hftbacktest-audit.md) |

Review at least ten concrete candidates. Reassess the design if a tool already integrates the same adapter, intervention, differential testing, ranking, and envelope workflow.
