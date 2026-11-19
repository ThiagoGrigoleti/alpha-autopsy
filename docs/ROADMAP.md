# 24-Week Roadmap

Plan for 12–18 hours per week. Record supporting evidence in the [project state](PROJECT_STATE.md) and [research log](RESEARCH_LOG.md).

The [Phase 0 plan](PHASE_0.md) contains the issue-level backlog, dependencies, and acceptance gates for Weeks 1–4.

| Week | Focus | Acceptance criterion |
| --- | --- | --- |
| 1 | Competitor landscape and intervention taxonomy | Review at least ten concrete tools with primary evidence and complete the first research specification. |
| 2 | Canonical semantics | Define events, observations, order intents, fills, and scenarios without tying the contract to an engine. |
| 3 | Synthetic vertical slice | Replay one trace with a simple policy and a stale-feed intervention. Explain changes using paired decision traces. |
| 4 | Go/no-go | Review a mini benchmark, seek external feedback, and verify a defensible gap, two falsifiable hypotheses, and a sustainable data path. |
| 5 | Scenario DSL | Load declarative scenarios and reproduce the same interventions with fixed seed inputs. |
| 6 | Observation interventions | Test delay, drop, duplication, reordering, staleness, and timestamp skew. |
| 7 | Reference simulator | Generate deterministic simulated fills and verify documented invariants. |
| 8 | Core v0.1 | Run a canonical benchmark from the CLI and capture its report and provenance. |
| 9 | External engine adapter | Run one benchmark policy through the candidate HftBacktest adapter and document semantic differences. |
| 10 | Queue, fill, and latency | Compare measured responses under explicitly configured engine assumptions. |
| 11 | Costs, impact, and liquidity | Generate sensitivity curves under documented assumptions. |
| 12 | Cross-engine comparison | Record implementation divergence for a semantically matched scenario. |
| 13 | Paired statistical protocol | Define paired units, common random inputs where applicable, and uncertainty intervals. |
| 14 | Ranking stability | Report rank agreement and its uncertainty under changed assumptions. |
| 15 | Metamorphic properties | Verify expected relations using deliberately changed fixtures. |
| 16 | Multiple testing and controls | Record hypotheses and apply predeclared controls where simultaneous inference is used. |
| 17 | Guard baseline | Measure a simple kill switch in controlled scenarios. |
| 18 | Statistical detector | Compare a statistical detector with the guard and quantify its costs. |
| 19 | Conditional ML detector | Test an ML candidate when baseline evidence warrants it, or document the decision to omit it. |
| 20 | Combined stress | Report the reliability envelope across selected observation, execution, and regime combinations. |
| 21 | Plugin SDK | Run a third-party policy and intervention through documented interfaces. |
| 22 | Explorer | Compare scenario reports and reliability envelopes from saved artifacts. |
| 23 | Paper and reproduction package | Regenerate the main results from the documented commands and released inputs. |
| 24 | RIFT-Bench v1.0 | Prepare the benchmark release, documentation, paper, demo, and passing CI. Publication requires approval. |

The week 4 decision may narrow the design if an equivalent tool exists. Synthetic fixtures and user-owned data provide a path when historical redistribution is unavailable. Give priority to one external engine, reproducible CLI and SDK runs, and paired results. Additional engines, distributed execution, and advanced models depend on evidence and available time.
