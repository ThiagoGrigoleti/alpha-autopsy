# Competitor Matrix

**Status:** Week 1 review in progress. HftBacktest, TickChaos, and NautilusTrader have completed technical audits. ABIDES and QuantReplay have initial source triage. The Sprint 1 gate requires at least ten evidence records that satisfy acceptance.

| Candidate | Area to investigate |
| --- | --- |
| HftBacktest | Historical replay, fill, queue, and latency assumptions |
| TickChaos | Feed perturbations and scenario reproducibility |
| NautilusTrader | Event semantics, backtest parity, and simulator integration |
| ABIDES | Simulated agents, exchange behavior, and latency |
| QuantReplay | Matching, replay, and supported inputs |
| LOB-Bench | Benchmark design and statistical comparisons |
| Qlib | Research workflow and evaluation protocols |
| LEAN | Backtest semantics and engine interfaces |
| Backtest Guard | Research validation and audit capabilities |
| QuantBacktest | Backtest scope, experiment setup, and reporting |

Consider LOB-Impact, alphaOS, and concrete metamorphic testing projects as additional candidates. For each reviewed candidate, cite the implementation or technical documentation and verify its license. Record which behavior was exercised and the result. Distinguish documented features, examples that require custom code, and unverified claims.

| Candidate and version | License | Adapter contract | Declarative interventions | Cross-engine comparison | Policy ranking stability | Reliability envelope | Evidence, test status, and date |
| --- | --- | --- | --- | --- | --- | --- | --- |
| HftBacktest `2.4.4` / Rust `0.9.4`, `a244a14` | MIT | **E2** Python event arrays and configurable replay and execution. **E3** isolated L2/L3 examples. | **E3** native fixed feed delay. Custom local event rewrites reproduce dropped, reordered, and altered observations. A campaign schema was not located. | A cross-engine experiment runner was not located in the reviewed release. | **E2** parameter sweeps, order-latency comparisons, and single-run stats. A standard paired decision or ranking comparison was not located. | A report applying experimental controls and reliability constraints across scenarios was not located. | 2026-11-19. Synthetic local probes and the #316 reproduction on `2.3.0` and `2.4.4`. [Audit and evidence rubric](../competitive/hftbacktest-audit.md) |
| TickChaos `0.1.0` source, `6288bbb` | MIT | **E2** UDP proxy and Rust `Flow` / `PacketTransport` interfaces. **E3** loopback and in-memory probes. | **E3** ordered TOML scenarios, probabilistic and sequence-aware loss, duplicate and delay effects. Seed-only replay fails when the rate limiter sees different arrival intervals. | A cross-engine runner was not located in the pinned source. | **E2** direct versus proxied transport metrics. **E3** paired policy decisions and a freshness guard using the external audit harness. | The pinned shutdown report contains seed, uptime, and aggregate transport counters. A policy reliability envelope was not located. | 2026-11-19. 119 upstream tests passed, one ignored, plus three audit probes passed. [Audit and reproduction](../competitive/tickchaos-audit.md) |
| NautilusTrader `1.231.0`, `27a8e54` | LGPL-3.0-or-later | **E3** native batch node, typed strategy data, and simulated fill/risk events. | **E3** delayed custom observations against fixed native quotes. The probe supplies the pairing and guard rule. | **E3** execution accounting invariant passed in an L2 fixture. Matching equivalence and a portable runner are unverified. | **E3** paired decision and risk changes through hooks. Native reports expose events and statistics. | Portable decision alignment, control verdicts, and semantics-aware cross-engine provenance remain unverified. | 2026-11-19. Four local probes passed and repeated across fresh processes. [Audit and comparison](../competitive/nautilustrader-audit.md) |

**Triage order.** ABIDES is a candidate for agent-based counterfactuals. QuantReplay is a candidate for external protocol and matching conformance. [Pinned triage sources](../competitive/tickchaos-audit.md#initial-triage-for-the-next-deep-audit)

Review at least ten concrete candidates. Reassess the design if a tool already integrates the same adapter, intervention, differential testing, ranking, and envelope workflow.
