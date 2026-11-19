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
| LOB-Impact | Impact benchmarks and simulator evaluation |
| Qlib | Research workflow and evaluation protocols |
| LEAN | Backtest semantics and engine interfaces |
| backtest-guard | Research validation and audit capabilities |
| alphaOS | Research verification and experiment lineage |
| Metamorphic testing libraries | Expected relations and differential comparisons |

For each verified candidate, fill the dimensions below and link evidence. Distinguish documented features, examples that require custom code, and unverified claims. Resolve the last row to specific projects before counting it toward coverage.

| Candidate and version | Adapter contract | Declarative interventions | Cross-engine comparison | Policy ranking stability | Reliability envelope | Evidence and date |
| --- | --- | --- | --- | --- | --- | --- |

Review at least ten concrete candidates. Reassess the design if a tool already integrates the same adapter, intervention, differential testing, ranking, and envelope workflow.
