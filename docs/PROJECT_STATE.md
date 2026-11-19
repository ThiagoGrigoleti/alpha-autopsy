# Project State

## Current milestone

Phase 0, Sprint 1. RIFT-002 covers all ten planned competitors through three technical audits and seven source triages. CE-03 concludes the exploratory experiments with a **PIVOT DE ESCOPO** recommendation. The original Sprint 2 gate remains pending. [Four-sprint plan](PHASE_0.md) · [Competitor matrix](research/COMPETITOR_MATRIX.md)

## Verification

At `82eafaf`, the package installation test and `rift --version` passed on Windows with Python 3.12.13 and 3.13.5. Ruff, actionlint, and the wheel installation check passed. These checks used no databases or market data. The latest hosted run for that code baseline failed during startup. [GitHub Actions](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions/runs/44584347947)

The audit reproduced issue #316 in the published HftBacktest `2.3.0` and `2.4.4` Windows wheels. The `2.4.4` probe also verified feed delay, local event perturbations, timestamp preparation, and L3 depth on synthetic fixtures. [Reproduction](competitive/hftbacktest-audit.md#reproduction)

At TickChaos `6288bbb`, 119 upstream tests passed locally under WSL with one performance test ignored. Three additional in-memory probes verified the arrival-time counterexample, continuation after a sequence operator forwards, and the paired decision result. [Reproduction](competitive/tickchaos-audit.md#reproduction-and-limits)

At NautilusTrader `1.231.0` (`27a8e54`), NT-01 through NT-04 passed in the separate Windows Python 3.12.13 environment. Two fresh processes produced identical JSON traces. [Reproduction](competitive/nautilustrader-audit.md#reproduction)

CE-01 verified a portable accounting invariant in isolated HftBacktest and NautilusTrader runs. The known HftBacktest partial-fill discrepancy was detected and four controls reconciled. The recommendation is REFINE. [Experiment and evidence](../experiments/ce01/README.md)

CE-02 extended the oracle to order lifecycle, reversal, and realized PnL. Synthetic mutations failed across multiple families and incomplete evidence remained inconclusive. Real engine probes verified supported paths and reproduced coalesced HftBacktest responses that prevent full Python-side capture. CE-02 recommended REFINE. [CE-02 evidence and limitations](../experiments/ce02/README.md)

CE-03 ran the unchanged oracle against Backtrader `1.9.78.123`. Both controls passed across five checkpoints, four fault families were detected, and two injected gaps were inconclusive. A live capture-loss test confirmed the collector can distinguish a missing observation from a missing native execution in the supported cases. Two fresh Windows/Python 3.12.13 processes returned identical traces. [CE-03 report and evidence](../experiments/ce03/README.md)

## Decisions

- Recommend a portable simulator conformance tool focused on accounting, order lifecycle, capture qualification, and auditable verdicts. The original paired stale-feed and broad robustness roadmap is a prior Phase 0 proposal. Scope approval is pending. [CE-03 recommendation](../experiments/ce03/README.md)
- Keep the source layout and the Python 3.12–3.13 toolchain. Record canonical suites under `benchmark/` and generated outputs under `artifacts/`. [ADR 0002](adr/0002-rift-bench-scope.md)
- Use the existing private repository and Git history for continuity. [GitHub repository](https://github.com/ThiagoGrigoleti/alpha-autopsy)
- Retain TickChaos as a candidate transport fixture. Preserve the 5-unit partial plus 15-unit final fill from HftBacktest #316 as a future conformance case under matched engine assumptions. [Comparison](competitive/tickchaos-audit.md#overlap-and-integration)

## Next task

Review the Phase 0 scope recommendation against the [RIFT-002](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/2) evidence. After scope approval, revise the research hypotheses and gate to match the accepted scope.

## Open decisions

- Verify practitioner demand and recurring adapter maintenance costs. Competitive differentiation is bounded by the surfaces and pins in the matrix.
- Review benchmark data terms, the source-code license, and Backtrader's GPLv3+ terms before any public release. Confirm citation metadata.
- The current CLI credential lacks GitHub Projects access. The private repository's current GitHub plan does not permit branch protection. Use the issue milestones and PR workflow while these items remain open. [RIFT-001](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/1)
- Diagnose hosted startup failures in [infrastructure issue #22](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/22), linked to the Sprint 2 CI work in [RIFT-009](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/9).
