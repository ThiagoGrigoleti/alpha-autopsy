# Competitor Matrix

**Status:** Week 1 review pending. Each capability assessment requires a primary source and a reviewed version or commit.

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

Review at least ten concrete candidates. Reassess the design if a tool already integrates the same adapter, intervention, differential testing, ranking, and envelope workflow.
