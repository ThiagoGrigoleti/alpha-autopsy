# ADR 0002 — RIFT-Bench Scope

**Status:** Accepted

The product scope described below is superseded by [ADR 0003](0003-conformance-core.md). The package layout and offline execution decisions remain applicable.

## Context

The initial research question centered on forecasting and simulated execution for a single historical market. The revised project evaluates the sensitivity of conclusions to assumptions about data, execution, and market regimes. It needs reproducible controls and can start without a venue-specific dataset.

## Decision

Use `rift-bench` as the distribution name and `rift` as the Python import and CLI name. Retain one Python package, the existing lockfile workflow, and the repository history. Keep the core offline and data-agnostic. Start from a synthetic reference trace and introduce venue and simulator dependencies through adapters when the benchmark protocol needs them.

Store canonical suites and expected properties under `benchmark/`. Store generated results locally and record enough provenance to reproduce them. Use CLI and SDK interfaces for the core benchmark. Build the explorer after the report format is stable.

## Consequences

The first month tests the research gap and establishes canonical semantics with a small replay experiment. Cross-engine comparisons require explicit agreement about time, orders, and fills. A result about synthetic ground truth applies to the configured scenario. Historical claims require suitable data and documented terms.
