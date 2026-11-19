# Project State

## Current milestone

Phase 0 is organized and awaiting the owner's start signal. The [four-sprint plan](PHASE_0.md) defines work from the research baseline through the M0 decision. The [private milestone backlog](https://github.com/ThiagoGrigoleti/alpha-autopsy/milestones) holds the issue assignments. The benchmark, canonical schemas, and simulator remain planned.

## Verification

At `82eafaf`, the package installation test and `rift --version` passed on Windows with Python 3.12.13 and 3.13.5. Ruff, actionlint, and the wheel installation check passed. These checks used no databases or market data. The latest hosted run for that code baseline failed during startup. [GitHub Actions](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions/runs/44584347947)

## Decisions

- Start with one synthetic trace, one policy, and a paired stale-feed intervention. Historical adapters can follow once data provenance and terms are established.
- Keep the source layout and the Python 3.12–3.13 toolchain. Record canonical suites under `benchmark/` and generated outputs under `artifacts/`. [ADR 0002](adr/0002-rift-bench-scope.md)
- Use the existing private repository and Git history for continuity. [GitHub repository](https://github.com/ThiagoGrigoleti/alpha-autopsy)

## Next task

After the start signal, work on [RIFT-002](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/2). Audit HftBacktest against the [competitor matrix](research/COMPETITOR_MATRIX.md) and use that evidence record for the remaining candidates. Finish the Sprint 1 gate before starting the canonical contracts.

## Open decisions

- Validate the differentiation against at least ten competitors and review it at the Week 4 go/no-go gate.
- Review benchmark data terms and the source-code license in Sprint 1. Confirm citation metadata before a public release.
- The current CLI credential lacks GitHub Projects access. The private repository's current GitHub plan does not permit branch protection. Use the issue milestones and PR workflow while these items remain open. [RIFT-001](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/1)
- Investigate hosted CI in [RIFT-009](https://github.com/ThiagoGrigoleti/alpha-autopsy/issues/9). Record local verification while hosted checks are unavailable.
