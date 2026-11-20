# ADR 0004: Differential Capture Comparison

Status: Proposed (pending project review).

## Decision

Add `rift compare`: a CLI that diffs two Capture v1 fixtures for one scenario, reusing M1 verify per side, comparing IDs by submit ordinal, applying inclusive 1e-8 tolerance on aligned fill quantity/price/fee and five native metrics, with exact match on order states, quantities, and shared scenario controls. Exit codes: 0 PASS, 1 FAIL, 2 INCONCLUSIVE. Outputs: report.json, report.txt, manifest.json with input/output SHA-256 and analysis/package versions.

## Rationale

Deterministic, reproducible structural comparison lets a developer detect behavioral divergence between runs without re-deriving semantics. Reusing M1 verify avoids duplicated validation logic; qualified FAIL taking precedence keeps known-invalid inputs from producing misleading diffs.

## Limits

PASS applies to the aligned observations in one scenario. Different declared model IDs yield INCONCLUSIVE and retain observed differences. The tool checks agreement between the declared scenario input hashes and computes a separate hash of each capture. Alignment provides no evidence of causality or cross-engine timing.
