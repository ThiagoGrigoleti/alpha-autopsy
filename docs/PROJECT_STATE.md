# Project State

## Current milestone

The repository foundation has moved to RIFT-Bench. The installable distribution is `rift-bench` and the import and CLI are `rift`. The CLI currently exposes help and version information. The benchmark, canonical schemas, and simulator are planned.

## Verification

On 2026-11-19, the package installation test and `rift --version` passed on Windows with Python 3.12.13 and 3.13.5. Ruff and actionlint passed. `uv build` produced a source archive and wheel, and the CLI ran from the wheel in an isolated environment. These checks used no databases or market data. Hosted results are tracked on [GitHub Actions](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions).

## Decisions

- Start with one synthetic trace, one policy, and a paired stale-feed intervention. Historical adapters can follow once data provenance and terms are established.
- Keep the source layout and the Python 3.12–3.13 toolchain. Record canonical suites under `benchmark/` and generated outputs under `artifacts/`. [ADR 0002](adr/0002-rift-bench-scope.md)
- Use the existing private repository and Git history for continuity. [GitHub repository](https://github.com/ThiagoGrigoleti/alpha-autopsy)

## Next task

Finish the [competitor matrix](research/COMPETITOR_MATRIX.md) and settle the intervention taxonomy, primary metrics, and acceptance criteria in the [research specification](research/RESEARCH_SPEC.md). Define the canonical contracts in Week 2 before implementing the first replay in Week 3.

## Open decisions

- Validate the differentiation against at least ten competitors and review it at the Week 4 go/no-go gate.
- Define benchmark data terms and choose the code license and citation metadata before a public release.
