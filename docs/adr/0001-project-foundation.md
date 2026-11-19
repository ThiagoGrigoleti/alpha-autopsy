# ADR 0001 — Project Foundation

**Status:** Accepted for tooling. The research scope is superseded by [ADR 0002](0002-rift-bench-scope.md).

## Context

The project begins with historical order book data feasibility on a Windows workstation. Research collaborators need a reproducible setup that can also run on Linux. The source format and computational requirements will be determined by the first investigations.

## Decision

Use one installable Python package with a `src` layout. Default to the available Python 3.13 interpreter and support Python 3.12. Use uv for dependency locking and builds, pytest for tests, and Ruff for linting and formatting. Keep runtime dependencies empty until the first data component needs them.

Keep raw data, derived datasets, and generated experiment artifacts outside the Git index. Track the configurations and provenance required to regenerate them. Use local Git with `main` as the baseline and a GitHub Actions workflow for checks on Windows and Linux.

## Consequences

The first development checks verify the package and toolchain with no dataset setup. Scientific dependencies and interface choices can be selected against observed requirements. Revisit the supported Python versions when a selected research dependency has a documented compatibility constraint.

References: [uv build backend](https://docs.astral.sh/uv/concepts/build-backend/), [uv GitHub Actions integration](https://docs.astral.sh/uv/guides/integration/github/), [Ruff configuration](https://docs.astral.sh/ruff/configuration/).
