# Project State

## Current milestone

Repository bootstrap for Week 1 is complete. The local development workflow uses `uv`, Ruff, and pytest. The private GitHub repository hosts `main`. [Alpha Autopsy](https://github.com/ThiagoGrigoleti/alpha-autopsy)

Hosted checks cover Windows and Linux. [GitHub Actions](https://github.com/ThiagoGrigoleti/alpha-autopsy/actions)

## Verification

On 2026-11-19, `uv sync --locked`, `ruff check .`, `ruff format --check .`, and `pytest` passed on Windows with Python 3.12.13 and 3.13.5. The suite contains one package installation test and uses no database. `uv build` produced a source archive and a wheel, and the wheel imported in a separate environment. `actionlint` 1.7.12 validated the workflow file.

## Decisions

- Begin with a single Python package and add dependencies when their role is established. See [ADR 0001](adr/0001-project-foundation.md).
- Preserve source data locally and track the code, configuration, and provenance required to reproduce experiments.
- Evaluate a Bybit BTC/USDT historical L2 archive first. Venue product, source, and coverage remain research decisions.

## Next task

Audit a concrete historical order book source using the [data source review](research/DATA_SOURCE_REVIEW.md). Inspect a small real sample, capture its checksum and provenance, and test the source format before defining ingestion. Use the available feed semantics to inform Research Specification v0.1.

## Pending decisions

- Confirm source suitability and dataset usage terms, including redistribution.
- Select a source-code license before publication.
- Select the baseline models, label construction, horizons, and temporal validation protocol in the research specification.
