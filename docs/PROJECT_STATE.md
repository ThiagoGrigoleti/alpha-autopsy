# Project State

## Current milestone

Phase 0, Sprint 1. RIFT-002 has two completed technical audits and three initial source triages. The benchmark, canonical schemas, and simulator remain planned. [Four-sprint plan](PHASE_0.md) · [Competitor matrix](research/COMPETITOR_MATRIX.md) · [TickChaos audit](competitive/tickchaos-audit.md)

## Verification

At `82eafaf`, the package installation test and `rift --version` passed on Windows with Python 3.12.13 and 3.13.5. Ruff, actionlint, and the wheel installation check passed. These checks used no databases or market data. The latest hosted run for that code baseline failed during startup. [GitHub Actions](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions/runs/44584347947)

The audit reproduced issue #316 in the published HftBacktest `2.3.0` and `2.4.4` Windows wheels. The `2.4.4` probe also verified feed delay, local event perturbations, timestamp preparation, and L3 depth on synthetic fixtures. [Reproduction](competitive/hftbacktest-audit.md#reproduction)

At TickChaos `6288bbb`, 119 upstream tests passed locally under WSL with one performance test ignored. Three additional in-memory probes verified the arrival-time counterexample, continuation after a sequence operator forwards, and the paired decision result. [Reproduction](competitive/tickchaos-audit.md#reproduction-and-limits)

## Decisions

- Start with one synthetic trace, one policy, and a paired stale-feed intervention. Historical adapters can follow once data provenance and terms are established.
- Keep the source layout and the Python 3.12–3.13 toolchain. Record canonical suites under `benchmark/` and generated outputs under `artifacts/`. [ADR 0002](adr/0002-rift-bench-scope.md)
- Use the existing private repository and Git history for continuity. [GitHub repository](https://github.com/ThiagoGrigoleti/alpha-autopsy)
- Retain TickChaos as a candidate transport fixture. Preserve the 5-unit partial plus 15-unit final fill from HftBacktest #316 as a future conformance case under matched engine assumptions. [Comparison](competitive/tickchaos-audit.md#overlap-and-integration)

## Next task

Continue [RIFT-002](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/2) with a deep audit of NautilusTrader. Check whether its configured runs and risk events can deliver the paired workflow and serve the partial-fill conformance case. ABIDES and QuantReplay follow the initial triage. Finish the Sprint 1 gate before starting canonical contracts. [Triage](competitive/tickchaos-audit.md#initial-triage-for-the-next-deep-audit)

## Open decisions

- Validate the differentiation against at least ten competitors and review it at the Week 4 go/no-go gate.
- Review benchmark data terms and the source-code license in Sprint 1. Confirm citation metadata before a public release.
- The current CLI credential lacks GitHub Projects access. The private repository's current GitHub plan does not permit branch protection. Use the issue milestones and PR workflow while these items remain open. [RIFT-001](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/1)
- Diagnose hosted startup failures in [infrastructure issue #22](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/22), linked to the Sprint 2 CI work in [RIFT-009](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/9).
